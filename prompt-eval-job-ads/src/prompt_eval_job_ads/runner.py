"""Run every task (prompt + JSON schema) from a config on every job ad through `claude -p`."""

import argparse
import json
import sys
import tempfile
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from prompt_eval_job_ads.common import (
    DEFAULT_CONFIG,
    PROJECT_DIR,
    CallResult,
    ConfigError,
    call_claude,
    input_files,
    prompt_hash,
    read_config,
    read_jsonl,
    read_prompt_and_schema,
    rel,
)

TASKS_DIR = PROJECT_DIR / "data" / "tasks"
TIMEOUT_S = 120
ATTEMPTS = 2  # the first call plus one retry


@dataclass(frozen=True)
class Task:
    """One prompt with its schema, run on every ad."""

    name: str
    prompt_path: str  # relative to the experiment folder
    schema_path: str
    prompt: str
    schema: str  # compact JSON, as passed to --json-schema
    prompt_hash: str


@dataclass(frozen=True)
class Config:
    """The runner config, with paths resolved against the experiment folder."""

    inputs: list[Path]
    output: Path
    id_field: str
    text_field: str
    model: str
    tasks: list[Task]


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Parse the command line."""
    parser = argparse.ArgumentParser(
        prog="runner",
        description="Run every task from the config on every job ad through `claude -p`.",
    )
    parser.add_argument(
        "--config",
        type=Path,
        default=DEFAULT_CONFIG,
        help="path to the config JSON (default: data/config.json)",
    )
    parser.add_argument("--limit", type=int, help="process only the first N ads")
    args = parser.parse_args(argv)
    if args.limit is not None and args.limit < 1:
        parser.error("--limit must be at least 1")
    return args


def load_task(name: str) -> Task:
    """Read data/tasks/<name>/prompt.md and schema.json, checking the schema is valid JSON."""
    prompt_path, schema_path = TASKS_DIR / name / "prompt.md", TASKS_DIR / name / "schema.json"
    prompt, schema = read_prompt_and_schema(prompt_path, schema_path, f"task {name!r}")
    return Task(
        name, rel(prompt_path), rel(schema_path), prompt, schema, prompt_hash(prompt, schema)
    )


def load_config(path: Path) -> Config:
    """Read the config and check that every file it names exists and every schema is JSON."""
    raw = read_config(path)
    try:
        inputs = input_files(raw["input"])
        names = raw["tasks"]
        if not names:
            raise ConfigError("config has no tasks")
        if len(set(names)) != len(names):
            raise ConfigError("config lists a task more than once")

        return Config(
            inputs=inputs,
            output=PROJECT_DIR / raw["output"],
            id_field=raw["id_field"],
            text_field=raw["text_field"],
            model=raw["model"],
            tasks=[load_task(n) for n in names],
        )
    except KeyError as e:
        raise ConfigError(f"config is missing the key {e}") from e


def save_snapshots(tasks: list[Task], output: Path) -> None:
    """Save each prompt version once, as prompts/<hash>.json next to the results file."""
    folder = output.parent / "prompts"
    folder.mkdir(parents=True, exist_ok=True)
    for task in tasks:
        path = folder / f"{task.prompt_hash}.json"
        if not path.exists():
            snapshot = {
                "task": task.name,
                "prompt_hash": task.prompt_hash,
                "prompt": task.prompt,
                "schema": json.loads(task.schema),
            }
            path.write_text(json.dumps(snapshot, ensure_ascii=False, indent=2) + "\n")


def done_keys(output: Path) -> set[tuple[str, str, str, str]]:
    """Return the (offer_id, task, prompt_hash, model) keys that already succeeded."""
    keys: set[tuple[str, str, str, str]] = set()
    if not output.exists():
        return keys
    for rec in read_jsonl([output]):
        if rec.get("error") is None:
            keys.add((str(rec["offer_id"]), rec["task"], rec["prompt_hash"], rec["model"]))
    return keys


def run(argv: list[str] | None = None) -> int:
    """Process the ads and return the exit code: 0 if every call succeeded, 1 otherwise."""
    args = parse_args(argv)
    cfg = load_config(args.config)
    done = done_keys(cfg.output)
    save_snapshots(cfg.tasks, cfg.output)

    ok = failed = skipped = 0
    cost_total = 0.0
    # claude runs in an empty folder, so it finds no project files such as CLAUDE.md
    with tempfile.TemporaryDirectory() as empty_dir, cfg.output.open("a", encoding="utf-8") as out:
        for i, offer in enumerate(read_jsonl(cfg.inputs)):
            if args.limit is not None and i >= args.limit:
                break
            offer_id = str(offer.get(cfg.id_field))
            text = offer.get(cfg.text_field)
            for task in cfg.tasks:
                if (offer_id, task.name, task.prompt_hash, cfg.model) in done:
                    skipped += 1
                    continue
                created_at = datetime.now().isoformat(timespec="seconds")
                started = time.monotonic()
                call = CallResult(error=f"ad has no {cfg.text_field!r} text")
                if isinstance(text, str) and text.strip():
                    for _ in range(ATTEMPTS):
                        call = call_claude(
                            task.prompt, task.schema, text, cfg.model, empty_dir, TIMEOUT_S
                        )
                        cost_total += call.cost_usd or 0.0
                        if call.error is None:
                            break
                record = {
                    "offer_id": offer_id,
                    "task": task.name,
                    "prompt": task.prompt_path,
                    "schema": task.schema_path,
                    "prompt_hash": task.prompt_hash,
                    "model": cfg.model,
                    "model_used": call.model_used,
                    "output": call.output,
                    "error": call.error,
                    "cost_usd": call.cost_usd,
                    "duration_s": round(time.monotonic() - started, 2),
                    "created_at": created_at,
                }
                out.write(json.dumps(record, ensure_ascii=False) + "\n")
                out.flush()
                if call.error is None:
                    ok += 1
                    print(f"ok      {offer_id} {task.name}")
                else:
                    failed += 1
                    print(f"failed  {offer_id} {task.name}: {call.error}", file=sys.stderr)

    print(
        f"Done: {ok} ok, {failed} failed, {skipped} skipped, "
        f"${cost_total:.4f} spent; results in {rel(cfg.output)}"
    )
    return 1 if failed else 0


def main() -> None:
    """Entry point for `uv run runner [--config data/config.json]`."""
    try:
        sys.exit(run())
    except ConfigError as e:
        print(f"error: {e}", file=sys.stderr)
        sys.exit(2)
