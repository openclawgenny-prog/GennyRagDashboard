#!/usr/bin/env python3
"""
standup_journal.py — Append structured entries to the standup journal file.

All standup scripts call journal() to log their key events in a shared,
human-readable journal. The journal is append-only — never overwritten.

Usage (from other scripts):
    from standup_journal import journal
    journal("session_started", session_id=3, recipients=["a@b.com"])

Or from CLI:
    python3 standup_journal.py --event session_started --session-id 3 --note "3 emails sent"

Journal file: /home/andrei/.openclaw/workspace/ringorag/standup.journal.md
"""

import sys
import json
import argparse
from datetime import datetime, timezone
from pathlib import Path

JOURNAL_FILE = Path(__file__).parent / "standup.journal.md"


def journal(event: str, session_id: int = None, note: str = None, data: dict = None):
    """Append one entry to the standup journal."""
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    sid = f" [session {session_id}]" if session_id else ""
    note_str = f" — {note}" if note else ""
    data_str = ""
    if data:
        data_str = "\n" + "\n".join(f"  - {k}: {v}" for k, v in data.items())

    entry = f"### {now}{sid} `{event}`{note_str}{data_str}\n\n"

    with open(JOURNAL_FILE, "a") as f:
        f.write(entry)


def _ensure_header():
    if not JOURNAL_FILE.exists():
        with open(JOURNAL_FILE, "w") as f:
            f.write("# Standup Journal\n\n"
                    "_Append-only log of all standup session events._\n\n"
                    "---\n\n")


_ensure_header()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--event", required=True)
    parser.add_argument("--session-id", type=int, default=None)
    parser.add_argument("--note", default=None)
    parser.add_argument("--data", default=None, help="JSON string of extra key/value pairs")
    args = parser.parse_args()

    extra = json.loads(args.data) if args.data else None
    journal(args.event, session_id=args.session_id, note=args.note, data=extra)
    print(json.dumps({"status": "ok", "file": str(JOURNAL_FILE)}))
