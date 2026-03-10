#!/usr/bin/env python3
"""
run_standup.py — Send standup messages to all stakeholders with open tasks via Telegram.

Usage:
    python3 run_standup.py [--dry-run]

Output: JSON with send results.
"""

import sys
import json
import argparse
import subprocess as _sp
import requests

sys.path.insert(0, '/home/andrei/.openclaw/workspace/ringorag')
from config import cfg
import psycopg2
import psycopg2.extras

GATEWAY_URL = "http://127.0.0.1:18789"
GATEWAY_TOKEN = "188fbc1f92735e5baf0b2a0d9c9c3e19ae89424e96e5ba1a"


def load_stakeholders(conn) -> list:
    with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
        cur.execute("""
            SELECT s.id, s.name, si.identifier as telegram_id
            FROM ringorag.stakeholders s
            JOIN ringorag.stakeholder_identities si ON si.stakeholder_id = s.id
            WHERE si.channel = 'telegram'
        """)
        return cur.fetchall()


def load_open_tasks(conn, owner_id: int) -> list:
    with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
        cur.execute("""
            SELECT id, title, deadline, status, priority
            FROM ringorag.tasks
            WHERE owner_id = %s AND status NOT IN ('done', 'cancelled')
            ORDER BY deadline ASC NULLS LAST
            LIMIT 10
        """, (owner_id,))
        return cur.fetchall()


def format_standup_message(name: str, tasks: list) -> str:
    lines = [f"📋 Standup for {name}", "", "Open tasks:"]
    for t in tasks:
        deadline_str = str(t["deadline"]) if t["deadline"] else "no deadline"
        lines.append(f"• {t['title']} — due {deadline_str}")
    lines.append("")
    lines.append("Please reply with your update for each task (status, blockers, ETA).")
    return "\n".join(lines)


def send_message(telegram_id: str, message: str) -> dict:
    payload = {
        "channel": "telegram",
        "target": telegram_id,
        "agentId": "ringorag",
        "message": message,
    }
    resp = requests.post(
        f"{GATEWAY_URL}/api/message/send",
        headers={
            "Authorization": f"Bearer {GATEWAY_TOKEN}",
            "Content-Type": "application/json",
        },
        json=payload,
        timeout=15,
    )
    resp.raise_for_status()
    return resp.json()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true", help="Print messages without sending")
    parser.add_argument("--sender", default="unknown", help="Sender requesting standup (for permission check)")
    args = parser.parse_args()

    _perm = json.loads(_sp.run(
        [sys.executable, '/home/andrei/.openclaw/workspace/ringorag/check_permission.py',
         '--sender', args.sender, '--channel', getattr(args, 'channel', 'unknown'),
         '--operation', 'run_standup'],
        capture_output=True, text=True
    ).stdout)
    if not _perm.get('allowed'):
        print(json.dumps({"status": "error", "message": _perm.get('message', 'Permission denied')}))
        sys.exit(1)

    result = {
        "status": "ok",
        "sent_to": [],
        "errors": [],
    }

    conn = psycopg2.connect(**cfg.pg_connect)
    try:
        stakeholders = load_stakeholders(conn)

        for s in stakeholders:
            tasks = load_open_tasks(conn, s["id"])
            message = format_standup_message(s["name"], tasks)

            if args.dry_run:
                print(f"\n--- DRY RUN: {s['name']} ({s['telegram_id']}) ---")
                print(message)
                result["sent_to"].append({
                    "stakeholder": s["name"],
                    "telegram_id": s["telegram_id"],
                    "tasks_count": len(tasks),
                    "dry_run": True,
                })
            else:
                try:
                    send_message(s["telegram_id"], message)
                    result["sent_to"].append({
                        "stakeholder": s["name"],
                        "telegram_id": s["telegram_id"],
                        "tasks_count": len(tasks),
                    })
                except Exception as e:
                    result["errors"].append({
                        "stakeholder": s["name"],
                        "telegram_id": s["telegram_id"],
                        "error": str(e),
                    })

    finally:
        conn.close()

    print(json.dumps(result, indent=2, default=str))


if __name__ == "__main__":
    main()
