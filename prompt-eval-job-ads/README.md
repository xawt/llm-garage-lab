# prompt-eval-job-ads

Evaluating prompts on job ads: run several prompt variants against the same set of job
ads and compare how well each one does.

## Status

🧪 In progress. Done: the downloader, the runner and the grader. Next: checking the grader
against hand-graded answers.

## How it works

```text
LinkedIn ──uv run download──▶ data/raw/*.jsonl ──uv run runner──▶ data/results/results.jsonl
           (Apify)            one ad per line     (Haiku)          one answer per ad × task
                                                                          │
                              report: mean score per model ◀──uv run grade┘
                              data/results/grades.jsonl          (Opus)
```

1. **Download** – `uv run download` fetches job ads from LinkedIn through Apify and saves
   them to `data/raw/`.
2. **Run tasks** – `uv run runner` sends each ad to each task listed in `data/config.json`.
   A task is a folder in `data/tasks/` with a prompt (`prompt.md`) and a JSON Schema for the
   answer (`schema.json`), e.g. seniority level, salary, skills. Each call is a separate
   `claude -p` run with no tools and no `CLAUDE.md`.
3. **Collect** – every answer is appended as one JSON line with the ad ID, the task, a hash of
   the prompt version, the model, the parsed answer, any error, the cost and the time taken.
   A rerun skips answers it already has, so you can stop and resume, or edit one prompt and
   rerun only that.
4. **Grade** – `uv run grade` has a stronger model (Opus) check each answer against the ad:
   strengths, weaknesses, reasoning and a score from 1 to 10. It ends with a report of the
   mean score per model, task and prompt version.

```text
data/
  config.json              which ads, which models, which tasks
  tasks/<name>/prompt.md   the prompt for one task
  tasks/<name>/schema.json the JSON Schema its answer must match
  grader/prompt.md         the grader's instructions and 1–10 scale
  grader/schema.json       the shape of a grade
  raw/                     downloaded ads                     (not in git)
  results/                 answers, grades, prompt versions   (not in git)
```

Ads, answers and grades never go to git; the config, tasks and grader prompt do.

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
uv run runner --config data/config-sonnet.json   # another config, e.g. a different model
```

```text
ok      4492736757 level
ok      4492736757 salary
...
Done: 6 ok, 0 failed, 0 skipped, $0.0059 spent; results in data/results/results.jsonl
```

### Config

```json
{
  "input": "data/raw/*.jsonl",
  "output": "data/results/results.jsonl",
  "id_field": "id",
  "text_field": "description",
  "model": "haiku",
  "tasks": ["level", "salary", "skills"],
  "grader": {
    "model": "claude-opus-5-5",
    "output": "data/results/grades.jsonl"
  }
}
```

| Key | Meaning |
| --- | --- |
| `input` | JSONL file with ads, or a glob over several files |
| `output` | JSONL file the results are appended to |
| `id_field` / `text_field` | which ad fields hold the ID and the text sent to the model |
| `model` | passed to `claude --model` (`sonnet`, `opus`, `haiku` or a full model name) |
| `tasks` | task names: folders in `data/tasks/` |
| `grader.model` | the grading model; a full name keeps scores comparable over time |
| `grader.output` | JSONL file the grades are appended to |

One config runs one model. To compare models, change `model` (or use a second config) and
run again: answers and grades are kept per model, and the report shows each model apart.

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

About $0.001 per call with Haiku (roughly $0.003 per ad for three tasks) and about $0.02
with Sonnet.

## Grading the answers

`uv run grade` sends each answer to the grader model (Opus) and appends one grade per answer
to `data/results/grades.jsonl`, then prints a report.

```sh
uv run grade --limit 2    # grade 2 answers first and check the cost
uv run grade              # grade every answer that has no grade yet
uv run grade --report     # only print the report; no calls, no cost
```

```text
 8/10  sonnet 4492736757 level
10/10  sonnet 4492736757 salary
Graded: 2 ok, 0 failed, 0 already graded, $0.0881 spent; grades in data/results/grades.jsonl

Grader: claude-opus-5-5, prompt ade47a70fc06
model                task       prompt         n  mean  min  max  pending  failed
haiku                ALL                       0     -    -    -        6       0
sonnet               level      2ca8ded1a62f   1   8.0    8    8        3       0
sonnet               salary     ee44687b6929   1  10.0   10   10        3       0
sonnet               ALL                       2   9.0    8   10       10       0
```

In the report, `n` is the number of graded answers, `pending` the answers not graded yet,
and `failed` the extractions that returned an error. Failed extractions aren't graded and
don't count toward the mean, but they show up, so a model that often fails doesn't look good.

### What the grader sees

For each answer, `data/grader/prompt.md` is the prompt and stdin holds four tagged parts:

```text
<task_prompt> the prompt the answer was made with </task_prompt>
<schema>      the JSON Schema it had to match      </schema>
<job_ad>      the ad text                          </job_ad>
<answer>      the model's answer as JSON           </answer>
```

- The task prompt and schema come from the snapshot in `data/results/prompts/<hash>.json`, so
  an old answer is graded against the prompt that produced it, not the current one.
- The grader isn't told which model wrote the answer, so the grade is blind.
- The prompt tells it to check correctness, completeness and following the task, with a 1–10
  scale. Any invented value caps the score at 3.

### Grades

```json
{"offer_id": "4492736757", "task": "level", "prompt_hash": "2ca8ded1a62f",
 "model": "sonnet", "model_used": "claude-sonnet-5-5",
 "grader_model": "claude-opus-5-5", "grader_model_used": "claude-opus-5-5",
 "grader_hash": "ade47a70fc06",
 "strengths": ["The evidence quote ... matches the ad's Requirements word for word.", "..."],
 "weaknesses": ["The title is just \"ML Engineer\" with no seniority word. ...", "..."],
 "reasoning": "The answer is supported by the ad and nothing in it is invented. ...",
 "score": 8, "error": null, "cost_usd": 0.0567, "duration_s": 8.39,
 "created_at": "2026-12-20T17:50:13"}
```

`grader_hash` is a hash of the grader prompt and schema. A rerun skips answers that already
have a grade from the same `grader_hash` and `grader_model`; editing the grader prompt grades
everything again, and the report only uses grades from the current grader.

### Cost

About $0.03–0.06 per grade with Opus, so grading costs much more than extracting with Haiku.
Use `--limit` to try a change on a few answers first.

## Ideas

Not built yet; collected along the way.

### Trusting the grader

- **Calibrate against hand grades** – grade a handful of answers yourself and compare them
  with Opus. The only way to know whether the grader can be trusted.
- **Check grading stability** – grade the same answer 2–3 times and look at the spread of
  scores.
- **Pairwise comparison** – show the grader two answers (e.g. Haiku and Sonnet) side by side
  and ask which is better; often more reliable than an absolute 1–10 score.
- **Programmatic checks** – no model needed, e.g. do the salary numbers or the `evidence`
  quote actually appear in the ad text. Free and deterministic.
- **Rubric per task** – an optional `data/tasks/<name>/rubric.md` with criteria the grader
  adds to its shared prompt.

### Lower cost

- **A short `--system-prompt`** – replaces Claude Code's own system prompt (about 3,500
  tokens per call), probably the biggest saving per call.
- **One call per ad** – merge the task schemas so the ad and the system prompt are sent once
  instead of once per task, at the cost of grading tasks separately.
- **The Messages API directly** – no agent overhead and exact token counts; needs an API key
  and is billed per call.

### Runner

- **Parallel calls** – a `--jobs N` option to run several calls at once.
- **`--dry-run`** – print the commands and prompts without calling the model.
- **Confirm no `CLAUDE.md` reaches the model** – one call that asks the model what it sees
  in its context, with and without `CLAUDE_CODE_DISABLE_CLAUDE_MDS`.
- **Unit tests** – with a fake `claude`: prompt hashes, config errors, skipping done
  results, retries, `check_grade`, and the report numbers.

### Downloader

More of the Apify actor's filters as options:

- `--exclude` – words that must not appear in the ad, and `--strict` for exact keyword
  matching
- `--experience` – experience level
- `--salary-only` – only ads that state a salary
- `--description-keyword` – words the description must contain
- `--min-applicants` – would have to filter after download, and `applicantsCount` is often
  empty
- `--job-url` – download specific ads by URL

## Development

```sh
uv run ruff check --fix && uv run ruff format && uv run ty check
```
