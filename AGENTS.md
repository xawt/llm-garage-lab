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

## Git

- Branches: `<type>/<short-kebab-description>`, e.g. `feat/rag-playground`. Never commit
  to `main` directly; merge PRs with a merge commit, never squash or rebase.
- Atomic commits: one logical change per commit.
- Commit messages follow Conventional Commits, with the experiment folder as the scope:
  `feat(prompt-eval-job-ads): add scoring script`. Changes that touch the whole repo
  have no scope: `docs: update experiments table`.
- Stage files by name; never `git add .` or `git add -A`.
- No AI attribution in commits or PRs.
