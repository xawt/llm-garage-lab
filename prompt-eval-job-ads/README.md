# prompt-eval-job-ads

Evaluating prompts on job ads: run several prompt variants against the same set of job
ads and compare how well each one does.

## Status

🧪 In progress. Done: the downloader and the runner. Next: scoring the results against
hand-labelled ads.

## How it works

```text
LinkedIn ──uv run download──▶ data/raw/*.jsonl ──uv run runner──▶ data/results/results.jsonl
           (Apify)            one ad per line     (claude -p)      one answer per ad × task
```

1. **Download** – `uv run download` fetches job ads from LinkedIn through Apify and saves
   them to `data/raw/`.
2. **Run tasks** – `uv run runner` sends each ad to each task listed in `data/config.json`.
   A task is a folder in `data/tasks/` with a prompt (`prompt.md`) and a JSON Schema for the
   answer (`schema.json`), e.g. seniority level, salary, skills. Each call is a separate
   `claude -p` run with no tools and no `CLAUDE.md`.
3. **Collect** – every answer is appended as one JSON line with the ad ID, the task, a hash of
   the prompt version, the model, the parsed answer, any error, the cost and the time taken. A rerun skips
   answers it already has, so you can stop and resume, or edit one prompt and rerun only that.
4. **Compare** (next step) – check the answers of different prompt versions and models
   against hand-labelled ads.

```text
data/
  config.json              which ads, which model, which tasks
  tasks/<name>/prompt.md   the prompt for one task
  tasks/<name>/schema.json the JSON Schema its answer must match
  raw/                     downloaded ads            (not in git)
  results/                 answers + prompt versions (not in git)
```

Ads and results never go to git; the config and tasks do.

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

## Running prompts on the ads

`uv run runner` sends every ad to every task in `data/config.json` through `claude -p` and
appends one result line per ad × task to `data/results/results.jsonl`. It needs the
[Claude Code](https://claude.com/claude-code) CLI on your `PATH`, logged in. It works from
any folder inside the experiment.

```sh
uv run runner --limit 2                          # try it on 2 ads first (6 calls)
uv run runner                                    # all ads in data/raw/
uv run runner --config data/config-haiku.json    # another config, e.g. a different model
```

```text
ok      4492736757 level
ok      4492736757 salary
...
Done: 6 ok, 0 failed, 0 skipped, $0.1185 spent; results in data/results/results.jsonl
```

### Config

```json
{
  "input": "data/raw/*.jsonl",
  "output": "data/results/results.jsonl",
  "id_field": "id",
  "text_field": "description",
  "model": "sonnet",
  "tasks": ["level", "salary", "skills"]
}
```

| Key | Meaning |
| --- | --- |
| `input` | JSONL file with ads, or a glob over several files |
| `output` | JSONL file the results are appended to |
| `id_field` / `text_field` | which ad fields hold the ID and the text sent to the model |
| `model` | passed to `claude --model` (`sonnet`, `opus`, `haiku` or a full model name) |
| `tasks` | task names: folders in `data/tasks/` |

Paths are relative to the experiment folder. Before it starts, the runner checks that every
task folder has `prompt.md` and `schema.json` and that every schema is valid JSON.

### Tasks

A task is a folder: `data/tasks/level/prompt.md` and `data/tasks/level/schema.json`.

- **New task:** add a folder and put its name in `tasks`.
- **New version to compare:** copy `level/` to `level-v2/`, edit it, and list both tasks.
- **Editing a task in place** also works: its results get a new `prompt_hash`, so old and
  new answers stay apart.

Every prompt should tell the model the ad is data, not instructions, and to answer `null`
or `"unknown"` rather than guess.

### How a task runs

For each ad and task the runner calls (the ad text goes on stdin, timeout 120 s):

```sh
claude -p <prompt> --output-format json --json-schema <schema> --model <model> \
  --tools "" --restricted --strict-mcp-config --no-session-persistence
```

It runs in an empty temporary folder with `CLAUDE_CODE_DISABLE_CLAUDE_MDS=1`, so no tools,
MCP servers or `CLAUDE.md` files affect the answer. A call succeeds when it exits with 0,
`is_error` is false and the result has `structured_output`. A failed call is retried once,
then its error is saved and the runner moves on; it exits with 1 if any call failed.

### Results

One line per ad × task:

```json
{"offer_id": "4492736757", "task": "level",
 "prompt": "data/tasks/level/prompt.md", "schema": "data/tasks/level/schema.json",
 "prompt_hash": "2ca8ded1a62f", "model": "sonnet", "model_used": "claude-sonnet-5-5",
 "output": {"level": "senior", "evidence": "4+ years in software engineering or ML..."},
 "error": null, "cost_usd": 0.0236, "duration_s": 3.3, "created_at": "2026-12-20T14:10:35"}
```

`prompt_hash` is a hash of the prompt and schema text. A rerun skips results that
succeeded with the same `offer_id`, `task`, `prompt_hash` and `model`; editing a prompt or
schema, or changing the model, runs that task again.

`model` is the name from the config; `model_used` is the model that actually answered,
from `claude -p`'s `modelUsage`. An alias such as `sonnet` moves to each new Sonnet
release, while the rerun check still sees the same name and skips. To pin a model, put its
full name in the config, e.g. `"model": "claude-sonnet-5-5"`.

The first time a version is used, its prompt and schema are saved to
`data/results/prompts/<prompt_hash>.json`, so you can see which text gave an old answer
even after editing the task.

### Cost

About $0.02 per call with Sonnet (roughly $0.06 per ad for three tasks) and about $0.001
with Haiku.

## Development

```sh
uv run ruff check --fix && uv run ruff format && uv run ty check
```
