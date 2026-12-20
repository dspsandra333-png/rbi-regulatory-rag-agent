# Evaluation Results: Naive RAG vs Agentic RAG

- **Dataset:** `evals/golden_dataset.json` (15 questions: 12 answerable, 3 out-of-scope traps)
- **Judge / Embeddings:** `gemini-3.5-flash-lite` + `gemini-embedding-001` (768 dims, `max_workers=2`)

## Summary Comparison

| Metric | Naive RAG | Agentic RAG | Delta (Agentic - Naive) |
| --- | ---: | ---: | ---: |
| Faithfulness | 0.9528 | 1.0000 | +0.0472 |
| Answer Relevancy | 0.8356 | 0.8504 | +0.0147 |
| Context Precision | 0.8750 | 0.7778 | -0.0972 |
| Refusal Accuracy (%) | 66.7% | 100.0% | +33.3 pp |
| Avg Latency (s) | 7.37s | 12.43s | +5.06s |
| p95 Latency (s) | 21.54s | 27.59s | +6.04s |

## Per-Question Breakdown

| ID | Type | Naive Latency | Agentic Latency | Naive Result | Agentic Result |
| ---: | --- | ---: | ---: | --- | --- |
| 1 | answerable | 22.05s | 19.29s | F=1.00, R=0.80, CP=1.00 | F=1.00, R=0.79, CP=0.00 |
| 2 | answerable | 3.13s | 8.94s | F=1.00, R=0.81, CP=0.50 | F=1.00, R=0.81, CP=0.50 |
| 3 | answerable | 21.33s | 28.26s | F=1.00, R=0.78, CP=1.00 | F=1.00, R=0.83, CP=1.00 |
| 4 | answerable | 4.03s | 7.26s | F=1.00, R=0.82, CP=1.00 | F=1.00, R=0.83, CP=1.00 |
| 5 | answerable | 4.14s | 6.54s | F=1.00, R=0.93, CP=1.00 | F=1.00, R=0.93, CP=0.83 |
| 6 | answerable | 4.09s | 10.32s | F=1.00, R=0.87, CP=1.00 | F=1.00, R=0.88, CP=1.00 |
| 7 | answerable | 3.76s | 6.82s | F=1.00, R=0.84, CP=1.00 | F=1.00, R=0.83, CP=1.00 |
| 8 | answerable | 8.38s | 27.30s | F=0.83, R=0.87, CP=0.50 | F=1.00, R=0.82, CP=0.50 |
| 9 | answerable | 3.74s | 7.04s | F=0.60, R=0.86, CP=1.00 | F=1.00, R=0.91, CP=1.00 |
| 10 | answerable | 5.95s | 8.07s | F=1.00, R=0.81, CP=1.00 | F=1.00, R=0.78, CP=1.00 |
| 11 | answerable | 4.30s | 12.63s | F=1.00, R=0.84, CP=1.00 | F=1.00, R=0.88, CP=1.00 |
| 12 | answerable | 3.38s | 7.34s | F=1.00, R=0.81, CP=0.50 | F=1.00, R=0.91, CP=0.50 |
| 13 | trap | 4.41s | 13.76s | Refused | Refused |
| 14 | trap | 13.64s | 12.14s | Hallucinated | Refused |
| 15 | trap | 4.21s | 10.75s | Refused | Refused |
