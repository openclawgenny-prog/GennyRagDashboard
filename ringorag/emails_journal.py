#!/usr/bin/env python3
"""
emails_journal.py — Append structured entries to the emails journal file.

Called by email_poller.py to log key events: emails received, actions taken,
agents spawned, replies sent, errors.

Usage (from other scripts):
    from emails_journal import journal
    journal("email_received", sender="a@b.com", subject="Test", note="classified as PvF TV")
    journal("agent_spawned", sender="a@b.com", note="actionable: task update")
    journal("reply_sent", sender="a@b.com", note="Phase 1 reply sent")

Or from CLI:
    python3 emails_journal.py --event email_received --sender a@b.com --subject "Test" --note "classified"

Journal file: /home/andrei/.openclaw/workspace/ringorag/emails.journal.md
"""

import sys
import json
import argparse
from datetime import datetime, timezone
from pathlib import Path

JOURNAL_FILE = Path(__file__).parent / "emails.journal.md"


def journal(event: str, sender: str = None, subject: str = None,
            note: str = None, data: dict = None):
    """Append one entry to the emails journal."""
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    sender_str = f" from `{sender}`" if sender else ""
    subj_str = f' "{subject}"' if subject else ""
    note_str = f" — {note}" if note else ""
    data_str = ""
    if data:
        data_str = "\n" + "\n".join(f"  - {k}: {v}" for k, v in data.items())

    entry = f"### {now} `{event}`{sender_str}{subj_str}{note_str}{data_str}\n\n"

    with open(JOURNAL_FILE, "a") as f:
        f.write(entry)


def _ensure_header():
    if not JOURNAL_FILE.exists():
        with open(JOURNAL_FILE, "w") as f:
            f.write("# Emails Journal\n\n"
                    "_Append-only log of all inbound email processing events and initiated actions._\n\n"
                    "---\n\n")


_ensure_header()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--event", required=True)
    parser.add_argument("--sender", default=None)
    parser.add_argument("--subject", default=None)
    parser.add_argument("--note", default=None)
    parser.add_argument("--data", default=None, help="JSON string of extra key/value pairs")
    args = parser.parse_args()

    extra = json.loads(args.data) if args.data else None
    journal(args.event, sender=args.sender, subject=args.subject, note=args.note, data=extra)
    print(json.dumps({"status": "ok", "file": str(JOURNAL_FILE)}))
