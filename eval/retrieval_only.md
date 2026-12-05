# Evaluation summary

Retrieval-only run (no grading or generation).

k = 8

| category | n | hit@k | hit (incl. retry) | gold in retained | all gold retrieved | wrongly refused |
|---|---|---|---|---|---|---|
| single_passage | 9 | 9/9 | 9/9 | 9/9 | 9/9 | 0/9 |
| table_lookup | 4 | 4/4 | 4/4 | 4/4 | 4/4 | 0/4 |
| multi_document | 2 | 2/2 | 2/2 | 2/2 | 2/2 | 0/2 |
| version_dependent | 1 | 1/1 | 1/1 | 1/1 | 1/1 | 0/1 |

Unanswerable refused: 0/4
Answerable wrongly refused: 0/16

Latency median: 0.08 s, p95: 0.2 s

Terminations: n/a=20
