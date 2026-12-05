# Evaluation summary

k = 8

| category | n | hit@k | hit (incl. retry) | gold in retained | all gold retrieved | wrongly refused |
|---|---|---|---|---|---|---|
| single_passage | 9 | 9/9 | 9/9 | 8/9 | 9/9 | 3/9 |
| table_lookup | 4 | 4/4 | 4/4 | 3/4 | 4/4 | 2/4 |
| multi_document | 2 | 2/2 | 2/2 | 2/2 | 2/2 | 1/2 |
| version_dependent | 1 | 1/1 | 1/1 | 0/1 | 1/1 | 1/1 |

Unanswerable refused: 4/4
Answerable wrongly refused: 7/16

Latency median: 11.64 s, p95: 29.91 s

Terminations: answered=9, refused_no_context=6, refused_generator=5
