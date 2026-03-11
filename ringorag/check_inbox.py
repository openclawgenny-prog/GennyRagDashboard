#!/usr/bin/env python3
"""
check_inbox.py — Poll agentmail inbox for new messages and forward to Ringorag session.

Usage:
    python3 check_inbox.py [--since-minutes 10] [--dry-run]

Checks for unread messages newer than --since-minutes. For each new message,
forwards it to the Ringorag Telegram session via OpenClaw sessions_send API.

State tracked in: /tmp/ringorag_inbox_last_seen.txt (message_id of last processed)
"""

import argparse
import json
import os
import sys
import requests
from datetime import datetime, timezone, timedelta
from pathlib import Path
from dotenv import load_dotenv

load_dotenv('/home/andrei/.openclaw/workspace/.env')

INBOX = 'openclawgenny@agentmail.to'
API_KEY = os.environ['AGENTMAIL_API_KEY']
AGENTMAIL_BASE = 'https://api.agentmail.to/v0'
STATE_FILE = Path('/tmp/ringorag_inbox_last_seen.txt')

# OpenClaw gateway
GATEWAY_URL = 'http://127.0.0.1:18789'
GATEWAY_TOKEN = '188fbc1f92735e5baf0b2a0d9c9c3e19ae89424e96e5ba1a'
RINGORAG_SESSION = 'agent:ringorag:telegram:direct:191406357'


def agentmail_headers():
    return {'Authorization': f'Bearer {API_KEY}', 'Content-Type': 'application/json'}


def list_messages():
    resp = requests.get(
        f'{AGENTMAIL_BASE}/inboxes/{INBOX}/messages',
        headers=agentmail_headers(),
        timeout=15
    )
    resp.raise_for_status()
    return resp.json().get('messages', [])


def get_last_seen():
    if STATE_FILE.exists():
        return STATE_FILE.read_text().strip()
    return None


def set_last_seen(message_id: str):
    STATE_FILE.write_text(message_id)


def forward_to_ringorag(msg: dict, dry_run: bool = False):
    sender = msg.get('from_', msg.get('from', 'unknown'))
    subject = msg.get('subject', '(no subject)')
    body = msg.get('text') or msg.get('html') or '(no body)'
    # Truncate long bodies
    if len(body) > 2000:
        body = body[:2000] + '\n...(truncated)'

    text = (
        f"📨 Incoming email to Ringorag inbox:\n"
        f"From: {sender}\n"
        f"Subject: {subject}\n"
        f"---\n{body}"
    )

    if dry_run:
        print(f"[DRY RUN] Would forward to {RINGORAG_SESSION}:\n{text}\n")
        return

    resp = requests.post(
        f'{GATEWAY_URL}/api/sessions/{RINGORAG_SESSION}/message',
        headers={
            'Authorization': f'Bearer {GATEWAY_TOKEN}',
            'Content-Type': 'application/json'
        },
        json={'message': text},
        timeout=15
    )
    if resp.status_code == 200:
        print(f"Forwarded: {subject} from {sender}")
    else:
        print(f"Failed to forward ({resp.status_code}): {resp.text}", file=sys.stderr)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--since-minutes', type=int, default=10)
    parser.add_argument('--dry-run', action='store_true')
    args = parser.parse_args()

    messages = list_messages()
    if not messages:
        print("No messages in inbox.")
        return

    last_seen = get_last_seen()
    cutoff = datetime.now(timezone.utc) - timedelta(minutes=args.since_minutes)

    new_messages = []
    newest_id = None

    for msg in messages:
        msg_id = msg.get('message_id') or msg.get('id')
        # Skip already seen
        if last_seen and msg_id == last_seen:
            break

        # Check timestamp if available
        received = msg.get('received_at') or msg.get('date')
        if received:
            try:
                ts = datetime.fromisoformat(received.replace('Z', '+00:00'))
                if ts < cutoff:
                    continue
            except Exception:
                pass

        # Skip messages sent by us
        from_addr = msg.get('from_', msg.get('from', ''))
        if INBOX in str(from_addr):
            continue

        new_messages.append(msg)
        if newest_id is None:
            newest_id = msg_id

    if not new_messages:
        print("No new inbound messages.")
        return

    print(f"Found {len(new_messages)} new message(s).")
    for msg in reversed(new_messages):  # oldest first
        forward_to_ringorag(msg, dry_run=args.dry_run)

    if newest_id and not args.dry_run:
        set_last_seen(newest_id)


if __name__ == '__main__':
    main()
