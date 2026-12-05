"""
Every route either moves forward or spends a bounded retry counter that lives
in the state, so every request ends in accept or refuse. LangGraph's
recursion_limit is set as a second safety net.
"""

from typing import Annotated, Any, TypedDict
import logging
import operator
import re
import time

from langgraph.graph import END, START, StateGraph

from rag.models import LLM, Embedder
from rag.store import Index, identifiers

log = logging.getLogger(__name__)

NOT_IN_CONTEXT = "NOT_IN_CONTEXT"

SYSTEM = ("You are a documentation assistant for Python. You only use the documentation "
          "passages given to you, never your own memory of Python.")

# The prompts ask for plain-text replies (a list of numbers, YES/NO) rather than
# JSON: the first evaluation run showed qwen2.5:3b filling JSON fields with the
# answer itself or with the placeholder text, which looked like a failed check.
GRADE_PROMPT = """Question: {question}

Passages:
{passages}

Which passages contain information that helps answer the question?
Reply with the passage numbers separated by commas, for example: 1, 3
If no passage helps, reply: 0"""

REWRITE_PROMPT = """The search query below did not find documentation that answers the question.
Write one better search query for the Python standard library docs: use the exact API names
(module.function or Class.method) and the key terms. Reply with the query only.

Question: {question}
Previous query: {query}"""

GENERATE_PROMPT = """Passages:
{passages}

Answer the question below using only the passages above, in 1 to 4 short sentences.
After each sentence, write the number of the passage it comes from in square brackets, like [1].
Only if none of the passages answers it, reply with the single word {marker}.{feedback}

Question: {question}
Answer:"""

VERIFY_PROMPT = """Passages:
{passages}

Answer:
{answer}

Is everything the answer says stated in the passages above?
Reply YES, or reply NO followed by the statement that is not in the passages."""


class RagState(TypedDict, total=False):
    question: str                 # the user's question, never modified
    queries: list[str]            # every search query tried, latest last
    top_k: int                    # how many passages the next retrieval returns
    retrieved: list[str]          # all chunk ids retrieved so far, in rank order, de-duplicated
    candidates: list[str]         # best chunks of the latest retrieval, shown to the grader
    retained: list[str]           # chunks the grader kept as useful
    sufficient: bool              # grader decision: can the retained chunks answer it?
    grade_note: str               # why the grader decided that
    retrieval_retries: int        # corrective re-retrievals used
    answer: str                   # current draft / final answer or refusal text
    citations: list[dict]         # {doc, location, chunk_id} for every cited passage
    verified: bool | None         # verification result, None until verify runs
    verify_note: str              # what failed verification (fed back to generate)
    generation_retries: int       # regenerations used after failed verification
    refused: bool
    termination: str
    trace: Annotated[list[dict], operator.add]  # node visits with timings


def cited_numbers(answer: str, n_passages: int) -> list[int]:
    """Passage numbers cited as [1] or [1, 2]. Bracket groups that can't be
    citations, like "range [0, 6]" quoted from the docs, are ignored."""
    found = set()
    for group in re.findall(r"\[([\d,\s]+)\]", answer):
        numbers = [int(n) for n in re.findall(r"\d+", group)]
        if numbers and all(1 <= n <= n_passages for n in numbers):
            found.update(numbers)
    return sorted(found)


class Workflow:
    def __init__(self, cfg: dict, index: Index, llm: LLM, embedder: Embedder):
        self.cfg = cfg
        self.index = index
        self.llm = llm
        self.embedder = embedder
        self.r = cfg["retrieval"]
        self.tokens = cfg["llm"]["max_tokens"]
        self.graph = self._build()

    # helpers

    def _passages(self, chunk_ids: list[str], max_chars: int | None = None) -> str:
        parts = []
        for n, cid in enumerate(chunk_ids, start=1):
            c = self.index.by_id[cid]
            text = c.text[: max_chars or self.r["max_passage_chars"]]
            parts.append(f"[{n}] ({c.doc} | {c.location})\n{text}")
        return "\n\n".join(parts)

    def _ask(self, prompt: str, **kwargs) -> str:
        """One LLM call; raw replies are logged at DEBUG to make failures traceable."""
        reply = self.llm.complete(prompt, **kwargs)
        log.debug("LLM prompt (%d chars), reply: %r", len(prompt), reply)
        return reply

    def _timed(self, name, fn):
        def wrapper(state: RagState) -> dict:
            start = time.perf_counter()
            update = fn(state)
            update["trace"] = [{"node": name, "ms": round((time.perf_counter() - start) * 1000)}]
            return update
        return wrapper

    # nodes

    def retrieve(self, state: RagState) -> dict:
        query = state["queries"][-1]
        vec = self.embedder.embed([query], is_query=True)[0]
        hits = self.index.search(query, vec, state["top_k"], self.r["rrf_k"], self.r["entry_boost"])
        ids = [c.chunk_id for c, _ in hits]
        seen = list(state.get("retrieved", []))
        seen += [i for i in ids if i not in seen]
        return {"retrieved": seen, "candidates": ids[: self.r["grade_k"]]}

    def grade(self, state: RagState) -> dict:
        question, candidates = state["question"], state["candidates"]
        # Cheap check first: if the question names an API that no candidate even
        # mentions, the context cannot answer it and the LLM call is skipped.
        texts = " ".join(self.index.by_id[c].text.lower() for c in candidates)
        missing = [n for n in identifiers(question) if n.lower() not in texts]
        if missing:
            return {"sufficient": False, "retained": [],
                    "grade_note": f"no retrieved passage mentions {', '.join(missing)}"}

        raw = self._ask(GRADE_PROMPT.format(question=question,
                                            passages=self._passages(candidates, self.r["grade_passage_chars"])),
                        system=SYSTEM, max_tokens=self.tokens["grade"])
        useful = sorted({int(n) for n in re.findall(r"\d+", raw) if 1 <= int(n) <= len(candidates)})
        retained = [candidates[n - 1] for n in useful]
        if retained:
            note = f"grader kept passages {useful}"
        else:
            note = "grader found no passage that helps answer the question"
        return {"sufficient": bool(retained), "retained": retained, "grade_note": note}

    def rewrite(self, state: RagState) -> dict:
        raw = self._ask(REWRITE_PROMPT.format(question=state["question"],
                                                      query=state["queries"][-1]),
                                system=SYSTEM, max_tokens=self.tokens["rewrite"])
        query = raw.strip().strip('"').splitlines()[0] if raw.strip() else state["question"]
        return {"queries": state["queries"] + [query], "top_k": self.r["retry_top_k"],
                "retrieval_retries": state.get("retrieval_retries", 0) + 1}

    def generate(self, state: RagState) -> dict:
        feedback, retries = "", state.get("generation_retries", 0)
        if state.get("verify_note"):  # this is a regeneration after a failed check
            retries += 1
            feedback = ("\nA previous answer was rejected because: " + state["verify_note"] +
                        "\nOnly state what the passages say.")
        retained = state["retained"]
        raw = self._ask(GENERATE_PROMPT.format(passages=self._passages(retained),
                                               question=state["question"],
                                               marker=NOT_IN_CONTEXT, feedback=feedback),
                        system=SYSTEM, max_tokens=self.tokens["generate"])
        answer = raw.strip()
        citations = []
        for n in cited_numbers(answer, len(retained)):
            c = self.index.by_id[retained[n - 1]]
            citations.append({"doc": c.doc, "location": c.location, "chunk_id": c.chunk_id})
        return {"answer": answer, "citations": citations, "verified": None,
                "generation_retries": retries}

    def verify(self, state: RagState) -> dict:
        answer, citations = state["answer"], state["citations"]
        if not citations:
            return {"verified": False, "verify_note": "the answer cites no passage"}
        passages = "\n\n".join(
            f"[{state['retained'].index(c['chunk_id']) + 1}] "
            f"{self.index.by_id[c['chunk_id']].text[: self.r['max_passage_chars']]}"
            for c in citations)
        raw = self._ask(VERIFY_PROMPT.format(passages=passages, answer=answer),
                        system=SYSTEM, max_tokens=self.tokens["verify"]).strip()
        if raw.upper().startswith("YES"):
            return {"verified": True, "verify_note": ""}
        problem = raw[2:].strip(" :.-\n") if raw.upper().startswith("NO") else ""
        return {"verified": False, "verify_note": problem or "the checker did not confirm the answer"}

    def accept(self, state: RagState) -> dict:
        return {"refused": False, "termination": "answered"}

    def refuse(self, state: RagState) -> dict:
        searched = "; ".join(f'"{q}"' for q in state["queries"])
        docs = ", ".join(d["name"] for d in self.index.documents)
        if state.get("verified") is False:
            termination = "refused_unverified"
            text = ("I found related passages but could not produce an answer that checks out "
                    f"against them ({state.get('verify_note', '')}).")
        elif NOT_IN_CONTEXT in state.get("answer", ""):
            termination = "refused_generator"
            text = "The retrieved passages do not contain the answer."
        else:
            termination = "refused_no_context"
            text = f"The documentation I have ({docs}) does not cover this: {state.get('grade_note', '')}."
        return {"refused": True, "termination": termination, "citations": [],
                "answer": f"{text} Searched for: {searched}."}

    # routing

    def after_grade(self, state: RagState) -> str:
        if state["sufficient"]:
            return "generate"
        if state.get("retrieval_retries", 0) < self.cfg["graph"]["max_retrieval_retries"]:
            return "rewrite"
        return "refuse"

    def after_generate(self, state: RagState) -> str:
        # the marker anywhere means the model declined, even if it wrapped it in
        # citation tokens ("[1] [2] NOT_IN_CONTEXT" happened in the second run)
        return "refuse" if NOT_IN_CONTEXT in state["answer"] else "verify"

    def after_verify(self, state: RagState) -> str:
        if state["verified"]:
            return "accept"
        if state["generation_retries"] < self.cfg["graph"]["max_generation_retries"]:
            return "generate"
        return "refuse"

    def _build(self):
        g = StateGraph(RagState)
        for name in ("retrieve", "grade", "rewrite", "generate", "verify", "accept", "refuse"):
            g.add_node(name, self._timed(name, getattr(self, name)))
        g.add_edge(START, "retrieve")
        g.add_edge("retrieve", "grade")
        g.add_conditional_edges("grade", self.after_grade, ["generate", "rewrite", "refuse"])
        g.add_edge("rewrite", "retrieve")
        g.add_conditional_edges("generate", self.after_generate, ["verify", "refuse"])
        g.add_conditional_edges("verify", self.after_verify, ["accept", "generate", "refuse"])
        g.add_edge("accept", END)
        g.add_edge("refuse", END)
        return g.compile()

    # entry point

    def run(self, question: str) -> dict[str, Any]:
        start = time.perf_counter()
        state = self.graph.invoke(
            {"question": question, "queries": [question], "top_k": self.r["top_k"],
             "retrieval_retries": 0, "generation_retries": 0, "verified": None, "trace": []},
            config={"recursion_limit": self.cfg["graph"]["recursion_limit"]})
        return {
            "answer": state["answer"] if "answer" in state else "",
            "refused": state["refused"],
            "citations": state.get("citations", []) if not state["refused"] else [],
            "retrieved": state.get("retrieved", []),
            "retained": state.get("retained", []),
            "verified": state.get("verified"),
            "retries": state.get("retrieval_retries", 0) + state.get("generation_retries", 0),
            "termination": state["termination"],
            "latency_s": round(time.perf_counter() - start, 2),
            "trace": state.get("trace", []),
        }
