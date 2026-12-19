"""Download LinkedIn job ads through Apify and save them as JSONL in data/raw/."""

import argparse
import json
import os
import re
import sys
from datetime import datetime
from pathlib import Path

from apify_client import ApifyClient
from apify_client.errors import ApifyClientError
from dotenv import load_dotenv

ACTOR_ID = "hydedata/linkedin-jobs-scraper"
PROJECT_DIR = Path(__file__).resolve().parents[2]
RAW_DIR = PROJECT_DIR / "data" / "raw"

POSTED_WITHIN = ["any", "hour", "day", "week", "month"]
WORKPLACE_TYPES = ["remote", "hybrid", "on-site"]


class DownloadError(Exception):
    """An expected failure, with a message for the user and an exit code."""

    def __init__(self, message: str, exit_code: int = 1) -> None:
        super().__init__(message)
        self.exit_code = exit_code


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Parse the command line."""
    parser = argparse.ArgumentParser(
        prog="download",
        description="Download LinkedIn job ads through Apify into data/raw/ as JSONL.",
    )
    parser.add_argument("--keywords", help='what to search for, e.g. "python developer"')
    parser.add_argument("--location", help='where to search, e.g. "Poland"')
    parser.add_argument(
        "--limit", type=int, default=25, help="maximum number of ads per search (default: 25)"
    )
    parser.add_argument(
        "--posted-within",
        choices=POSTED_WITHIN,
        default="any",
        help="only ads posted within this time (default: any)",
    )
    parser.add_argument(
        "--workplace",
        choices=WORKPLACE_TYPES,
        action="append",
        help="workplace type; repeat for more than one",
    )
    parser.add_argument(
        "--search-url",
        action="append",
        help="a LinkedIn job search URL to use instead of keywords; repeat for more than one",
    )
    parser.add_argument(
        "--under-10-applicants",
        action="store_true",
        help="only ads with fewer than 10 applicants so far",
    )
    parser.add_argument(
        "--no-skip",
        action="store_true",
        help="also return ads that are already in data/raw/ (by default they're skipped)",
    )
    parser.add_argument(
        "--verbose", action="store_true", help="show the actor's full log from Apify"
    )
    args = parser.parse_args(argv)
    if not args.keywords and not args.search_url:
        parser.error("give --keywords or --search-url")
    if not 1 <= args.limit <= 1000:
        parser.error("--limit must be between 1 and 1000")
    return args


def build_run_input(args: argparse.Namespace, skip_ids: list[str]) -> dict:
    """Turn the command line arguments into the actor's run input.

    The ads in skip_ids are neither returned nor charged by the actor.
    """
    run_input: dict = {
        "maxJobsPerSearch": args.limit,
        "postedWithin": args.posted_within,
        "includeDetails": True,
    }
    if args.keywords:
        run_input["searchQueries"] = [args.keywords]
    if args.location:
        run_input["locations"] = [args.location]
    if args.workplace:
        run_input["workplaceTypes"] = args.workplace
    if args.search_url:
        run_input["searchUrls"] = args.search_url
    if args.under_10_applicants:
        run_input["under10Applicants"] = True
    if skip_ids:
        run_input["skipJobIds"] = skip_ids
    return run_input


def known_job_ids(raw_dir: Path) -> list[str]:
    """Return the sorted IDs of all ads saved in raw_dir's JSONL files.

    Lines that aren't valid JSON or have no "id" are ignored, with a warning on stderr.
    """
    ids: set[str] = set()
    bad_lines = 0
    for path in sorted(raw_dir.glob("*.jsonl")):
        for line in path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            try:
                job_id = json.loads(line).get("id")
            except json.JSONDecodeError, AttributeError:
                job_id = None
            if job_id:
                ids.add(str(job_id))
            else:
                bad_lines += 1
    if bad_lines:
        print(f"warning: ignored {bad_lines} lines without an ad ID in {raw_dir}", file=sys.stderr)
    return sorted(ids)


def output_path(keywords: str | None, now: datetime) -> Path:
    """Return a new file path in data/raw/, named after the time and the keywords."""
    slug = re.sub(r"[^a-z0-9]+", "-", (keywords or "search-url").lower()).strip("-")
    return RAW_DIR / f"{now:%Y-%m-%d_%H%M%S}_{slug or 'search'}.jsonl"


def download(token: str, run_input: dict, *, verbose: bool = False) -> list[dict]:
    """Run the actor, print its final status message and return its dataset items.

    The actor's full log is shown only when verbose is true.
    """
    client = ApifyClient(token)
    try:
        run = client.actor(ACTOR_ID).call(
            run_input=run_input, logger="default" if verbose else None
        )
        if run is None:
            raise DownloadError("the Apify run did not start")
        if run.status != "SUCCEEDED":
            raise DownloadError(f"the Apify run ended with status {run.status}")
        if run.status_message:
            print(run.status_message)
        return list(client.dataset(run.default_dataset_id).iterate_items())
    except ApifyClientError as error:
        raise DownloadError(f"Apify error: {error}") from error


def write_jsonl(items: list[dict], path: Path) -> None:
    """Write the items to path, one JSON object per line."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as file:
        for item in items:
            file.write(json.dumps(item, ensure_ascii=False) + "\n")


def run(argv: list[str] | None = None) -> None:
    """Download the ads described by argv and save them."""
    args = parse_args(argv)
    load_dotenv(PROJECT_DIR / ".env")
    token = os.environ.get("APIFY_TOKEN")
    if not token:
        raise DownloadError(
            f"APIFY_TOKEN is missing: copy .env.example to .env in {PROJECT_DIR} and fill it in",
            exit_code=2,
        )
    skip_ids = [] if args.no_skip else known_job_ids(RAW_DIR)
    if skip_ids:
        print(f"Skipping {len(skip_ids)} ads already in data/raw/")
    items = download(token, build_run_input(args, skip_ids), verbose=args.verbose)
    if not items:
        print("No new ads found; nothing saved")
        return
    path = output_path(args.keywords, datetime.now())
    write_jsonl(items, path)
    noun = "ad" if len(items) == 1 else "ads"
    print(f"Saved {len(items)} {noun} to {path.relative_to(PROJECT_DIR)}")


def main() -> None:
    """Entry point for `uv run download`."""
    try:
        run()
    except DownloadError as error:
        print(f"error: {error}", file=sys.stderr)
        sys.exit(error.exit_code)
