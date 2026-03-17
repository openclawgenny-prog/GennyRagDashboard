#!/usr/bin/env python3
"""
reply_email.py — Reply to an existing email thread via AgentMail.

Usage:
    python3 reply_email.py --message-id "<message_id>" --body "<reply text>"

The --message-id must be the full AgentMail message_id of the email being replied to.
This keeps the reply in the same thread.

Output (JSON):
    {"status": "sent", "message_id": "...", "thread_id": "..."}
    {"status": "error", "message": "..."}
"""

import argparse
import json
import os
import sys
import urllib.parse
import requests

from dotenv import load_dotenv

load_dotenv('/home/andrei/.openclaw/workspace/.env')

INBOX = 'ringo@agentmail.to'
AGENTMAIL_BASE = 'https://api.agentmail.to/v0'
AGENTMAIL_BASE = 'https://api.agentmail.to/v0'


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--message-id', required=True, help='Full message_id of the email to reply to')
    parser.add_argument('--body', required=True, help='Reply body text')
    parser.add_argument('--inbox', default='ringo@agentmail.to', help='AgentMail inbox to send reply from')
    args = parser.parse_args()

    api_key = os.environ.get('AGENTMAIL_API_KEY')
    if not api_key:
        print(json.dumps({'status': 'error', 'message': 'AGENTMAIL_API_KEY not set'}))
        sys.exit(1)

    encoded_id = urllib.parse.quote(args.message_id, safe='')
    url = f"{AGENTMAIL_BASE}/inboxes/{args.inbox}/messages/{encoded_id}/reply"

    try:
        resp = requests.post(
            url,
            headers={
                'Authorization': f'Bearer {api_key}',
                'Content-Type': 'application/json',
            },
            json={'text': args.body},
            timeout=30,
        )
        if resp.status_code in (200, 201):
            data = resp.json()
            print(json.dumps({
                'status': 'sent',
                'message_id': data.get('message_id', ''),
                'thread_id': data.get('thread_id', ''),
                'AGENT_INSTRUCTION': '✅ Reply sent in-thread successfully.',
            }))
        else:
            print(json.dumps({
                'status': 'error',
                'http_status': resp.status_code,
                'message': resp.text[:300],
            }))
            sys.exit(1)
    except Exception as e:
        print(json.dumps({'status': 'error', 'message': str(e)}))
        sys.exit(1)


if __name__ == '__main__':
    main()
