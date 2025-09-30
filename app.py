#!/usr/bin/env python3
"""
GitHub User Activity Fetcher CLI

Usage:
  python app.py <username> [--limit N] [--json] [--token TOKEN]

This script fetches recent public events for a GitHub user and prints a concise
summary to the terminal. It uses only the Python standard library so no extra
dependencies are required.

Contract:
- Inputs: GitHub username (positional). Optional --limit (int), --json (bool),
  --token (string or from GITHUB_TOKEN env).
- Output: human-readable event summaries printed to stdout or raw JSON when
  --json is used.
- Errors: prints a human-friendly message and exits with non-zero on failure.

"""
from __future__ import annotations

import argparse
import json
import os
import sys
from typing import Any, Dict, List, Optional

import requests
from datetime import datetime, timezone

try:
    from rich.console import Console
    from rich.table import Table
except Exception:
    Console = None
    Table = None


# API base URL - change this if you need to point to a different GitHub-compatible API
# For GitHub.com use: https://api.github.com
# For an enterprise install, set this to your enterprise API base (for example
# https://github.mycompany.com/api/v3)
GITHUB_API_BASE = "https://api.github.com"


def build_headers(token: Optional[str] = None) -> Dict[str, str]:
    headers: Dict[str, str] = {"User-Agent": "github-activity-fetcher/1.0"}
    if token:
        headers["Authorization"] = f"token {token}"
    return headers


def fetch_user_events(username: str, limit: int = 30, token: Optional[str] = None, show_progress: bool = False) -> List[Dict[str, Any]]:
    """Fetch recent public events for a GitHub user using requests with pagination.

    This implementation fetches as few pages as necessary by requesting up to
    100 events per page (GitHub's max). It uses a single requests.Session for
    connection reuse (better performance) and returns up to `limit` events.
    """
    session = requests.Session()
    session.headers.update(build_headers(token))

    per_page = min(100, max(1, limit))
    events: List[Dict[str, Any]] = []
    page = 1

    # Optionally create a Rich progress spinner to show page fetch progress.
    progress = None
    task_id = None
    if show_progress and 'rich' in sys.modules and Console is not None:
        try:
            from rich.progress import Progress, SpinnerColumn, TextColumn

            progress = Progress(SpinnerColumn(), TextColumn("{task.description}"))
            progress.start()
            task_id = progress.add_task("fetch", total=None, start=False)
        except Exception:
            progress = None

    try:
        while True:
            url = f"{GITHUB_API_BASE}/users/{username}/events/public"
            params = {"per_page": per_page, "page": page}
            if progress and task_id is not None:
                progress.start_task(task_id)
                progress.update(task_id, description=f"Fetching page {page}...")

            resp = session.get(url, params=params, timeout=10)

            if resp.status_code == 404:
                resp.raise_for_status()

            resp.raise_for_status()

            page_events = resp.json()
            if not isinstance(page_events, list) or len(page_events) == 0:
                break

            events.extend(page_events)
            if len(events) >= limit:
                break

            # If fewer items returned than requested per_page, no more pages
            if len(page_events) < per_page:
                break

            page += 1

    finally:
        if progress:
            try:
                progress.stop()
            except Exception:
                pass

    return events[:limit]


def parse_iso8601(s: str) -> Optional[datetime]:
    if not s:
        return None
    try:
        # GitHub timestamps are like '2020-01-01T00:00:00Z'
        if s.endswith("Z"):
            return datetime.strptime(s, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
        return datetime.fromisoformat(s)
    except Exception:
        return None


def humanize_timesince(dt: Optional[datetime]) -> str:
    if dt is None:
        return "-"
    now = datetime.now(timezone.utc)
    delta = now - dt
    seconds = int(delta.total_seconds())
    if seconds < 60:
        return f"{seconds}s ago"
    minutes = seconds // 60
    if minutes < 60:
        return f"{minutes}m ago"
    hours = minutes // 60
    if hours < 24:
        return f"{hours}h ago"
    days = hours // 24
    if days < 30:
        return f"{days}d ago"
    months = days // 30
    if months < 12:
        return f"{months}mo ago"
    years = months // 12
    return f"{years}y ago"


def print_rich_table(events: List[Dict[str, Any]]) -> None:
    if Console is None or Table is None:
        # Fallback to plain printing
        for ev in events:
            print(format_event(ev))
        return

    console = Console()
    table = Table(show_header=True, header_style="bold magenta")
    table.add_column("When", style="dim", width=12)
    table.add_column("Type", style="cyan", width=20)
    table.add_column("Repo", style="green")
    table.add_column("Details", overflow="fold")

    for ev in events:
        created = parse_iso8601(ev.get("created_at", ""))
        when = humanize_timesince(created)
        t = ev.get("type", "-")
        repo = ev.get("repo", {}).get("name", "-")
        # Reuse format_event for detail text
        detail = format_event(ev)
        # The format_event includes date at start; remove it
        if " - " in detail:
            parts = detail.split(" - ")
            if len(parts) >= 4:
                detail_text = " - ".join(parts[3:])
            else:
                detail_text = " - ".join(parts[3:]) if len(parts) > 3 else parts[-1]
        else:
            detail_text = detail

        table.add_row(when, t, repo, detail_text)

    console.print(table)


def format_event(ev: Dict[str, Any]) -> str:
    """Return a compact, human-readable single-line summary for an event."""
    t = ev.get("type", "UnknownEvent")
    repo = ev.get("repo", {}).get("name", "<unknown>")
    created = ev.get("created_at", "")
    # Build a short detail depending on event type
    detail = ""
    payload = ev.get("payload", {})

    if t == "PushEvent":
        commits = payload.get("commits", [])
        commit_count = len(commits)
        detail = f"pushed {commit_count} commit(s)"
    elif t in ("PullRequestEvent",):
        action = payload.get("action", "")
        pr = payload.get("pull_request", {})
        number = pr.get("number")
        detail = f"pull request {action} #{number if number is not None else '?'}"
    elif t in ("IssuesEvent",):
        action = payload.get("action", "")
        issue = payload.get("issue", {})
        number = issue.get("number")
        detail = f"issue {action} #{number if number is not None else '?'}"
    elif t == "CreateEvent":
        ref_type = payload.get("ref_type", "?")
        ref = payload.get("ref")
        detail = f"created {ref_type} {ref or ''}".strip()
    elif t == "ForkEvent":
        forkee = payload.get("forkee", {}).get("full_name")
        detail = f"forked -> {forkee or '<unknown>'}"
    else:
        # Generic fallback: include action if present
        action = payload.get("action")
        detail = action if action else ""

    # Trim whitespace and build final string
    parts = [created, t, repo, detail]
    return " - ".join([p for p in parts if p])


def main(argv: List[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Fetch recent GitHub user activity")
    parser.add_argument("username", help="GitHub username to fetch events for")
    parser.add_argument("--limit", "-n", type=int, default=30, help="Maximum number of events to show (default 30)")
    parser.add_argument("--json", action="store_true", help="Print raw JSON instead of formatted output")
    parser.add_argument("--rich", action="store_true", help="Pretty table output using rich if available")
    parser.add_argument("--progress", action="store_true", help="Show a progress spinner while fetching pages (requires rich)")
    parser.add_argument("--token", help="GitHub token (or set GITHUB_TOKEN env var) to increase rate limits")

    args = parser.parse_args(argv)

    token = args.token or os.environ.get("GITHUB_TOKEN")

    try:
        events = fetch_user_events(args.username, limit=args.limit, token=token, show_progress=args.progress)
    except requests.exceptions.HTTPError as e:
        status = e.response.status_code if getattr(e, 'response', None) is not None else None
        if status == 404:
            print(f"User '{args.username}' not found (HTTP 404).", file=sys.stderr)
            return 2
        elif status == 403:
            msg = ''
            try:
                msg = e.response.text
            except Exception:
                pass
            print(f"Access denied or rate limited (HTTP 403). {msg}", file=sys.stderr)
            return 3
        else:
            print(f"HTTP error {status}: {e}", file=sys.stderr)
            return 4
    except requests.exceptions.RequestException as e:
        print(f"Network or request error: {e}", file=sys.stderr)
        return 5
    except Exception as e:
        print(f"Unexpected error: {e}", file=sys.stderr)
        return 6

    if args.json:
        print(json.dumps(events, indent=2))
        return 0

    if not events:
        print(f"No recent public events found for user '{args.username}'.")
        return 0

    if args.rich:
        print_rich_table(events)
    else:
        for ev in events:
            print(format_event(ev))

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
