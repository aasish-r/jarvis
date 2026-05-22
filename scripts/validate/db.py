#!/usr/bin/env python3
"""Query the Jarvis SQLite database with user-scoping. Outputs JSON."""

import argparse
import json
import sqlite3
import sys
from pathlib import Path

DEFAULT_DB = Path(__file__).resolve().parents[2] / "data" / "jarvis.db"

TABLES = {
    "tasks": "tasks",
    "meals": "nutrition_logs",
    "nutrition": "nutrition_logs",
    "fitness": "fitness_logs",
    "sleep": "sleep_logs",
    "mental": "mental_logs",
    "goals": "goals",
    "events": "events",
    "suggestions": "suggestions",
    "audit": "ai_audit_logs",
    "users": "users",
    "foods": "food_items",
    "input_sources": "input_sources",
}


def query_table(
    db_path: str, table: str, user_email: str | None, limit: int, where: str | None
):
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row

    actual_table = TABLES.get(table, table)

    parts = [f"SELECT * FROM {actual_table}"]
    params = []

    conditions = []
    if user_email and actual_table != "users":
        # Get user_id from email first
        cur = conn.execute("SELECT id FROM users WHERE email = ?", (user_email,))
        row = cur.fetchone()
        if not row:
            print(json.dumps({"error": f"User {user_email} not found"}))
            sys.exit(1)
        user_id = row[0]
        conditions.append("user_id = ?")
        params.append(user_id)
    elif user_email and actual_table == "users":
        conditions.append("email = ?")
        params.append(user_email)

    if where:
        conditions.append(where)

    if conditions:
        parts.append("WHERE " + " AND ".join(conditions))

    parts.append("ORDER BY rowid DESC")
    parts.append(f"LIMIT {limit}")

    query = " ".join(parts)
    try:
        cur = conn.execute(query, params)
        rows = [dict(row) for row in cur.fetchall()]
        print(json.dumps(rows, indent=2, default=str))
    except sqlite3.OperationalError as e:
        print(json.dumps({"error": str(e)}))
        sys.exit(1)
    finally:
        conn.close()


def list_tables(db_path: str):
    conn = sqlite3.connect(db_path)
    cur = conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"
    )
    tables = [row[0] for row in cur.fetchall()]
    conn.close()
    print(json.dumps({"available_tables": tables, "aliases": TABLES}))


def main():
    parser = argparse.ArgumentParser(description="Query Jarvis DB (JSON output)")
    parser.add_argument("table", nargs="?", help="Table name or alias (see --list)")
    parser.add_argument("--db", default=str(DEFAULT_DB), help="Path to SQLite DB")
    parser.add_argument("--user-email", default=None, help="Filter by user email")
    parser.add_argument("--limit", type=int, default=10, help="Max rows (default: 10)")
    parser.add_argument("--where", default=None, help="Additional WHERE clause")
    parser.add_argument("--list", action="store_true", help="List available tables")
    parser.add_argument(
        "--count", action="store_true", help="Return count instead of rows"
    )
    args = parser.parse_args()

    if args.list or not args.table:
        list_tables(args.db)
        return

    if args.count:
        conn = sqlite3.connect(args.db)
        actual_table = TABLES.get(args.table, args.table)
        cur = conn.execute(f"SELECT COUNT(*) FROM {actual_table}")
        print(json.dumps({"table": actual_table, "count": cur.fetchone()[0]}))
        conn.close()
        return

    query_table(args.db, args.table, args.user_email, args.limit, args.where)


if __name__ == "__main__":
    main()
