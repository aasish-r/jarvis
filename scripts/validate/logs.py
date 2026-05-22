#!/usr/bin/env python3
"""Search and tail Jarvis application logs. Supports filtering by time, level, and request-id."""

import argparse
import json
import re
import sys
from datetime import datetime, timedelta
from pathlib import Path

DEFAULT_LOG = Path(__file__).resolve().parents[2] / "data" / "logs" / "jarvis.log"

LOG_PATTERN = re.compile(
    r"^(\d{2}:\d{2}:\d{2})\s+(DEBUG|INFO|WARN|WARNING|ERROR|CRITICAL)\s+(\S+)\s+(\S+)\s+\|\s+(.*)$"
)


def parse_since(since_str: str) -> datetime:
    """Parse relative time like '30s', '5m', '1h' into a datetime threshold."""
    now = datetime.now()
    match = re.match(r"^(\d+)(s|m|h)$", since_str)
    if not match:
        print(
            f"ERROR: Invalid --since format: {since_str}. Use 30s, 5m, 1h",
            file=sys.stderr,
        )
        sys.exit(1)
    value, unit = int(match.group(1)), match.group(2)
    delta = {
        "s": timedelta(seconds=value),
        "m": timedelta(minutes=value),
        "h": timedelta(hours=value),
    }
    return now - delta[unit]


def parse_log_line(line: str) -> dict | None:
    m = LOG_PATTERN.match(line.strip())
    if not m:
        return None
    return {
        "time": m.group(1),
        "level": m.group(2),
        "request_id": m.group(3),
        "logger": m.group(4),
        "message": m.group(5),
    }


def main():
    parser = argparse.ArgumentParser(description="Search Jarvis logs")
    parser.add_argument("--log-file", default=str(DEFAULT_LOG), help="Log file path")
    parser.add_argument(
        "--since", default=None, help="Show logs since (e.g., 30s, 5m, 1h)"
    )
    parser.add_argument(
        "--level", default=None, help="Minimum level (DEBUG/INFO/WARNING/ERROR)"
    )
    parser.add_argument("--request-id", default=None, help="Filter by request ID")
    parser.add_argument("--grep", default=None, help="Filter by message substring")
    parser.add_argument("--tail", type=int, default=None, help="Show last N lines")
    parser.add_argument("--json", action="store_true", help="Output as JSON array")
    parser.add_argument(
        "--errors-only", action="store_true", help="Shortcut for --level ERROR"
    )
    args = parser.parse_args()

    log_path = Path(args.log_file)
    if not log_path.exists():
        print(json.dumps({"error": f"Log file not found: {log_path}"}))
        sys.exit(1)

    level_order = {
        "DEBUG": 0,
        "INFO": 1,
        "WARN": 2,
        "WARNING": 2,
        "ERROR": 3,
        "CRITICAL": 4,
    }
    min_level = level_order.get((args.level or "DEBUG").upper(), 0)
    if args.errors_only:
        min_level = level_order["ERROR"]

    since_threshold = parse_since(args.since) if args.since else None

    lines = log_path.read_text().splitlines()
    if args.tail:
        lines = lines[-args.tail :]

    results = []
    for line in lines:
        parsed = parse_log_line(line)
        if not parsed:
            continue

        # Level filter
        if level_order.get(parsed["level"], 0) < min_level:
            continue

        # Time filter
        if since_threshold:
            try:
                log_time = datetime.strptime(parsed["time"], "%H:%M:%S").replace(
                    year=datetime.now().year,
                    month=datetime.now().month,
                    day=datetime.now().day,
                )
                if log_time < since_threshold:
                    continue
            except ValueError:
                pass

        # Request ID filter
        if args.request_id and parsed["request_id"] != args.request_id:
            continue

        # Grep filter
        if args.grep and args.grep.lower() not in parsed["message"].lower():
            continue

        results.append(parsed)

    if args.json:
        print(json.dumps(results, indent=2))
    else:
        for r in results:
            print(
                f"{r['time']} {r['level']:<7} {r['request_id']} {r['logger']:<30} | {r['message']}"
            )

    # Print summary to stderr
    error_count = sum(1 for r in results if r["level"] in ("ERROR", "CRITICAL"))
    if error_count > 0:
        print(f"\n{error_count} error(s) found", file=sys.stderr)


if __name__ == "__main__":
    main()
