#!/usr/bin/env python3
"""
standup_broadcast.py — Phase 4: Broadcast standup report to all AiPilots stakeholders.

Usage:
    python3 standup_broadcast.py --session-id <id> [--dry-run]

Output JSON: {session_id, sent_to[], errors[]}
"""

import sys
import json
import argparse
import requests

sys.path.insert(0, '/home/andrei/.openclaw/workspace/ringorag')
from config import cfg
import psycopg2
import psycopg2.extras

AGENTMAIL_BASE = "https://api.agentmail.to/v0"
TELEGRAM_BOT_TOKEN = "8156733398:AAFe9biccx6Ye_ZskwC4q3RZ4tVokJVINIU"


def load_session(conn, session_id: int) -> dict:
    with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
        cur.execute("SELECT * FROM ringorag.standup_sessions WHERE id = %s", (session_id,))
        return cur.fetchone()


def load_aipilots_stakeholders(conn) -> list:
    with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
        cur.execute("""
            SELECT id, name, email, telegram
            FROM ringorag.stakeholders
            WHERE LOWER(organization) = 'aipilots'
              AND (telegram IS NOT NULL OR email IS NOT NULL)
            ORDER BY name
        """)
        return cur.fetchall()


def send_telegram(telegram_id: str, message: str) -> dict:
    resp = requests.post(
        f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage",
        json={"chat_id": telegram_id, "text": message},
        timeout=15,
    )
    resp.raise_for_status()
    return resp.json()


def send_email(to_email: str, subject: str, body: str) -> dict:
    import os
    from dotenv import load_dotenv
    load_dotenv('/home/andrei/.openclaw/workspace/.env')
    api_key = os.environ.get('AGENTMAIL_API_KEY', 'am_us_46c9b5efcc808bf11e1b606182419561ca71bb68ee9458bea3c702d4847d8da4')
    resp = requests.post(
        f"{AGENTMAIL_BASE}/inboxes/ringo@agentmail.to/messages/send",
        headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
        json={"to": to_email, "subject": subject, "text": body},
        timeout=30,
    )
    resp.raise_for_status()
    return resp.json()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--session-id", required=True, type=int)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--force-email", action="store_true",
                        help="Force email channel for all stakeholders (overrides Telegram)")
    args = parser.parse_args()

    conn = psycopg2.connect(**cfg.pg_connect)
    result = {"session_id": args.session_id, "sent_to": [], "errors": []}

    try:
        session = load_session(conn, args.session_id)
        if not session:
            print(json.dumps({"status": "error", "message": f"Session {args.session_id} not found"}))
            sys.exit(1)

        if not session["report_draft"]:
            print(json.dumps({"status": "error", "message": "No report_draft in session — run standup_generate_report first"}))
            sys.exit(1)

        report = session["report_draft"]
        subject = f"Standup Report — {session['date']}"

        stakeholders = load_aipilots_stakeholders(conn)

        for s in stakeholders:
            if args.force_email:
                channel = "email" if s["email"] else None
            else:
                channel = "telegram" if s["telegram"] else ("email" if s["email"] else None)
            if not channel:
                result["errors"].append({"name": s["name"], "reason": "no contact info"})
                continue

            contact = s["email"] if channel == "email" else s["telegram"]
            if args.dry_run:
                result["sent_to"].append({
                    "name": s["name"], "channel": channel,
                    "contact": contact, "dry_run": True,
                })
                continue

            try:
                if channel == "telegram":
                    send_telegram(s["telegram"], f"📊 {subject}\n\n{report}")
                else:
                    send_email(s["email"], subject, report)

                result["sent_to"].append({
                    "name": s["name"], "channel": channel,
                    "contact": contact,
                })
            except Exception as e:
                result["errors"].append({"name": s["name"], "channel": channel, "error": str(e)})

        if not args.dry_run and result["sent_to"]:
            with conn.cursor() as cur:
                cur.execute(
                    "UPDATE ringorag.standup_sessions SET status = 'broadcast', updated_at = NOW() WHERE id = %s",
                    (args.session_id,)
                )
                conn.commit()
            result["status"] = "broadcast"
        else:
            result["status"] = "dry_run" if args.dry_run else "no_recipients"

    finally:
        conn.close()

    print(json.dumps(result, indent=2, default=str))


if __name__ == "__main__":
    main()
