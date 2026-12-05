# RAG Q&A assistant over Python documentation

A small retrieval-augmented assistant that answers questions about four
Python standard library modules **from their documentation only**, cites the
exact section, and refuses when the documents don't cover the question.
Everything runs locally: Ollama serves the LLM and the embedding model, the
index is SQLite + numpy on disk, and nothing calls the network at runtime.

## Corpus

All four sources are the reStructuredText files from the CPython repository at
tag `v3.12.7`, saved in [`docs/`](docs/). I parse the `.rst` source rather
than the rendered HTML because the structure I chunk on (API entry directives,
tables, `versionchanged` notes) is explicit and regular there.

| File | Rendered page | Source (pinned) | Why it's here |
|---|---|---|---|
| `datetime.rst` | https://docs.python.org/3.12/library/datetime.html | https://github.com/python/cpython/blob/v3.12.7/Doc/library/datetime.rst | strftime format-code tables, many version notes (`utcnow` deprecated in 3.12) |
| `time.rst` | https://docs.python.org/3.12/library/time.html | https://github.com/python/cpython/blob/v3.12.7/Doc/library/time.rst | conversion table, `struct_time` list-table, its own strftime table (overlaps datetime) |
| `pathlib.rst` | https://docs.python.org/3.12/library/pathlib.html | https://github.com/python/cpython/blob/v3.12.7/Doc/library/pathlib.rst | dozens of near-identical entries (`is_file`/`is_dir`/`is_junction`...), os ↔ pathlib table |
| `os.path.rst` | https://docs.python.org/3.12/library/os.path.html | https://github.com/python/cpython/blob/v3.12.7/Doc/library/os.path.rst | overlaps pathlib, so some questions need both |

The documentation is under the PSF licence, which allows keeping copies.

## Setup

Python 3.12+ (the numpy pin needs 3.12; developed on 3.13, evaluated on 3.12), and [Ollama](https://ollama.com) running locally.

```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt

ollama pull qwen2.5:3b-instruct    # LLM, ~1.9 GB, 4-bit
ollama pull nomic-embed-text       # embeddings, ~270 MB
```

These are the only downloads. After this the machine can be offline.

## Commands

| What | Command |
|---|---|
| Ingest (once) | `python ingest.py` |
| Serve the API | `uvicorn rag.api:app --port 8000` |
| Evaluate | `python evaluate.py` → `results.jsonl`, `eval/summary.md`, `eval/groundedness.md`, `eval/traces.jsonl` |
| Retrieval-only evaluation | `python evaluate.py --retrieval-only` |
| UI (optional) | `streamlit run ui.py` (with the API running) |
| Tests | `pytest` (uses fake models, no Ollama needed) |
| Re-render the graph | `python render_graph.py` → `graph.mmd` |

All settings (model names, paths, chunk size, top-k, retry limits, timeouts)
are in [`config.yaml`](config.yaml). Swapping models is a config change, e.g.
`llm.model: llama3.2:3b` or `phi3.5`.

## API

`POST /query` with `{"question": "..."}` returns the same fields as a
`results.jsonl` row (minus `id`) plus a `request_id`:

```bash
curl -s localhost:8000/query -H 'content-type: application/json' \
     -d '{"question": "What is the pathlib equivalent of os.path.realpath?"}'
```

```json
{
  "request_id": "…",
  "answer": "…",
  "refused": false,
  "citations": [{"doc": "pathlib.rst", "location": "Correspondence to tools in the os module #correspondence-to-tools-in-the-os-module", "chunk_id": "pathlib-0089"}],
  "retrieved": ["…"], "retained": ["…"],
  "verified": true, "retries": 0, "termination": "answered", "latency_s": 0.0
}
```

`location` is the heading path (plus the API entry name for entry chunks)
followed by the anchor on the rendered docs page, so
`https://docs.python.org/3.12/library/<module>.html#<anchor>` opens the right
section.

`GET /documents` lists each indexed document with its chunk count and
ingestion timestamp.

| Situation | Status |
|---|---|
| answered **or refused** | 200 (`refused: true` for refusals) |
| body isn't valid JSON | 400 |
| question longer than `api.max_question_chars` | 413 |
| content type isn't JSON | 415 |
| missing / empty question | 422 |
| index missing or Ollama / model unavailable | 503 |
| took longer than `api.request_timeout_s` | 504 with `termination: "timeout"` |

## Workflow graph

```mermaid
graph TD;
	__start__([start]) --> retrieve;
	retrieve --> grade;
	grade -.sufficient.-> generate;
	grade -.insufficient, retry left.-> rewrite;
	grade -.insufficient, no retry left.-> refuse;
	rewrite --> retrieve;
	generate -.NOT_IN_CONTEXT.-> refuse;
	generate -.-> verify;
	verify -.verified.-> accept;
	verify -.failed, retry left.-> generate;
	verify -.failed, no retry left.-> refuse;
	accept --> __end__([end]);
	refuse --> __end__;
```

The exact rendering of the compiled graph is in [`graph.mmd`](graph.mmd)
(produced by `render_graph.py` from `graph.get_graph().draw_mermaid()`).
The design and state fields are explained in the report.

## Layout

```
config.yaml        all settings
ingest.py          parse + chunk + embed + save the index
evaluate.py        run questions.jsonl, write results.jsonl and summaries
render_graph.py    Mermaid export of the compiled graph
ui.py              Streamlit front end
rag/chunker.py     structure-aware .rst chunker
rag/store.py       SQLite + numpy index, hybrid BM25/dense search
rag/models.py      LLM / embedder interfaces and the Ollama backend
rag/graph.py       LangGraph workflow
rag/api.py         FastAPI app
rag/matching.py    gold-quote → chunk matching used by the evaluation
tests/             unit tests with fake models
docs/              the pinned documentation sources
questions.jsonl    the 20 evaluation questions
results.jsonl      output of evaluate.py
report/            the PDF report
```

## Models and measured latency

Tested with `qwen2.5:3b-instruct` (Q4_K_M via Ollama 0.40.21) and
`nomic-embed-text`, CPU only (`num_gpu: 0`, `num_thread: 4`), on an Intel
i3-1115G4 laptop (2 cores / 4 threads, 7.7 GB RAM, Windows 11, Python 3.12).
That is weaker than the 4-core / 16 GB target.

| | value (run 3, `results.jsonl`) |
|---|---|
| median `/query` latency | 11.6 s |
| p95 latency | 29.9 s |
| retrieval hit@8 (answerable) | 16/16 |
| unanswerable refused | 4/4 |
| answerable wrongly refused | 7/16 |

Earlier runs and the bugs they exposed are described in the report;
their files are in `eval/run1_*` and `eval/run2_*`.

## AI assistance

I used **Claude Code** as a coding assistant on this project. It
was used for:

- proposing the corpus and drafting the 20 questions with their gold
  answers and passages (each checked against the saved `.rst` files; the
  `test_every_gold_quote_maps_to_a_chunk` test also checks the quotes);
- debugging the code: chunker, index, graph, API, evaluation script,
  Streamlit UI, and the unit tests;
- drafting this README and the report.

I reviewed the code and the evaluation output, ran the evaluation on my
machine, and the numbers in the report come from that run.
