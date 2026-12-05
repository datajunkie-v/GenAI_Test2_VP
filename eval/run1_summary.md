# Evaluation summary

k = 8

| category | n | hit@k | hit (incl. retry) | gold in retained | all gold retrieved | wrongly refused |
|---|---|---|---|---|---|---|
| single_passage | 9 | 9/9 | 9/9 | 9/9 | 9/9 | 9/9 |
| table_lookup | 4 | 4/4 | 4/4 | 4/4 | 4/4 | 4/4 |
| multi_document | 2 | 2/2 | 2/2 | 2/2 | 2/2 | 2/2 |
| version_dependent | 1 | 1/1 | 1/1 | 1/1 | 1/1 | 1/1 |

Unanswerable refused: 4/4
Answerable wrongly refused: 16/16

Latency median: 64.31 s, p95: 88.91 s

Terminations: refused_unverified=10, refused_no_context=5, refused_generator=5
