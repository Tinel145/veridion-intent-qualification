# Company Intent Qualification

A hybrid company ranker for the Veridion ML Engineer Intern challenge. A local embedding model retrieves candidates by meaning. Structured filters and profile evidence determine whether a company satisfies the request.

## Run locally

Place the challenge's `companies.jsonl` beside `solution.py`, or pass its path with `--data`. The commands below use Windows PowerShell. The project was tested with Python 3.14.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe dashboard.py
```

The dashboard opens at http://127.0.0.1:8765/. Try “ecom stores” or “Online stores in Romania using Shopify with over 40 employees.” Suggested searches appear while you type. Pick one to fill the field, then click **Qualify companies**. Broader suggestions identify the requirement they relax. Expand a qualified company to inspect its evidence, or export the result as JSON.

The first hybrid run downloads the public BGE model and encodes the company catalog. Subsequent runs reuse the index from `.model-cache`. Company profiles are processed locally. Use Ctrl+C to stop the server or `--port 8766` if the default port is occupied.

## CLI and evaluation

```powershell
.\.venv\Scripts\python.exe solution.py --query "Companies supplying packaging for cosmetics brands"
.\.venv\Scripts\python.exe solution.py --queries queries.txt --limit 477 --output results.json
.\.venv\Scripts\python.exe evaluate.py --output evaluation.json
.\.venv\Scripts\python.exe stress_test.py --output stress_results.json
.\.venv\Scripts\python.exe -m unittest -v
```

By default the engine checks a semantically ranked shortlist of up to 100 candidates after applying structured constraints. When the shortlist yields no qualified company, the engine checks the remaining eligible profiles before reporting no match. `--candidate-limit` adjusts this bound. Use `--mode rules` with either entry point for full-catalog evidence qualification without installing the model.

## Interpret the results

- `qualified` contains candidates with direct evidence for each requirement under the policy.
- `status` is `matched`, `no_match`, or `unsupported`. A no-match result means no profile in the catalog verified all criteria. Unsupported means the query contained wording or a requirement the parser could not verify. Both return an empty list of companies.
- `semantic_similarity` is cosine similarity for retrieval. Treat it as a ranking signal. The criterion excerpts explain the qualification decision.
- `retrieval` reports the search mode and the number of eligible, shortlisted and checked profiles.
- `profile_id` is the one-based source line in the catalog.

The query parser supports the 12 intent families in `queries.txt`, general online-store queries and selected variations in wording, location and numeric thresholds. Dashboard suggestions are alternative query texts. Missing or weak evidence is tracked in the offline evaluation reports. [WRITEUP.md](WRITEUP.md) explains the architecture, results, failure cases and scaling. [results.json](results.json) contains all 12 batch results. [evaluation.json](evaluation.json) and [judgments.csv](judgments.csv) contain the benchmark and its relevance judgments.

The stress report records the new-query probes, controlled profile scenarios, and the 25/50/100 candidate sweep.
