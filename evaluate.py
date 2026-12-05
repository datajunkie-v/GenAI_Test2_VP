"""Runs the 20 questions through the workflow and scores the results.

Usage:
    python evaluate.py                    # full run -> results.jsonl + eval/summary.md
    python evaluate.py --retrieval-only   # just the retrieval numbers (no LLM calls)

Gold passages are matched to chunks with rag.matching.quote_in_chunk: a chunk
counts as gold if it comes from the same document and contains the quoted
words in order (small gaps allowed for table labels). The category label is
only used here for reporting, never by the workflow.
"""

from collections import defaultdict
from pathlib import Path
import argparse
import json
import logging
import statistics
import time

from rag.config import ROOT, load_config
from rag.graph import Workflow
from rag.matching import quote_in_chunk
from rag.models import make_embedder, make_llm
from rag.store import Index

RESULT_FIELDS = ("id", "answer", "refused", "citations", "retrieved", "retained",
                 "verified", "retries", "termination", "latency_s")


def load_questions(path: Path) -> list[dict]:
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def gold_chunks(question: dict, index: Index) -> list[set[str]]:
    """One set of matching chunk ids per gold passage."""
    return [{c.chunk_id for c in index.chunks
             if c.doc == g["doc"] and quote_in_chunk(g["quote"], c.text)}
            for g in question["gold_passages"]]


def percentile(values: list[float], pct: float) -> float:
    values = sorted(values)
    k = (len(values) - 1) * pct / 100
    lo, hi = int(k), min(int(k) + 1, len(values) - 1)
    return values[lo] + (values[hi] - values[lo]) * (k - lo)


def summarise(questions: list[dict], results: list[dict], index: Index, top_k: int) -> dict:
    by_id = {r["id"]: r for r in results}
    per_cat = defaultdict(lambda: defaultdict(int))
    rows = []
    for q in questions:
        r = by_id[q["id"]]
        cat = per_cat[q["category"]]
        cat["n"] += 1
        golds = gold_chunks(q, index)
        if q["category"] == "unanswerable":
            cat["refused"] += r["refused"]
        else:
            first_k = set(r["retrieved"][:top_k])
            hit_k = any(g & first_k for g in golds)
            hit_all = any(g & set(r["retrieved"]) for g in golds)
            hit_ret = any(g & set(r["retained"]) for g in golds)
            every_gold = all(g & set(r["retrieved"]) for g in golds)
            cat["hit_at_k"] += hit_k
            cat["hit_any_attempt"] += hit_all
            cat["hit_retained"] += hit_ret
            cat["all_gold_retrieved"] += every_gold
            cat["wrongly_refused"] += r["refused"]
            rows.append((q["id"], hit_k, hit_ret, r["refused"]))
    lat = [r["latency_s"] for r in results if r.get("latency_s") is not None]
    terminations = defaultdict(int)
    for r in results:
        terminations[r["termination"]] += 1
    return {"k": top_k, "per_category": {k: dict(v) for k, v in per_cat.items()},
            "latency_median_s": round(statistics.median(lat), 2) if lat else None,
            "latency_p95_s": round(percentile(lat, 95), 2) if lat else None,
            "terminations": dict(terminations), "rows": rows}


def write_summary(summary: dict, path: Path, retrieval_only: bool) -> None:
    lines = ["# Evaluation summary", ""]
    if retrieval_only:
        lines += ["Retrieval-only run (no grading or generation).", ""]
    lines += [f"k = {summary['k']}", "",
              "| category | n | hit@k | hit (incl. retry) | gold in retained | all gold retrieved | wrongly refused |",
              "|---|---|---|---|---|---|---|"]
    for cat, v in summary["per_category"].items():
        if cat == "unanswerable":
            continue
        n = v["n"]
        lines.append(f"| {cat} | {n} | {v['hit_at_k']}/{n} | {v['hit_any_attempt']}/{n} | "
                     f"{v['hit_retained']}/{n} | {v['all_gold_retrieved']}/{n} | {v['wrongly_refused']}/{n} |")
    un = summary["per_category"].get("unanswerable")
    if un:
        lines += ["", f"Unanswerable refused: {un['refused']}/{un['n']}"]
    answerable = [v for c, v in summary["per_category"].items() if c != "unanswerable"]
    wrong = sum(v["wrongly_refused"] for v in answerable)
    total = sum(v["n"] for v in answerable)
    lines += [f"Answerable wrongly refused: {wrong}/{total}", "",
              f"Latency median: {summary['latency_median_s']} s, p95: {summary['latency_p95_s']} s", "",
              "Terminations: " + ", ".join(f"{k}={v}" for k, v in summary["terminations"].items())]
    path.parent.mkdir(exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_groundedness_sheet(questions: list[dict], results: list[dict], index: Index, path: Path) -> None:
    """A sheet for the manual groundedness pass: answer next to the cited passages."""
    out = ["# Groundedness annotation", "",
           "For each non-refused answer, mark every factual claim as supported (S) or not (N) "
           "by the cited passages.", ""]
    by_id = {r["id"]: r for r in results}
    for q in questions:
        r = by_id[q["id"]]
        if r["refused"]:
            continue
        out += [f"## {q['id']} ({q['category']})", f"**Q:** {q['question']}", "",
                f"**Answer:** {r['answer']}", "", f"**Gold:** {q['gold_answer']}", ""]
        for c in r["citations"]:
            text = index.by_id[c["chunk_id"]].text.replace("\n", "\n> ")
            out += [f"`{c['chunk_id']}` {c['location']}", "", "> " + text, ""]
        out += ["Claims: ", "Verdict: ", ""]
    path.write_text("\n".join(out), encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate the RAG workflow on questions.jsonl")
    parser.add_argument("--config", default=None)
    parser.add_argument("--questions", default=str(ROOT / "questions.jsonl"))
    parser.add_argument("--out", default=str(ROOT / "results.jsonl"))
    parser.add_argument("--retrieval-only", action="store_true")
    parser.add_argument("--ids", help="comma-separated question ids to run (debugging; no summary)")
    parser.add_argument("--debug", action="store_true", help="log every raw LLM reply")
    args = parser.parse_args()
    if args.debug:
        logging.basicConfig(format="%(name)s: %(message)s")
        logging.getLogger("rag.graph").setLevel(logging.DEBUG)

    cfg = load_config(args.config)
    index = Index(cfg["corpus"]["index_dir"])
    embedder = make_embedder(cfg)
    questions = load_questions(Path(args.questions))
    traces_path = ROOT / "eval" / "traces.jsonl"
    if args.ids:  # debug runs never overwrite the real results
        traces_path = ROOT / "eval" / "debug_traces.jsonl"
        if args.out == str(ROOT / "results.jsonl"):
            args.out = str(ROOT / "eval" / "debug_results.jsonl")
        wanted = set(args.ids.split(","))
        questions = [q for q in questions if q["id"] in wanted]
    top_k = cfg["retrieval"]["top_k"]
    results = []

    if args.retrieval_only:
        for q in questions:
            start = time.perf_counter()
            vec = embedder.embed([q["question"]], is_query=True)[0]
            hits = index.search(q["question"], vec, top_k, cfg["retrieval"]["rrf_k"],
                                cfg["retrieval"]["entry_boost"])
            ids = [c.chunk_id for c, _ in hits]
            results.append({"id": q["id"], "refused": False, "retrieved": ids,
                            "retained": ids[: cfg["retrieval"]["grade_k"]], "termination": "n/a",
                            "latency_s": round(time.perf_counter() - start, 3)})
        summary = summarise(questions, results, index, top_k)
        write_summary(summary, ROOT / "eval" / "retrieval_only.md", True)
        print((ROOT / "eval" / "retrieval_only.md").read_text())
        return

    workflow = Workflow(cfg, index, make_llm(cfg), embedder)
    workflow.llm.complete("Say OK.", max_tokens=2)  # load the model before timing anything
    with open(args.out, "w", encoding="utf-8") as out, \
            open(traces_path, "w", encoding="utf-8") as traces:
        for q in questions:
            result = workflow.run(q["question"])
            traces.write(json.dumps({"id": q["id"], "trace": result.pop("trace")}) + "\n")
            row = {"id": q["id"], **result}
            results.append(row)
            out.write(json.dumps({k: row[k] for k in RESULT_FIELDS}) + "\n")
            out.flush()
            print(f"{q['id']} {row['termination']:<20} retries={row['retries']} {row['latency_s']:>6.1f}s",
                  flush=True)
            if args.debug:
                print(json.dumps(row, indent=1), flush=True)

    if args.ids:
        return
    summary = summarise(questions, results, index, top_k)
    write_summary(summary, ROOT / "eval" / "summary.md", False)
    write_groundedness_sheet(questions, results, index, ROOT / "eval" / "groundedness.md")
    print((ROOT / "eval" / "summary.md").read_text())


if __name__ == "__main__":
    main()
