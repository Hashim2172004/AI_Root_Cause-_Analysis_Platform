# Knowledge base

Open [Knowledge base](http://127.0.0.1:8000/#knowledge). Try one of the four demonstration questions. Demo search uses only bundled examples and never reads PostgreSQL documents.

For persistent search, sign in as an investigator and choose **Add source**. Paste a reviewed runbook, postmortem or note, or import a UTF-8 Markdown or TXT file. The browser sends the title, kind and text to the local API. Remove sensitive data first. Pattern masking covers only common credential formats. Titles are limited to 150 characters and 48 model tokens. Use at most 50,000 characters, 8,192 characters per line and 128 passages per source. Identical normalized bodies are rejected within a workspace.

**Find related guidance** in an incident searches its title and service. From a log entry, it searches the service, message and error code. Neither action indexes the incident or log. Select a source to inspect indexed text or permanently delete it after confirmation.

## Local runtime

- Install the locked Python environment with `uv sync --locked`, build React and apply migrations with `.venv\Scripts\python.exe -m alembic upgrade head`. Use [the backend guide](backend.md) for account and database setup.
- The embedding adapter uses sentence-transformers/all-MiniLM-L6-v2 revision `1110a243fdf4706b3f48f1d95db1a4f5529b4d41`. The current machine already has the files. On another machine, place the matching `tokenizer.json` and `onnx/model.onnx` in the default Hugging Face snapshot or set `RCA_MINILM_PATH` to the directory containing those two paths. The API does not download models.
- LangChain splits normalized text into passages targeting 192 tokens with 30 tokens of overlap. Each passage is embedded with the title. The CPU ONNX model produces 384-dimensional normalized vectors. Qdrant stores vectors and identifiers under `.local/qdrant` or `RCA_QDRANT_PATH`. Run a single API process per embedded index directory. Protect the directory and backups as sensitive data.
- PostgreSQL stores titles, source kinds, author, timestamp, content digest and normalized passages. Qdrant filters by workspace before ranking. PostgreSQL row-level policies and a second workspace check guard the retrieved text. A source must exist in PostgreSQL to appear in answers.
- Hybrid retrieval and second-stage ranking are enabled by default, including for incident and log guidance. Existing sources work without reindexing.
- Without a generator, answers quote the best match and list source passages. To enable synthesis, configure `RCA_OLLAMA_MODEL` in `.env` to an installed local Ollama model and restart. Questions and retrieved text then go to `127.0.0.1:11434`. Timeouts, missing citations and out-of-range references fall back to an extract. Citation numbering is checked, factual support still requires human review. No matching passages means no generation.
- PostgreSQL and Qdrant do not share a transaction. After a storage failure or restore, stop application writes and run `.venv\Scripts\python.exe -m apps.api.rebuild_knowledge .local/qdrant-rebuilt` with the migration account. Use a new directory each time. Set `RCA_QDRANT_PATH` to the completed directory and restart. Retain the previous directory until verification.

## Retrieval settings

Choose **Hybrid**, **BM25** or **Vector** in the dashboard. Set the source type and a case-insensitive title substring to narrow the search. Both filters apply together before scoring. To compare the unmodified first-stage results, disable **Rerank** and search again. Expand a citation to inspect its component scores.

- BM25 scores title and passage terms using k1 = 1.5 and b = 0.75. The tokenizer keeps technical identifiers such as DB_TIMEOUT and their components. A bounded in-process cache holds the four most recent filtered indexes. The first keyword search for a new source set reads all eligible passages from PostgreSQL. This is intended for local workspaces.
- Vector search uses MiniLM and Qdrant cosine similarity with a 0.33 floor. Workspace and eligible source IDs are mandatory Qdrant filters. BM25 can independently surface keyword hits below that floor.
- Hybrid search adds reciprocal ranks using 1 / (60 + rank) for each list containing the passage. Each list has at most max(24, 4 × limit) candidates. Reranking evaluates up to max(16, 3 × limit) before applying the final limit. Duplicate source and passage pairs are merged.
- The local CPU reranker uses cross-encoder/ms-marco-MiniLM-L-6-v2 revision 233902d25c440f23af6f7d6e94d2946bac0bee0a. The default directory is `.local/reranker`. To use another location set `RCA_RERANKER_PATH` to the directory containing `tokenizer.json` and `onnx/model_quint8_avx2.onnx` from that revision. Restart after installing the files. If the files are absent the UI reports term coverage reranking.
- The normalized weighted score combines the sigmoid of the cross-encoder output (0.75), query term coverage (0.15) and exact numeric or underscore identifier coverage (0.30 when applicable). The fallback uses coverage in place of the model score. Scores are ranking signals, not calibrated probabilities. Check the original passage before applying advice.

## API

Use the existing bearer token and X-Workspace-ID on workspace routes. All routes are relative to `/v1/knowledge`.

| Method and suffix | Purpose |
| --- | --- |
| GET collection | List authorized sources and passage counts |
| POST collection | Index a JSON document with title, kind and content |
| GET /{source_id} | Read the normalized passages |
| DELETE /{source_id} | Remove a document and its vectors |
| POST /ask | Submit a question, search settings and optional filters |
| POST /demo/ask | Search fixed public examples only |

Example request for either search endpoint

```json
{"question":"HTTP 503","method":"hybrid","kind":"Postmortem","title":"gateway","rerank":true,"limit":4}
```

Only question is required. Method accepts hybrid, bm25 or vector. Limit accepts 1–8 and defaults to 4. The API also accepts source_id as a UUID. The response includes method, reranker, answer, mode and ranked sources. Each source includes title, source ID, one-based passage number, text, first-stage score and optional bm25_score, vector_score, rrf_score and rerank_score. A null component means that stage did not score the passage. The returned order reflects the final ranking.
