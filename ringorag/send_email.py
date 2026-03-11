#!/usr/bin/env python3
"""
send_email.py — Send an email from ringo@agentmail.to after confirmation.

Usage:
    python3 send_email.py --to "<email>" --subject "<subject>" --body "<body>"

This script is called ONLY after the user has confirmed the draft shown by draft_email.py.
The --to argument must be the resolved email address from draft_email.py output, not a name.

Output (JSON):
    {"status": "sent", "message_id": "...", "to": "...", "subject": "..."}
"""

import argparse
import json
import os
import sys

from dotenv import load_dotenv

load_dotenv('/home/andrei/.openclaw/workspace/.env')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--to', required=True, help='Recipient email address (resolved, not a name)')
    parser.add_argument('--subject', required=True)
    parser.add_argument('--body', required=True)
    parser.add_argument('--inbox', default='ringo@agentmail.to', help='AgentMail inbox to send from')
    args = parser.parse_args()

    # Validate looks like an email
    if '@' not in args.to:
        print(json.dumps({
            'status': 'error',
            'message': f"Invalid email address: '{args.to}'. Use draft_email.py first to resolve the correct address."
        }))
        sys.exit(1)

    try:
        from agentmail import AgentMail
        client = AgentMail(api_key=os.environ['AGENTMAIL_API_KEY'])
        result = client.inboxes.messages.send(
            args.inbox,
            to=args.to,
            subject=args.subject,
            text=args.body,
        )
        print(json.dumps({
            'status': 'sent',
            'message_id': str(result.message_id),
            'to': args.to,
            'subject': args.subject,
            'AGENT_INSTRUCTION': f"Email sent successfully. Confirm to user: ✅ Email sent to {args.to}"
        }))
    except Exception as e:
        print(json.dumps({'status': 'error', 'message': str(e)}))
        sys.exit(1)


if __name__ == '__main__':
    main()
