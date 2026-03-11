#!/usr/bin/env python3
"""
run_standup.py — Send async standup briefings to AiPilots stakeholders.

Sends a personalised message per stakeholder with:
- Their open tasks (grouped by project, sorted by deadline)
- Overdue items highlighted
- Upcoming deadlines (next 3 days) flagged

Delivery: Telegram (if telegram ID set), otherwise email.

Usage:
    python3 run_standup.py [--dry-run] [--sender <email>]

Output: JSON with send results.
"""

import sys
import json
import argparse
import subprocess as _sp
import requests
from datetime import datetime, timezone, timedelta

sys.path.insert(0, '/home/andrei/.openclaw/workspace/ringorag')
from config import cfg
import psycopg2
import psycopg2.extras

GATEWAY_URL   = "http://127.0.0.1:18789"
HOOKS_TOKEN   = "1b35d827c072c228392b8d9155a06e9ce95bd3e8069ef285d9135441731ef9f9"
TELEGRAM_CHAT = "191406357"  # admin summary target

AGENTMAIL_BASE = "https://api.agentmail.to/v0"
AGENTMAIL_KEY  = None  # loaded from env


def load_aipilots_stakeholders(conn) -> list:
    """Return AiPilots stakeholders that have either a telegram ID or email."""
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
    """Return open tasks for a stakeholder, grouped by project, sorted by deadline."""
    with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
        cur.execute("""
            SELECT t.id, t.title, t.status, t.priority, t.deadline,
                   p.name AS project_name
            FROM ringorag.tasks t
            LEFT JOIN public.rag_projects p ON p.id = t.project_id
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
        # deadline may be date or datetime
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
        f"",
        f"Here's your standup for {now.strftime('%A, %d %b %Y')}:",
        "",
    ]

    if not tasks:
        lines.append("✅ No open tasks — you're all clear!")
    else:
        # Group by project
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


def send_telegram(telegram_id: str, message: str) -> dict:
    """Send via OpenClaw gateway hooks/agent → ringorag agent, targeting Telegram."""
    resp = requests.post(
        f"{GATEWAY_URL}/hooks/agent",
        headers={
            "Authorization": f"Bearer {HOOKS_TOKEN}",
            "Content-Type": "application/json",
        },
        json={
            "agentId": "ringorag",
            "message": f"SYSTEM: Send the following standup message verbatim via Telegram to chat_id {telegram_id}. "
                       f"Use the message tool with channel=telegram and target={telegram_id}.\n\n{message}",
            "name": "Standup",
            "deliver": False,
        },
        timeout=15,
    )
    resp.raise_for_status()
    return resp.json()


def send_telegram_direct(telegram_id: str, message: str) -> dict:
    """Send directly via Telegram Bot API."""
    import os
    from dotenv import load_dotenv
    load_dotenv('/home/andrei/.openclaw/workspace/.env')
    bot_token = os.environ.get('TELEGRAM_BOT_TOKEN', '8156733398:AAFe9biccx6Ye_ZskwC4q3RZ4tVokJVINIU')
    resp = requests.post(
        f"https://api.telegram.org/bot{bot_token}/sendMessage",
        json={"chat_id": telegram_id, "text": message, "parse_mode": ""},
        timeout=15,
    )
    resp.raise_for_status()
    return resp.json()


def send_email(to_email: str, name: str, message: str) -> dict:
    """Send standup via email using AgentMail."""
    import os
    from dotenv import load_dotenv
    load_dotenv('/home/andrei/.openclaw/workspace/.env')
    api_key = os.environ.get('AGENTMAIL_API_KEY')
    if not api_key:
        raise ValueError("AGENTMAIL_API_KEY not set")

    today = datetime.now().strftime('%d %b %Y')
    resp = requests.post(
        f"{AGENTMAIL_BASE}/inboxes/ringo@agentmail.to/messages/send",
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        json={
            "to": to_email,
            "subject": f"Daily standup — {today}",
            "text": message,
        },
        timeout=30,
    )
    resp.raise_for_status()
    return resp.json()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--sender", default="system")
    args = parser.parse_args()

    result = {"status": "ok", "sent_to": [], "skipped": [], "errors": []}

    conn = psycopg2.connect(**cfg.pg_connect)
    try:
        stakeholders = load_aipilots_stakeholders(conn)

        if not stakeholders:
            result["status"] = "no_recipients"
            print(json.dumps(result, indent=2, default=str))
            return

        for s in stakeholders:
            tasks = load_open_tasks(conn, s["id"])
            message = format_standup_message(s["name"], tasks)
            channel = "telegram" if s["telegram"] else ("email" if s["email"] else None)

            if not channel:
                result["skipped"].append({"name": s["name"], "reason": "no contact info"})
                continue

            if args.dry_run:
                print(f"\n{'='*60}")
                print(f"DRY RUN → {s['name']} via {channel} ({s['telegram'] or s['email']})")
                print(f"Tasks: {len(tasks)}")
                print(message)
                result["sent_to"].append({
                    "name": s["name"], "channel": channel,
                    "tasks": len(tasks), "dry_run": True,
                })
                continue

            try:
                if channel == "telegram":
                    send_telegram_direct(s["telegram"], message)
                else:
                    send_email(s["email"], s["name"], message)

                result["sent_to"].append({
                    "name": s["name"],
                    "channel": channel,
                    "contact": s["telegram"] or s["email"],
                    "tasks": len(tasks),
                })
            except Exception as e:
                result["errors"].append({
                    "name": s["name"],
                    "channel": channel,
                    "error": str(e),
                })

    finally:
        conn.close()

    print(json.dumps(result, indent=2, default=str))


if __name__ == "__main__":
    main()
