---
title: "RAG Q&A assistant over Python documentation: report"
---

# 1. Architecture and why

**Corpus.** CPython 3.12.7 docs for `datetime`, `time`, `pathlib` and `os.path`, saved as `.rst` source. These four give the brief's hard cases: format-code tables (datetime, time), near-identical entries (pathlib's `is_*` and `with_*` methods), many `versionchanged`/`deprecated` notes, and two overlapping pairs (pathlib ↔ os.path, datetime ↔ time). They are also well known to any 3B model, so the four unanswerable questions (os.utime, calendar, tempfile, glob) check whether it answers from memory.

**Pipeline.** `ingest.py` parses the `.rst` files with a small structure-aware chunker, embeds the chunks with `nomic-embed-text` through Ollama, and writes SQLite (chunks + metadata) plus a `.npy` matrix. The API loads that once, builds the LangGraph graph once, and serves `POST /query`. The LLM is `qwen2.5:3b-instruct` (4-bit, Ollama). Both models sit behind two tiny protocols (`LLM.complete`, `Embedder.embed`), so a different model is a config change.

**Graph.** `retrieve → grade → (generate | rewrite → retrieve | refuse)`, `generate → (verify | refuse)`, `verify → (accept | generate | refuse)`. Both retry loops use counters in state with limits from config (1 each). LangGraph's `recursion_limit` is a second guard.

**Bonus items.** A minimal Streamlit UI over `/query` (`ui.py`: answer, citations linked to the docs anchors, termination reason), and observability: a per-request node trace with timings in `logs/trace.jsonl` (API) and `eval/traces.jsonl` (evaluation).

**What I rejected.**
*An LLM-only sufficiency grader:* every check on CPU costs seconds, and a 3B model will often call context "sufficient" because it knows the answer anyway. So the grader has a deterministic first stage: if the question names an API (`os.utime`, `glob.glob`) that none of the candidates mention, the context is insufficient and the LLM is not called. Only otherwise does the LLM pick the useful passages.
*Pure dense retrieval:* identifiers like `%j` or `Path.is_junction` carry the meaning and embed poorly. I fuse BM25 (with a tokenizer that keeps dotted names and `%x` codes whole) with dense scores via reciprocal rank fusion, plus a small boost when the question names a chunk's API entry.
*A cross-encoder reranker:* better ranking, but another model and several seconds per query on 4 CPU cores.
*Chroma/FAISS:* ~600 chunks fit in one numpy matrix; brute force takes under a millisecond and adds no dependency.
*Parsing HTML:* the rendered page loses the entry/directive boundaries that the `.rst` makes explicit.

# 2. State schema

| Field | Written by | Read by | Why it exists |
|---|---|---|---|
| `question` | caller | grade, rewrite, generate | the user's text; never changed |
| `queries` | caller, rewrite | retrieve, rewrite, refuse | queries tried, latest last; the refusal names them |
| `top_k` | caller, rewrite | retrieve | the retry widens the search (8 → 12) |
| `retrieved` | retrieve | (returned) | all chunk ids seen, rank order, across attempts |
| `candidates` | retrieve | grade | best `grade_k` of the latest attempt |
| `retained` | grade | generate, verify | what survived grading; passages are numbered from this |
| `sufficient` | grade | `after_grade` | the explicit sufficiency decision |
| `grade_note` | grade | refuse | why; quoted in the refusal |
| `retrieval_retries` | rewrite | `after_grade` | bounds the rewrite loop |
| `answer` | generate, refuse | `after_generate`, verify | draft, then final answer or refusal text |
| `citations` | generate, refuse | verify | `{doc, location, chunk_id}` parsed from `[n]` markers |
| `verified` | generate (reset), verify | `after_verify`, refuse | `None` until verify runs |
| `verify_note` | verify | generate, refuse | what failed; fed back into the regeneration |
| `generation_retries` | generate | `after_verify` | bounds the regenerate loop |
| `refused`, `termination` | accept, refuse | caller | the outcome |
| `trace` | every node (append reducer) | API, evaluate | node visits with timings |

**How each path ends.** `answered`: grade sufficient → generate → verify passes → accept. `refused_no_context`: grade insufficient twice (the first time triggers one rewrite + wider retrieval). `refused_generator`: the generator replies `NOT_IN_CONTEXT` even though the grader kept passages. `refused_unverified`: verification failed, one regeneration with the failure as feedback also failed. `timeout`: set by the API (504) if the run exceeds `request_timeout_s`. Retries returned = `retrieval_retries + generation_retries`. No edge goes backwards without spending a counter, so the longest run is retrieve, grade, rewrite, retrieve, grade, generate, verify, generate, verify, refuse: 10 node visits. Tests force every path with a scripted fake LLM, including garbage model output.

# 3. Chunking and retrieval

**Strategy.** Pass 1 flattens every table (grid, simple and `list-table`) into one line per row, labelled with the column headers, so each row stands alone. Pass 2 walks the file. Each column-0 entry directive (`.. method:: Path.exists`) plus its indented body becomes one `entry` chunk, with its `versionchanged`/`deprecated` notes, because they sit inside the body. Other text is grouped by heading. Chunks over 1200 characters are split at blank lines, or on row lines for tables with the header line repeated, and every piece keeps the entry signature. Metadata: `doc`, heading path, fully qualified entry name, the docs-site anchor (`pathlib.Path.exists`, or the heading's label/slug), kind, and the version notes it contains. A citation like `pathlib.rst · Concrete paths > Querying file type and status > pathlib.Path.exists #pathlib.Path.exists` opens the right spot on docs.python.org.

**Table example** (`time-0003`, from the grid table in time's introduction):

```
[time.rst | Introduction]
Table columns: From | To | Use
From: seconds since the epoch; To: struct_time in UTC; Use: gmtime
From: struct_time in UTC; To: seconds since the epoch; Use: calendar.timegm
...
```

**Function entry example** (`pathlib-0052`):

```
[pathlib.rst | Concrete paths > Querying file type and status]
pathlib.Path.exists(*, follow_symlinks=True)
Return `True` if the path points to an existing file or directory.
This method normally follows symlinks; to check if a symlink exists, add
the argument `follow_symlinks=False`. ...
Changed in version 3.12:
   The follow_symlinks parameter was added.
```

**Measured.** With the real embedder (run on the laptop below), a gold chunk was in the top 8 for all 16 answerable questions, and in the top 4 shown to the grader for all of them. Gold passages are matched to chunks by `rag/matching.py`: same document, and the quoted words appear in order in the chunk (up to 3 extra tokens between them, which absorbs the column labels I add to table rows). This is lenient in one way: the q05 quote ("only the difference between the results of two calls is valid") also appears in the `perf_counter`/`process_time` entries, and those count as hits. Every gold quote maps to at least one chunk, and a unit test checks that. I did not run a dense-only ablation on the laptop, so I can't claim a measured gain for the hybrid search. The cloud tests used a hashing embedder, which is effectively BM25-only, and still ranked the gold chunk first for 12 of 16.

# 4. Grading, recovery, refusal and verification

*Sufficiency:* (a) every API-looking name in the question (string literals ignored) must appear in some candidate, otherwise it is insufficient with no LLM call; (b) the LLM sees the top 5 candidates (each cut to 900 characters) and returns JSON `{useful: [...], answerable: bool}`. The context is sufficient only if `answerable` is true and at least one passage is useful. *Recovery:* the LLM rewrites the question into a search query using API names, and retrieval widens to k = 12. One retry. *Refusal:* names the documents searched, the queries tried, and the grader's reason. *Verification:* first deterministic: there must be at least one citation, and every `[n]` must point to a retained passage. Then an LLM check against only the cited passages returns `{supported, problem}`. On failure the generator runs once more with the problem as feedback. A second failure is a refusal (`refused_unverified`), never a silent answer.

**Cost.** Per-node times from the run 2 traces: retrieve about 2.3 s (almost all of it the embedding call), grade 2 to 30 s (median about 10 s), generate 4 to 25 s, verify 1.5 to 20 s. The prompt prefill on CPU dominates every LLM step, so the grader sees passages capped at 800 characters while the generator sees full chunks. The deterministic first stage makes unanswerable questions cheap: 3.7 to 8.3 s, all of it one rewrite call and two retrievals. A regeneration adds one generate and one verify call, roughly 5 to 15 s.

# 5. Evaluation

**Setup.** Measured on my laptop, not the target server: Intel i3-1115G4 (2 cores / 4 threads), 7.7 GB RAM, about 1.7 GB of it free when the run started, so part of the model was paged out. Windows 11, Python 3.12.10, Ollama 0.40.21, `qwen2.5:3b-instruct` Q4_K_M, `nomic-embed-text`, CPU only (`num_gpu: 0`, `num_thread: 4`). `results.jsonl` is run 3. Runs 1 and 2 are kept in `eval/run1_*` and `eval/run2_*`.

**Three runs, because the first two exposed bugs.** Run 1 refused all 16 answerable questions: qwen 3B filled the JSON fields of the grader and verifier with the answer itself or my placeholder text, and quoted ranges like `[0, 6]` were parsed as invalid citations. I switched to plain-text replies (passage numbers, YES/NO) and stricter citation parsing. Run 2 accepted two replies of the form `[1] [2] NOT_IN_CONTEXT` as answers, because only the prefix was checked. I fixed that, and run 3 is the final run. I made no other changes between runs, and the questions never changed. These were fixes to parsing defects, but they were found on the evaluation set, so the numbers are not from a held-out set.

| | run 1 | run 2 | run 3 (final) |
|---|---|---|---|
| answerable answered | 0/16 | 11/16 | 9/16 |
| unanswerable refused | 4/4 | 4/4 | 4/4 |
| answerable wrongly refused | 16/16 | 5/16 | 7/16 |
| median / p95 latency | 64.3 s / 88.9 s | 23.5 s / 63.4 s | **11.6 s / 29.9 s** |

**Retrieval and refusal, run 3 (k = 8).**

| category | n | hit@8 in `retrieved` | gold in `retained` | wrongly refused |
|---|---|---|---|---|
| single_passage | 9 | 9/9 | 8/9 | 3/9 |
| table_lookup | 4 | 4/4 | 3/4 | 2/4 |
| multi_document | 2 | 2/2 (both gold passages) | 2/2 | 1/2 |
| version_dependent | 1 | 1/1 | 0/1 | 1/1 |

Unanswerable: 4/4 refused, all by the deterministic name check (the API was not in any candidate), before the LLM grader ran. That is the honest caveat: none of the four tested the LLM grader's own judgment. Answerable: 7/16 wrongly refused. Retrieval is not the bottleneck. The grader dropped the gold chunk 3 times, and the generator declined with gold in context 4 times.

**Held-out check.** Because runs 1 to 3 were debugged on these 20 questions, I wrote 6 new ones after run 3 (`eval/holdout_questions.jsonl`: 3 single-passage, 1 table, 2 unanswerable near-misses about shutil and os.stat) and ran the run-3 code once. Gold was in the top 8 for 4/4, 3/4 answerable were answered (correctness of those 3 not hand-checked), and 2/2 unanswerable were refused. The median was 28 s, because the laptop was busier during that run. It's too small a set to prove anything, but it doesn't suggest the main numbers are an artefact of the debugging.

**Groundedness (9 answered).** I split each answer into factual claims and checked each one against its cited passages. The annotation was drafted with Claude reading the passages and then checked by hand; there is no LLM judge in these numbers. Result: 14 of 19 claims supported, and 4 of 9 answers fully supported (q01, q04, q09, q10). Unsupported claims: q02 "returns `lib.tar.gz`" (wrong; the passage says `lib.gz`), q06 "hours are converted to days" (hours become seconds), q08 "a junction is a type of symbolic link", q15 "Path.exists returns True for broken symlinks" (it follows the link, so it returns False), and q11, which is right (`Path.resolve`) but cites the PurePath intro chunk instead of the table row it had retained. The verifier passed all five, so the LLM verifier is the weakest node: it catches format problems and some fabrication, not subtle errors.

**Three traced failures.**

*q02 (with_stem):* retrieved `pathlib-0035` (the with_stem entry, rank 1), and the grader kept it. The generator answered `lib.tar.gz`, apparently assuming the stem was `lib.tar`. It was regenerated once and came back the same. The verifier said YES although the passage's own example shows `lib.gz`. *Single fix:* a deterministic verification step that checks literal values (quoted strings, numbers, code) in the answer appear in the cited passage. `lib.tar.gz` does not, `lib.gz` does.

*q13 (tm_wday range):* the gold chunk `time-0032` (the struct_time entry with the flattened list-table) was rank 1. The grader replied `6, 7` on both attempts: it was reading the row indices inside the table (`6 | tm_wday`), not passage labels, so no valid passage was kept and the question was refused as no-context. *Single fix:* label passages with letters (`[A]`, `[B]`) in the grading prompt, so numbers inside table rows can't be confused with passage labels.

*q16 (utcnow, version_dependent):* the gold chunk `datetime-0070` (utcnow, with the `Deprecated since version 3.12` note) was rank 1. The grader kept `datetime-0069` (`now`) and `datetime-0110` instead, so the generator correctly found no answer in them and declined (`refused_generator`, 1 retry, 32.8 s). *Single fix:* always retain the top-ranked candidate whose API entry is named in the question (the store already computes that entry match for the boost). The question names `datetime.utcnow`, so the gold chunk could not have been dropped.

# 6. What the local setup cost, and what I'd change

**Quality.** A 3B model is a weak judge. Every LLM decision node (grade, verify) made errors that are visible above, and prompt format mattered more than prompt wording: JSON output from qwen 3B was unusable for grading. The design gives up recall for caution. 7/16 wrong refusals against 1 wrong answer is the trade-off I'd rather defend for a docs assistant, but it is too conservative.

**Time.** Median 11.6 s and p95 29.9 s on a 2-core laptop with paging. The p95 cases are questions that hit a retry. On the 4-core, 16 GB target I'd expect lower numbers, but I haven't measured them there. The budget forced capping grader passages at 800 characters and making the name check deterministic.

**With a GPU or two more weeks.**
1. Use a 7B or 8B model for the grade and verify steps only. They are short-output calls, so a GPU makes them nearly free, and they are where the errors are.
2. Add the three fixes from the failure traces: literal-value verification, letter labels for passages, and always retaining the named entry.
3. Add a cross-encoder reranker before grading, and an ablation (dense only vs. BM25 only vs. hybrid) on a larger question set. 20 questions can't separate the options.
4. Hold out a second question set for the final numbers, since these 20 were used to find bugs.
5. Fix the rewrite step echoing its own instructions. Asked "What can you answer?", the second search was "module.function or Class.method key terms...", copied from the prompt. Refusing that question is correct, since it isn't about the docs, but the retry was wasted. A guard that falls back to the original question when the rewrite overlaps the prompt text would fix it. The refusal text is also written for a developer, and the UI should show a plain scope sentence instead.
6. Strip the stray citation tokens ("[1] [2]" at the start of answers) in post-processing.
