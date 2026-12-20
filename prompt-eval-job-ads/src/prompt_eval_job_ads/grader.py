"""Grade the runner's answers with a stronger model and report the mean score per model."""

import argparse
import json
import statistics
import sys
import tempfile
import time
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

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

GRADER_DIR = PROJECT_DIR / "data" / "grader"
TIMEOUT_S = 300
ATTEMPTS = 2  # the first call plus one retry

# What identifies one extraction answer: (offer_id, task, prompt_hash, model)
ResultKey = tuple[str, str, str, str]


@dataclass(frozen=True)
class GraderConfig:
    """The parts of the config the grader needs, with paths resolved."""

    inputs: list[Path]
    results: Path
    grades: Path
    id_field: str
    text_field: str
    model: str
    prompt: str
    schema: str  # compact JSON, as passed to --json-schema
    grader_hash: str


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Parse the command line."""
    parser = argparse.ArgumentParser(
        prog="grade",
        description="Grade the runner's answers with a stronger model, then print a report.",
    )
    parser.add_argument(
        "--config",
        type=Path,
        default=DEFAULT_CONFIG,
        help="path to the config JSON (default: data/config.json)",
    )
    parser.add_argument("--limit", type=int, help="grade at most N answers in this run")
    parser.add_argument(
        "--report", action="store_true", help="only print the report; grade nothing"
    )
    args = parser.parse_args(argv)
    if args.limit is not None and args.limit < 1:
        parser.error("--limit must be at least 1")
    return args


def load_config(path: Path) -> GraderConfig:
    """Read the config and the grader prompt and schema."""
    raw = read_config(path)
    try:
        grader = raw["grader"]
        prompt, schema = read_prompt_and_schema(
            GRADER_DIR / "prompt.md", GRADER_DIR / "schema.json", "grader"
        )
        return GraderConfig(
            inputs=input_files(raw["input"]),
            results=PROJECT_DIR / raw["output"],
            grades=PROJECT_DIR / grader["output"],
            id_field=raw["id_field"],
            text_field=raw["text_field"],
            model=grader["model"],
            prompt=prompt,
            schema=schema,
            grader_hash=prompt_hash(prompt, schema),
        )
    except (KeyError, TypeError) as e:
        raise ConfigError(f"config is missing the key {e}") from e


def result_key(rec: dict[str, Any]) -> ResultKey:
    """Return the key of an extraction answer or of a grade of one."""
    return (str(rec["offer_id"]), rec["task"], rec["prompt_hash"], rec["model"])


def load_results(path: Path) -> tuple[dict[ResultKey, dict[str, Any]], set[ResultKey]]:
    """Return the successful answers (first one per key) and the keys that only failed."""
    ok: dict[ResultKey, dict[str, Any]] = {}
    failed: set[ResultKey] = set()
    if not path.exists():
        return ok, failed
    for rec in read_jsonl([path]):
        key = result_key(rec)
        if rec.get("error") is None:
            ok.setdefault(key, rec)
        else:
            failed.add(key)
    return ok, failed - ok.keys()


def load_grades(cfg: GraderConfig) -> dict[ResultKey, dict[str, Any]]:
    """Return the successful grades made by the current grader prompt and model."""
    grades: dict[ResultKey, dict[str, Any]] = {}
    if not cfg.grades.exists():
        return grades
    for rec in read_jsonl([cfg.grades]):
        same_grader = rec.get("grader_hash") == cfg.grader_hash and (
            rec.get("grader_model") == cfg.model
        )
        if same_grader and rec.get("error") is None:
            grades.setdefault(result_key(rec), rec)
    return grades


def load_ads(cfg: GraderConfig) -> dict[str, str]:
    """Map each ad ID to the text the extraction model saw."""
    ads = {}
    for ad in read_jsonl(cfg.inputs):
        text = ad.get(cfg.text_field)
        if isinstance(text, str):
            ads[str(ad.get(cfg.id_field))] = text
    return ads


def load_snapshot(results: Path, hash_: str) -> dict[str, Any] | None:
    """Return the prompt and schema an answer was made with, saved by the runner."""
    path = results.parent / "prompts" / f"{hash_}.json"
    try:
        snapshot = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError, json.JSONDecodeError:
        return None
    return snapshot if isinstance(snapshot, dict) else None


def grader_input(snapshot: dict[str, Any], ad_text: str, answer: object) -> str:
    """Build the grader's stdin: task prompt, schema, ad and answer, each in its own tag."""
    schema = json.dumps(snapshot["schema"], ensure_ascii=False, indent=2)
    answer_json = json.dumps(answer, ensure_ascii=False, indent=2)
    return (
        f"<task_prompt>\n{snapshot['prompt'].strip()}\n</task_prompt>\n"
        f"<schema>\n{schema}\n</schema>\n"
        f"<job_ad>\n{ad_text.strip()}\n</job_ad>\n"
        f"<answer>\n{answer_json}\n</answer>\n"
    )


def check_grade(call: CallResult) -> CallResult:
    """Turn a grade without a 1–10 integer score into an error."""
    score = call.output.get("score") if isinstance(call.output, dict) else None
    if call.error is None and not (isinstance(score, int) and 1 <= score <= 10):
        call.error = f"grade has no score from 1 to 10: {score!r}"
    return call


def grade(cfg: GraderConfig, limit: int | None) -> int:
    """Grade every answer that has no grade from the current grader; return the failures."""
    answers, _ = load_results(cfg.results)
    graded = load_grades(cfg)
    todo = [rec for key, rec in answers.items() if key not in graded]
    if limit is not None:
        todo = todo[:limit]
    ads = load_ads(cfg) if todo else {}

    ok = failed = 0
    cost_total = 0.0
    cfg.grades.parent.mkdir(parents=True, exist_ok=True)
    # claude runs in an empty folder, so it finds no project files such as CLAUDE.md
    with tempfile.TemporaryDirectory() as empty_dir, cfg.grades.open("a", encoding="utf-8") as out:
        for rec in todo:
            offer_id, task, hash_, model = result_key(rec)
            created_at = datetime.now().isoformat(timespec="seconds")
            started = time.monotonic()
            snapshot = load_snapshot(cfg.results, hash_)
            ad_text = ads.get(offer_id)
            if snapshot is None:
                call = CallResult(error=f"no prompt snapshot for {hash_}")
            elif ad_text is None:
                call = CallResult(error=f"ad {offer_id} not found in the input files")
            else:
                stdin_text = grader_input(snapshot, ad_text, rec["output"])
                for _ in range(ATTEMPTS):
                    call = check_grade(
                        call_claude(
                            cfg.prompt, cfg.schema, stdin_text, cfg.model, empty_dir, TIMEOUT_S
                        )
                    )
                    cost_total += call.cost_usd or 0.0
                    if call.error is None:
                        break
            g = call.output if call.error is None else {}
            record = {
                "offer_id": offer_id,
                "task": task,
                "prompt_hash": hash_,
                "model": model,
                "model_used": rec.get("model_used"),
                "grader_model": cfg.model,
                "grader_model_used": call.model_used,
                "grader_hash": cfg.grader_hash,
                "strengths": g.get("strengths"),
                "weaknesses": g.get("weaknesses"),
                "reasoning": g.get("reasoning"),
                "score": g.get("score"),
                "error": call.error,
                "cost_usd": call.cost_usd,
                "duration_s": round(time.monotonic() - started, 2),
                "created_at": created_at,
            }
            out.write(json.dumps(record, ensure_ascii=False) + "\n")
            out.flush()
            if call.error is None:
                ok += 1
                print(f"{g['score']:>2}/10  {model} {offer_id} {task}")
            else:
                failed += 1
                print(f"failed  {model} {offer_id} {task}: {call.error}", file=sys.stderr)

    print(
        f"Graded: {ok} ok, {failed} failed, {len(graded)} already graded, "
        f"${cost_total:.4f} spent; grades in {rel(cfg.grades)}\n"
    )
    return failed


def report(cfg: GraderConfig) -> None:
    """Print the mean score per model, task and prompt version for the current grader."""
    answers, failed_keys = load_results(cfg.results)
    graded = load_grades(cfg)

    scores: dict[tuple[str, str, str], list[int]] = defaultdict(list)
    pending: dict[tuple[str, str, str], int] = defaultdict(int)
    failed: dict[tuple[str, str, str], int] = defaultdict(int)
    for key in answers:
        offer_id, task, hash_, model = key
        group = (model, task, hash_)
        if key in graded:
            scores[group].append(graded[key]["score"])
        else:
            pending[group] += 1
    for _, task, hash_, model in failed_keys:
        failed[(model, task, hash_)] += 1

    print(f"Grader: {cfg.model}, prompt {cfg.grader_hash}")
    header = f"{'model':<20} {'task':<10} {'prompt':<12} {'n':>3} {'mean':>5} {'min':>4} "
    print(header + f"{'max':>4} {'pending':>8} {'failed':>7}")

    def row(model: str, task: str, hash_: str, s: list[int], pend: int, fail: int) -> None:
        mean = f"{statistics.mean(s):.1f}" if s else "-"
        lo, hi = (str(min(s)), str(max(s))) if s else ("-", "-")
        print(
            f"{model:<20} {task:<10} {hash_:<12} {len(s):>3} {mean:>5} {lo:>4} {hi:>4} "
            f"{pend:>8} {fail:>7}"
        )

    groups = sorted(set(scores) | set(pending) | set(failed))
    for model in sorted({g[0] for g in groups}):
        mine = [g for g in groups if g[0] == model]
        for g in mine:
            row(*g, scores.get(g, []), pending.get(g, 0), failed.get(g, 0))
        all_scores = [s for g in mine for s in scores.get(g, [])]
        row(
            model,
            "ALL",
            "",
            all_scores,
            sum(pending.get(g, 0) for g in mine),
            sum(failed.get(g, 0) for g in mine),
        )


def run(argv: list[str] | None = None) -> int:
    """Grade (unless --report), print the report; return 1 if any grade failed."""
    args = parse_args(argv)
    cfg = load_config(args.config)
    failed = 0 if args.report else grade(cfg, args.limit)
    report(cfg)
    return 1 if failed else 0


def main() -> None:
    """Entry point for `uv run grade [--config data/config.json] [--limit N] [--report]`."""
    try:
        sys.exit(run())
    except ConfigError as e:
        print(f"error: {e}", file=sys.stderr)
        sys.exit(2)
