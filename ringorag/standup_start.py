#!/usr/bin/env python3
"""
standup_start.py — Phase 1: Start async standup session.

Creates or fetches today's standup_session, sends personalized briefings to
all AiPilots stakeholders via Telegram or email.

Usage:
    python3 standup_start.py [--dry-run]

Output JSON: {session_id, sent_to[], skipped[], errors[]}
"""

import sys
import json
import argparse
import requests
from datetime import datetime, timezone, timedelta

sys.path.insert(0, '/home/andrei/.openclaw/workspace/ringorag')
from config import cfg
from standup_journal import journal
import psycopg2
import psycopg2.extras

AGENTMAIL_BASE = "https://api.agentmail.to/v0"
STANDUP_INBOX = "ringo_standup@agentmail.to"


def get_or_create_session(conn) -> int:
    today = datetime.now(timezone.utc).date()
    with conn.cursor() as cur:
        cur.execute(
            """INSERT INTO ringorag.standup_sessions (date, status, created_at, updated_at)
               VALUES (%s, 'collecting', NOW(), NOW()) RETURNING id""",
            (today,)
        )
        session_id = cur.fetchone()[0]
        conn.commit()
        return session_id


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


def load_open_tasks(conn, stakeholder_id: int) -> list:
    with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
        cur.execute("""
            SELECT t.id, t.title, t.status, t.priority, t.deadline,
                   p.name AS project_name
            FROM ringorag.tasks t
            LEFT JOIN ringorag.rag_projects p ON p.id = t.project_id
            WHERE t.owner_id = %s
              AND t.status NOT IN ('done', 'cancelled')
            ORDER BY p.name ASC NULLS LAST, t.deadline ASC NULLS LAST
        """, (stakeholder_id,))
        return cur.fetchall()


def format_task_line(task: dict, now: datetime) -> str:
    deadline = task["deadline"]
    title = task["title"]
    status = task["status"] or "open"
    priority = task["priority"] or "normal"

    if deadline:
        if hasattr(deadline, 'tzinfo') and deadline.tzinfo:
            dl = deadline
        else:
            dl = datetime.combine(deadline, datetime.min.time()).replace(tzinfo=timezone.utc) \
                 if not hasattr(deadline, 'hour') \
                 else deadline.replace(tzinfo=timezone.utc)
        diff = (dl.date() - now.date()).days if hasattr(dl, 'date') else None
        if diff is not None and diff < 0:
            due_str = f"⚠️ OVERDUE ({abs(diff)}d ago)"
        elif diff == 0:
            due_str = "🔴 due TODAY"
        elif diff == 1:
            due_str = "🟠 due tomorrow"
        elif diff is not None and diff <= 3:
            due_str = f"🟡 due in {diff}d"
        else:
            due_str = f"due {deadline}"
    else:
        due_str = "no deadline"

    priority_tag = {"high": "🔥", "urgent": "🚨"}.get(priority, "")
    return f"  • {priority_tag}{title} [{status}] — {due_str}"


def format_standup_message(name: str, tasks: list) -> str:
    now = datetime.now(tz=timezone.utc)
    first_name = name.split()[0]

    lines = [
        f"👋 Good morning, {first_name}!",
        "",
        f"Here's your standup for {now.strftime('%A, %d %b %Y')}:",
        "",
    ]

    if not tasks:
        lines.append("✅ No open tasks — you're all clear!")
    else:
        by_project: dict = {}
        for t in tasks:
            proj = t["project_name"] or "Unassigned"
            by_project.setdefault(proj, []).append(t)

        for proj, ptasks in by_project.items():
            lines.append(f"📁 {proj}")
            for t in ptasks:
                lines.append(format_task_line(t, now))
            lines.append("")

    lines += [
        "Please reply with any updates, blockers, or completed items.",
        "— Ringorag 🤖",
    ]
    return "\n".join(lines)


def send_email(to_email: str, subject: str, body: str) -> dict:
    import os
    from dotenv import load_dotenv
    load_dotenv('/home/andrei/.openclaw/workspace/.env')
    api_key = os.environ.get('AGENTMAIL_API_KEY', 'am_us_46c9b5efcc808bf11e1b606182419561ca71bb68ee9458bea3c702d4847d8da4')
    resp = requests.post(
        f"{AGENTMAIL_BASE}/inboxes/{STANDUP_INBOX}/messages/send",
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        json={"to": to_email, "subject": subject, "text": body},
        timeout=30,
    )
    resp.raise_for_status()
    return resp.json()


def send_admin_overview(session_id: int, result: dict, api_key: str):
    """Send admin overview email to a.khrustaleu@aipilots.nl after standup briefings."""
    now = datetime.now(tz=timezone.utc)
    date_str = now.strftime('%d %b %Y')
    n_recipients = len(result.get("sent_to", []))
    subject = f"Standup started — {date_str} ({n_recipients} recipients)"

    lines = [
        f"Standup session started on {date_str}.",
        f"Session ID: {session_id}",
        "",
    ]

    sent = result.get("sent_to", [])
    if sent:
        lines.append(f"✅ Sent briefings to {len(sent)} recipient(s):")
        for s in sent:
            lines.append(f"  • {s['name']} <{s['contact']}> — {s['tasks']} open task(s)")
    else:
        lines.append("✅ No briefings sent (0 recipients).")

    lines.append("")

    skipped = result.get("skipped", [])
    if skipped:
        lines.append(f"⏭️ Skipped {len(skipped)} stakeholder(s):")
        for sk in skipped:
            lines.append(f"  • {sk['name']} — {sk['reason']}")
        lines.append("")

    errors = result.get("errors", [])
    if errors:
        lines.append(f"❌ Send errors ({len(errors)}):")
        for e in errors:
            lines.append(f"  • {e['name']} [{e['channel']}]: {e['error']}")
        lines.append("")

    lines.append("📋 Reminder: standup report will auto-generate at 11:00.")

    body = "\n".join(lines)

    resp = requests.post(
        f"{AGENTMAIL_BASE}/inboxes/{STANDUP_INBOX}/messages/send",
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        json={"to": "a.khrustaleu@aipilots.nl", "subject": subject, "text": body},
        timeout=30,
    )
    resp.raise_for_status()
    return resp.json()


def mark_sent(conn, session_id: int):
    with conn.cursor() as cur:
        cur.execute(
            """UPDATE ringorag.standup_sessions
               SET sent_at = NOW(), updated_at = NOW()
               WHERE id = %s""",
            (session_id,)
        )
        conn.commit()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    conn = psycopg2.connect(**cfg.pg_connect)
    result = {"session_id": None, "sent_to": [], "skipped": [], "errors": []}

    try:
        session_id = get_or_create_session(conn)
        result["session_id"] = session_id

        stakeholders = load_aipilots_stakeholders(conn)
        if not stakeholders:
            result["status"] = "no_recipients"
            print(json.dumps(result, indent=2, default=str))
            return

        today = datetime.now(timezone.utc).strftime('%d %b %Y')

        for s in stakeholders:
            channel = "email" if s["email"] else None

            if not channel:
                result["skipped"].append({"name": s["name"], "reason": "no contact info"})
                continue

            tasks = load_open_tasks(conn, s["id"])
            message = format_standup_message(s["name"], tasks)

            if args.dry_run:
                print(f"\n{'='*60}")
                print(f"DRY RUN → {s['name']} via email ({s['email']}) from {STANDUP_INBOX}")
                print(f"Tasks: {len(tasks)}")
                print(message)
                result["sent_to"].append({
                    "name": s["name"], "channel": "email",
                    "inbox": STANDUP_INBOX, "contact": s["email"],
                    "tasks": len(tasks), "dry_run": True,
                })
                continue

            try:
                send_email(s["email"], f"Daily standup — {today}", message)
                result["sent_to"].append({
                    "name": s["name"], "channel": "email",
                    "inbox": STANDUP_INBOX, "contact": s["email"],
                    "tasks": len(tasks),
                })
                journal("briefing_sent", session_id=session_id,
                        note=f"To: {s['name']} <{s['email']}>, {len(tasks)} tasks",
                        data={"body": message})
            except Exception as e:
                result["errors"].append({
                    "name": s["name"], "channel": "email", "error": str(e),
                })

        if not args.dry_run and result["sent_to"]:
            mark_sent(conn, session_id)
            journal("session_started", session_id=session_id,
                    note=f"{len(result['sent_to'])} briefings sent, {len(result['skipped'])} skipped",
                    data={r['name']: r['contact'] for r in result['sent_to']})

        if not args.dry_run:
            import os
            from dotenv import load_dotenv
            load_dotenv('/home/andrei/.openclaw/workspace/.env')
            api_key = os.environ.get('AGENTMAIL_API_KEY', 'am_us_46c9b5efcc808bf11e1b606182419561ca71bb68ee9458bea3c702d4847d8da4')
            try:
                send_admin_overview(session_id, result, api_key)
            except Exception as e:
                result.setdefault("errors", []).append({
                    "name": "admin_overview", "channel": "email", "error": str(e),
                })

    finally:
        conn.close()

    print(json.dumps(result, indent=2, default=str))


if __name__ == "__main__":
    main()
