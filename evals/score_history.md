# Score history

Known-answer test set (evals/known_answers.yaml), one line per full run of `python evals/run_known_answers.py`.
Cost is what the run would cost at the model's paid prices, even when a free tier was used.

| Date | Label | Model | Aggregation | Filter | Join | Can't answer | Total | Cost (run / per question) | Median time | Slowest | Notes |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 2026-12-22 00:03 | baseline | gemini-3.5-flash-lite | 9/9 | 7/8 | 8/11 | 0/8 | **24/36 (67%)** | $0.0385 / $0.00107 | 4.9 s | 25.7 s | superseded: tests AG03, JO02, JO10 corrected after this run |
| 2026-12-22 00:18 | baseline | gemini-3.5-flash-lite | 9/9 | 7/8 | 9/11 | 0/8 | **25/36 (69%)** | $0.0385 / $0.00107 | 9.2 s | 24.9 s |  |
