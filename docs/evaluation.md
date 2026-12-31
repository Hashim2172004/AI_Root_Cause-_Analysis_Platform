# Evaluation and testing

## Local baseline

87 Python tests and five React tests passed. Ruff and the production build passed. The API tests run migrations against rca_test and exercise FastAPI with PostgreSQL, including authentication, workspace isolation, incident updates, ingestion and saved investigations. Vitest runs the React components in jsdom with mocked HTTP responses. It covers invalid files, viewer restrictions, search method selection, error recovery, escaped evidence and cited row selection.

### Retrieval

Each of 12 synthetic questions has one labeled source among four bundled documents. The benchmark uses the local MiniLM embedding model, isolated Qdrant storage and an in-memory sample collection. Hybrid search uses the cross-encoder when installed. The JSON records which reranker ran.

| Method | Correct first result | Found in first three | MRR@3 |
| --- | ---: | ---: | ---: |
| BM25 | 12/12 | 12/12 | 1.000 |
| Vector | 10/12 | 10/12 | 0.833 |
| Hybrid with cross-encoder | 12/12 | 12/12 | 1.000 |

MRR@3 averages reciprocal ranks, with zero for a miss. Vector search returned no source for “Why are sign-ins rejected?” and “JWT audience and issuer mismatch”. Both lexical and hybrid retrieval recovered the expected authentication runbook. The regression tests require at least 10 vector and 11 BM25 and hybrid first-place hits, plus MRR@3 of at least 0.8 per method. These are local regression thresholds.

### Root causes, agents and unsupported claims

The five-agent graph ranked the expected cause first and identified a unique leader in 7/7 synthetic incidents spanning pool exhaustion, deadlocks, memory, storage, DNS, refused connections and token expiry. Each positive case includes an incident naming the mechanism and a later failure on the same trace. All six weak or contradictory cases withheld a leader. The initial run incorrectly promoted “No deadlock detected”. The corrected negation rule passed the rerun.

All 13 reports kept cause confirmation open and passed checks on row references, quoted messages, incident IDs and titles, and evidence totals. Tests also inject fabricated evidence, irrelevant guidance, retrieval outages, ties and mismatched contexts. All 34 extractive answers matched the supplied passage and two searches abstained. The benchmark disables Ollama. Mocked generation tests cover missing and invalid citation numbers. A valid citation alone cannot establish factual support for free-form prose. Live generative hallucination rates and accuracy on production incidents remain unknown.

### Latency

One warm-up per operation followed by 20 sequential measurements on the local machine. P95 uses the nearest rank. Model initialization and cold starts are excluded.

| Operation | Median | P95 |
| --- | ---: | ---: |
| Parse 10,000 text rows | 650.73 ms | 667.62 ms |
| Hybrid retrieval and extractive answer | 13.19 ms | 14.22 ms |
| Parse and investigate 1,000 text rows | 98.92 ms | 105.58 ms |
| Local HTTP sample investigation, 20 rows | 61.22 ms | 69.14 ms |

The HTTP measurement uses the running sample endpoint and excludes sign-in and persistent workspace reads. These timings do not establish concurrent capacity. Repeat with representative incident histories and a larger knowledge base before setting production thresholds.

## Reproduce

From the project root, use the configured Python environment, local models and PostgreSQL service. Install the updated frontend lockfile with `npm.cmd --prefix apps/web ci` on a fresh checkout. Run the following in PowerShell.

```powershell
npm.cmd --prefix apps/web run build
npm.cmd --prefix apps/web test
.venv\Scripts\ruff.exe check apps tests scripts
.venv\Scripts\python.exe -m pytest -q
.venv\Scripts\python.exe -m scripts.evaluate --runs 20 --live
```

The last command writes `.local/evaluation.json` and requires the local API on port 8000. Omit `--live` for in-process benchmarks only. Pytest enforces quality checks. The benchmark records timing and per-query misses for comparison. Extend the labeled questions and cases in [scripts/evaluate.py](../scripts/evaluate.py) when adding new failure modes.
