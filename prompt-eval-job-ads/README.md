# prompt-eval-job-ads

Evaluating prompts on job ads: run several prompt variants against the same set of job
ads and compare how well each one does.

## Status

🧪 In progress. Step one is done: a downloader that fetches LinkedIn job ads to work on.

## Setup

1. Get an Apify API token: Apify Console → Settings → API & Integrations.
2. In this folder, copy `.env.example` to `.env` and set `APIFY_TOKEN`.
3. Install dependencies: `uv sync`.

## Downloading job ads

`uv run download` runs the Apify actor
[`hydedata/linkedin-jobs-scraper`](https://apify.com/hydedata/linkedin-jobs-scraper)
and saves every ad, with its full description, as one JSON line in
`data/raw/<date>_<time>_<keywords>.jsonl`.

```sh
uv run download --keywords "python developer" --location Poland --limit 5
uv run download --keywords "llm engineer" --posted-within week --workplace remote
uv run download --search-url "https://www.linkedin.com/jobs/search/?keywords=..."
uv run download --help
```

Cost: about $1.30 per 1,000 ads plus $0.003 per search, billed to your Apify account.
`--limit` (default 25) caps the number of ads per search.

The files in `data/raw/` are ignored by git: job ads belong to the companies that posted
them and must not end up in this public repo.

## Development

```sh
uv run ruff check --fix && uv run ruff format && uv run ty check
```
