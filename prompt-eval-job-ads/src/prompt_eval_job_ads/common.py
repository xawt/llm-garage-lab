"""Code shared by the runner and the grader: paths, config, JSONL and `claude -p` calls."""

import glob
import hashlib
import json
import os
import subprocess
import sys
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

PROJECT_DIR = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG = PROJECT_DIR / "data" / "config.json"


class ConfigError(Exception):
    """The config or a file it names is missing or invalid."""


@dataclass
class CallResult:
    """What one `claude -p` call gave back."""

    output: Any = None
    cost_usd: float | None = None
    model_used: str | None = None  # the model that answered, e.g. "claude-haiku-5-5"
    error: str | None = None


def rel(path: Path) -> str:
    """Return a path relative to the experiment folder, for messages and records."""
    return str(path.relative_to(PROJECT_DIR)) if path.is_relative_to(PROJECT_DIR) else str(path)


def prompt_hash(prompt: str, schema: str) -> str:
    """Return a short hash of the prompt and schema text, so edits count as a new version."""
    return hashlib.sha256(f"{prompt}\0{schema}".encode()).hexdigest()[:12]


def read_config(path: Path) -> dict[str, Any]:
    """Read the config JSON as a dict."""
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as e:
        raise ConfigError(f"config not found: {path}") from e
    except json.JSONDecodeError as e:
        raise ConfigError(f"config is not valid JSON: {path}: {e}") from e
    if not isinstance(raw, dict):
        raise ConfigError(f"config is not a JSON object: {path}")
    return raw


def input_files(pattern: str) -> list[Path]:
    """Return the files matching a path or glob relative to the experiment folder."""
    inputs = [Path(p) for p in sorted(glob.glob(str(PROJECT_DIR / pattern)))]
    inputs = [p for p in inputs if p.is_file()]
    if not inputs:
        raise ConfigError(f"no input files match: {pattern}")
    return inputs


def read_prompt_and_schema(prompt_path: Path, schema_path: Path, what: str) -> tuple[str, str]:
    """Read a prompt and its schema; return the prompt and the schema as compact JSON."""
    for p in (prompt_path, schema_path):
        if not p.is_file():
            raise ConfigError(f"{what}: file not found: {rel(p)}")
    prompt = prompt_path.read_text(encoding="utf-8")
    try:
        schema = json.dumps(json.loads(schema_path.read_text(encoding="utf-8")))
    except json.JSONDecodeError as e:
        raise ConfigError(f"{what}: schema is not valid JSON: {e}") from e
    return prompt, schema


def read_jsonl(paths: list[Path]) -> Iterator[dict[str, Any]]:
    """Yield JSON objects from JSONL files line by line, skipping lines that aren't objects."""
    for path in paths:
        with path.open(encoding="utf-8") as f:
            for n, line in enumerate(f, 1):
                if not line.strip():
                    continue
                try:
                    obj = json.loads(line)
                except json.JSONDecodeError:
                    obj = None
                if isinstance(obj, dict):
                    yield obj
                else:
                    print(f"warning: skipping bad line {path.name}:{n}", file=sys.stderr)


def answering_model(result: dict[str, Any]) -> str | None:
    """Return the model that wrote the answer: the one in modelUsage with the most output."""
    usage = result.get("modelUsage")
    if not isinstance(usage, dict) or not usage:
        return None
    return max(usage, key=lambda m: (usage[m] or {}).get("outputTokens", 0))


def call_claude(
    prompt: str, schema: str, stdin_text: str, model: str, cwd: str, timeout_s: int
) -> CallResult:
    """Run `claude -p` with no tools, MCP servers or CLAUDE.md, in the given (empty) folder."""
    argv = [
        "claude", "-p", prompt,
        "--output-format", "json",
        "--json-schema", schema,
        "--model", model,
        "--tools", "",
        "--restricted",
        "--strict-mcp-config",
        "--no-session-persistence",
    ]  # fmt: skip
    env = {**os.environ, "CLAUDE_CODE_DISABLE_CLAUDE_MDS": "1"}
    try:
        proc = subprocess.run(
            argv,
            input=stdin_text,
            capture_output=True,
            text=True,
            timeout=timeout_s,
            env=env,
            cwd=cwd,
        )
    except subprocess.TimeoutExpired:
        return CallResult(error=f"timeout after {timeout_s} s")
    except FileNotFoundError:
        return CallResult(error="claude CLI not found on PATH")

    try:
        result = json.loads(proc.stdout)
    except json.JSONDecodeError:
        result = None
    if not isinstance(result, dict):
        detail = (proc.stderr or proc.stdout).strip()[-300:]
        return CallResult(error=f"exit {proc.returncode}, no JSON result: {detail}")

    call = CallResult(cost_usd=result.get("total_cost_usd"), model_used=answering_model(result))
    if proc.returncode != 0 or result.get("is_error"):
        detail = str(result.get("result") or result.get("subtype") or "")[:300]
        call.error = f"exit {proc.returncode}, is_error: {detail}"
    elif "structured_output" not in result:
        call.error = "no structured_output in the result"
    else:
        call.output = result["structured_output"]
    return call
