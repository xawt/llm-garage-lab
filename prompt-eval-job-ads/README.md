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
# 5 ads for a keyword in a country
uv run download --keywords "python developer" --location Poland --limit 5

# fresh remote ads from the past week
uv run download --keywords "llm engineer" --posted-within week --workplace remote

# older ads that few people applied to
uv run download --keywords "ai engineer" --posted-within month --under-10-applicants

# a search set up on linkedin.com/jobs, with its own filters
uv run download --search-url "https://www.linkedin.com/jobs/search/?keywords=..."
```

A run prints two lines:

```
Delivered 1 job (1 with details) from 1 search.
Saved 1 ad to data/raw/2026-12-19_190635_ai-engineer.jsonl
```

### Options

| Option | What it does |
| --- | --- |
| `--keywords TEXT` | What to search for. LinkedIn syntax works: quotes, `OR`, `NOT` |
| `--location TEXT` | City, region or country, e.g. `Poland`. Without it the search is worldwide |
| `--search-url URL` | A LinkedIn search URL, used with or instead of `--keywords`; repeat for more |
| `--limit N` | Maximum ads per search, 1–1000 (default 25) |
| `--posted-within` | `any` (default), `hour`, `day`, `week` or `month` |
| `--workplace` | `remote`, `hybrid` or `on-site`; repeat for more than one |
| `--under-10-applicants` | Only ads with fewer than 10 applicants so far |
| `--no-skip` | Also return ads that are already saved (see below) |
| `--verbose` | Show the actor's full log from Apify |

Give `--keywords` or `--search-url`, or both. With `--search-url`, set the date filter
either in the URL or with `--posted-within`, not both, so they don't clash.

### Skipping ads you already have

Before each run, the downloader collects the `id` of every ad in `data/raw/*.jsonl` and
tells the actor to skip them. Skipped ads aren't returned, aren't charged and don't count
toward `--limit`, so each run brings up to `--limit` new ads. If there are none, no file is
written. Delete a file to download its ads again, or use `--no-skip`.

### Output

Each line is the actor's full output for one ad. The fields you'll use most:

| Field | Example |
| --- | --- |
| `id`, `url` | `4492736757`, `https://www.linkedin.com/jobs/view/4492736757/` |
| `title`, `companyName`, `location` | `ML Engineer (AI / LLM)`, … |
| `description` | Full ad text (`descriptionHtml` has the same as HTML) |
| `postedAt` | `2026-11-19` |
| `seniorityLevel`, `employmentType` | `Mid-Senior level`, `Full-time` |
| `skills` | `["Python", "TypeScript", "LLMs"]` |
| `salary`, `salaryMin`, `salaryMax`, `salaryCurrency` | Only when the company states pay; often `null` |
| `applicantsCount`, `applicantsText` | Count is often `null`; the text then says e.g. "Be among the first 25 applicants" |
| `status` | `open` or `closed` |

### Cost

About $1.30 per 1,000 ads plus $0.003 per search, billed to your Apify account.
A test run with `--limit 1` costs about half a cent.

### Data stays local

The files in `data/raw/` are ignored by git: job ads belong to the companies that posted
them and must not end up in this public repo. Only `data/raw/.gitkeep` is tracked.

## Development

```sh
uv run ruff check --fix && uv run ruff format && uv run ty check
```
