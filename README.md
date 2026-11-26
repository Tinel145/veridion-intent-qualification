# Company Intent Qualification

An offline, evidence-based company ranker for the Veridion ML Engineer Intern challenge. It compiles supported English queries into structured filters and business criteria, then returns qualified companies and candidates requiring review. Each result shows which profile fields support its classification.

## Run locally

Use Python 3.10 or later. Place the challenge's `companies.jsonl` beside `solution.py`, or supply its path with `--data`. The project uses only the Python standard library.

```powershell
python solution.py --query "Logistics companies in Romania"
python solution.py --queries queries.txt --limit 477 --output results.json
python evaluate.py --output evaluation.json
python -m unittest -v
```

Use `--limit` to control the number of returned entries per group. The counts still describe all matches after deduplication. A single query returns an object and batch mode returns one object per query. The shipped results cover all 12 challenge examples. Unsupported formulations return an explicit error. See `queries.txt` for supported forms.

## Open the web dashboard

```powershell
python dashboard.py
```

The browser opens at http://127.0.0.1:8765/. Choose a challenge example or enter a supported query in English. Expand a company to inspect its evidence, use the filters to focus on qualified or review candidates, and export the current result as JSON. Press Ctrl+C in the terminal to stop the server.

Use `--port 8766` if the default port is already occupied. The `--no-browser` flag starts only the server. The dashboard supports `--data` for an alternate JSONL path.

## Interpret the results

- `qualified` contains candidates with positive catalog evidence for each requirement under the documented policy.
- `needs_review` contains plausible candidates with missing or partial evidence. For example, an online merchant can appear here if its platform is unspecified.
- `profile_id` is the one-based source line in the supplied catalog. Review excerpts refer to the dataset snapshot and can be traced back to that line.

[WRITEUP.md](WRITEUP.md) explains the design, development evaluation, failure cases, and scaling. [results.json](results.json) contains the full batch output. [evaluation.json](evaluation.json) contains the measured comparison and per-query rankings. [judgments.csv](judgments.csv) contains the profile-level relevance judgments used in that comparison.
