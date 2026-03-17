#!/usr/bin/env python3
"""
draft_email.py — Resolve contact and produce a formatted email draft for user confirmation.

Usage:
    python3 draft_email.py --to "Andrei" --subject "Info request" --body "Hi, please provide..."

Output (JSON):
    {
      "status": "ok" | "not_found" | "ambiguous",
      "stakeholder_id": 2,
      "name": "Andrei Khrustaleu",
      "email": "a.khrustaleu@aipilots.nl",
      "subject": "...",
      "body": "...",
      "draft": "<formatted draft for display to user>"
    }
"""

import argparse
import json
import sys

sys.path.insert(0, '/home/andrei/.openclaw/workspace/ringorag')
from resolve_contact import resolve


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--to', required=True, help='Recipient name (looked up in DB)')
    parser.add_argument('--subject', required=True, help='Email subject')
    parser.add_argument('--body', required=True, help='Email body text')
    args = parser.parse_args()

    contact = resolve(args.to, preferred_channel='email')

    if contact['status'] == 'not_found':
        print(json.dumps({
            'status': 'not_found',
            'message': contact.get('message', f"No stakeholder matching '{args.to}'")
        }))
        sys.exit(1)

    if contact['status'] == 'ambiguous':
        print(json.dumps({
            'status': 'ambiguous',
            'candidates': contact.get('candidates', [])
        }))
        sys.exit(1)

    email = contact['identifier']
    name = contact['name']

    draft = (
        f"📧 Draft email to {name} ({email}):\n\n"
        f"Subject: {args.subject}\n"
        f"{'─' * 40}\n"
        f"{args.body}\n"
        f"{'─' * 40}\n\n"
        f"Send? (yes / edit / cancel)"
    )

    print(json.dumps({
        'status': 'ok',
        'stakeholder_id': contact['stakeholder_id'],
        'name': name,
        'email': email,
        'subject': args.subject,
        'body': args.body,
        'draft': draft,
        'AGENT_INSTRUCTION': (
            f"Show the 'draft' field above verbatim to the user. "
            f"Then STOP and wait for their reply. "
            f"Do NOT send the email yet. "
            f"Only send after the user replies with yes/send/ok/confirm. "
            f"When confirmed, send to: {email}"
        )
    }, ensure_ascii=False))


if __name__ == '__main__':
    main()
