# Company Intent Qualification

A hybrid company ranker for the Veridion ML Engineer Intern challenge. A local embedding model retrieves candidates by meaning. Structured filters and profile evidence determine whether a company satisfies the request.

## Run locally

Place the challenge's `companies.jsonl` beside `solution.py`, or pass its path with `--data`. The commands below use Windows PowerShell. The project was tested with Python 3.14.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe dashboard.py
```

The dashboard opens at http://127.0.0.1:8765/. Choose an example or try “Companies supplying packaging for cosmetics brands.” Expand a company to inspect its evidence, filter by group, or export the result as JSON.

The first hybrid run downloads the public BGE model and encodes the company catalog. Subsequent runs reuse the index from `.model-cache`. Company profiles are processed locally. Use Ctrl+C to stop the server or `--port 8766` if the default port is occupied.

## CLI and evaluation

```powershell
.\.venv\Scripts\python.exe solution.py --query "Companies supplying packaging for cosmetics brands"
.\.venv\Scripts\python.exe solution.py --queries queries.txt --limit 477 --output results.json
.\.venv\Scripts\python.exe evaluate.py --output evaluation.json
.\.venv\Scripts\python.exe stress_test.py --output stress_results.json
.\.venv\Scripts\python.exe -m unittest -v
```

By default the engine checks up to 100 semantically ranked candidates per query after applying structured constraints. `--candidate-limit` adjusts this bound. Use `--mode rules` with either entry point for full-catalog evidence qualification without installing the model.

## Interpret the results

- `qualified` contains candidates with direct evidence for each requirement under the policy.
- `needs_review` contains candidates with missing or partial evidence. An online merchant can appear here if its platform is unspecified.
- `semantic_similarity` is cosine similarity for retrieval. Treat it as a ranking signal. The criterion excerpts explain the qualification decision.
- `retrieval` reports the search mode and how many profiles survive the filters and make the shortlist.
- `profile_id` is the one-based source line in the catalog.

The query parser supports the 12 intent families in `queries.txt` and variations in wording, location and numeric thresholds. Other English queries use semantic search across the catalog and return up to 25 unverified suggestions. Rules mode requires a recognized query. [WRITEUP.md](WRITEUP.md) explains the architecture, results, failure cases and scaling. [results.json](results.json) contains all 12 batch results. [evaluation.json](evaluation.json) and [judgments.csv](judgments.csv) contain the benchmark and its relevance judgments.

The stress report records the new-query probes, controlled profile scenarios, and the 25/50/100 candidate sweep.
