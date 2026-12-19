# AGENTS.md

Rules for coding agents working in LLM-garage-lab. This is a public monorepo of small,
independent LLM experiments.

## Layout

- One folder per experiment, named in kebab-case (e.g. `prompt-cache-bench`).
- Each experiment stands on its own: its own README, dependencies and entry point.
  Don't import code across experiments.
- An experiment folder may have its own `AGENTS.md` (plus a `CLAUDE.md` with `@AGENTS.md`)
  for rules that apply only there. Those add to this file and override it where they differ.
- When adding or changing an experiment, update the Experiments table in the root `README.md`.

## Python

- uv only: `uv init`, `uv add`, `uv run`, `uvx`. Never pip or a hand-activated `.venv`.
- Each Python experiment has its own `pyproject.toml` inside its folder.

## Secrets

- This repo is public. API keys go in a gitignored `.env` inside the experiment folder.
- Never commit, log or print secrets. Commit a `.env.example` with empty values instead.

## Data

- Downloaded or generated data (job ads, model outputs, caches) never goes to git: the
  repo is public and the data may belong to others.
- Keep the data folder in git with a `.gitkeep`, and ignore its contents in the
  experiment's own `.gitignore`, e.g. `data/raw/*` and `!data/raw/.gitkeep`.

## Git

- Branches: `<type>/<short-kebab-description>`, e.g. `feat/rag-playground`. Never commit
  to `main` directly; merge PRs with a merge commit, never squash or rebase.
- Atomic commits: one logical change per commit.
- Commit messages follow Conventional Commits, with the experiment folder as the scope:
  `feat(prompt-eval-job-ads): add scoring script`. Changes that touch the whole repo
  have no scope: `docs: update experiments table`.
- Stage files by name; never `git add .` or `git add -A`.
- No AI attribution in commits or PRs.

## Pull requests

- **Title** follows Conventional Commits, like commit messages: the experiment folder as the
  scope, then a short imperative description of the PR's purpose, not a list of changes.
  E.g. `feat(prompt-eval-job-ads): add scoring script`, `fix(prompt-eval-job-ads): handle ads
  without salary`. Changes that touch the whole repo have no scope: `docs: add PR standard`.
- **Description** uses this template, with the sections in this order:

  ```markdown
  ## 📌 What
  One or two sentences: what this PR does and where it fits in the repo.

  ## 🤔 Why
  The need behind the change, as a short lead-in followed by a list:
  - the problem it solves or what it enables
  - ...

  ## 🛠️ Changes
  - Added/Changed/Removed `path/or/name` – what it is or does
  - ...

  ## 🧪 How to test
  1. A step the reviewer runs, e.g. `cd prompt-eval-job-ads && uv sync`
  2. The command that shows the change working, and what to expect
  ```

- **Changes** has one bullet per file or component, starting with Added / Changed / Removed,
  then an en dash and a short description. Group closely related files in one bullet
  (e.g. `pyproject.toml` and `uv.lock`).
- **How to test** lists concrete steps a reviewer can run, in order, with the expected result.
  Leave the section out when the PR can't change how anything runs, e.g. README or
  `AGENTS.md` edits only.
- Keep it short and scannable: no long paragraphs, concrete names in backticks.
- **Before opening a PR**, review the changed code and suggest test cases for it (what to test,
  with which inputs, and the expected outcome). Don't write tests without explicit approval.
- **Merging**: merge commit only, subject `Merge PR #<n> (branch <branch-name>)`, empty body.
  Then delete the branch and return to an up-to-date `main`:

  ```sh
  gh pr merge <n> --merge --subject "Merge PR #<n> (branch <branch-name>)" --body "" --delete-branch
  git switch main && git pull --ff-only && git fetch --prune
  ```
