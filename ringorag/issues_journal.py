"""
issues_journal.py — Append-only issues logger for RingoRAG.

Usage:
    python3 issues_journal.py --log "message" --script "script.py" --severity "error"
    python3 issues_journal.py --list [--unresolved-only] [--limit 20]
    python3 issues_journal.py --resolve <id>
"""

import argparse
import sqlite3
from pathlib import Path

DB_PATH = Path(__file__).parent / "issues.db"


def get_conn():
    conn = sqlite3.connect(DB_PATH)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS issues (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            logged_at TEXT DEFAULT (datetime('now')),
            script TEXT,
            severity TEXT,
            message TEXT,
            resolved INTEGER DEFAULT 0,
            resolved_at TEXT
        )
    """)
    conn.commit()
    return conn


def cmd_log(message, script, severity):
    conn = get_conn()
    conn.execute(
        "INSERT INTO issues (script, severity, message) VALUES (?, ?, ?)",
        (script, severity, message)
    )
    conn.commit()
    conn.close()
    print(f"Logged [{severity}]: {message}")


def cmd_list(unresolved_only=False, limit=50):
    conn = get_conn()
    sql = "SELECT id, logged_at, script, severity, message, resolved FROM issues"
    if unresolved_only:
        sql += " WHERE resolved = 0"
    sql += " ORDER BY id DESC"
    if limit:
        sql += f" LIMIT {limit}"
    rows = conn.execute(sql).fetchall()
    conn.close()

    if not rows:
        print("No issues found.")
        return

    # Header
    print(f"{'ID':<5} | {'Logged':<19} | {'Script':<22} | {'Severity':<8} | {'R':<1} | Message")
    print("-" * 5 + "-+-" + "-" * 19 + "-+-" + "-" * 22 + "-+-" + "-" * 8 + "-+-" + "-" + "-+-" + "-" * 40)
    for (iid, logged_at, script, severity, message, resolved) in rows:
        ts = (logged_at or "")[:16]
        sc = (script or "")[:22]
        sv = (severity or "")[:8]
        msg = (message or "")[:60]
        r = "✓" if resolved else " "
        print(f"{iid:<5} | {ts:<19} | {sc:<22} | {sv:<8} | {r:<1} | {msg}")


def cmd_resolve(issue_id):
    conn = get_conn()
    cur = conn.execute(
        "UPDATE issues SET resolved = 1, resolved_at = datetime('now') WHERE id = ?",
        (issue_id,)
    )
    conn.commit()
    conn.close()
    if cur.rowcount:
        print(f"Issue #{issue_id} marked as resolved.")
    else:
        print(f"No issue found with id {issue_id}.")


def main():
    parser = argparse.ArgumentParser(description="RingoRAG Issues Journal")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--log", metavar="MESSAGE", help="Log a new issue")
    group.add_argument("--list", action="store_true", help="List issues")
    group.add_argument("--resolve", metavar="ID", type=int, help="Mark issue as resolved")

    parser.add_argument("--script", default=None, help="Script name (with --log)")
    parser.add_argument("--severity", default="error", choices=["error", "warning", "info"],
                        help="Severity (with --log)")
    parser.add_argument("--unresolved-only", action="store_true", help="Show only unresolved (with --list)")
    parser.add_argument("--limit", type=int, default=50, help="Max rows to show (with --list)")

    args = parser.parse_args()

    if args.log:
        cmd_log(args.log, args.script, args.severity)
    elif args.list:
        cmd_list(unresolved_only=args.unresolved_only, limit=args.limit)
    elif args.resolve is not None:
        cmd_resolve(args.resolve)


if __name__ == "__main__":
    main()
