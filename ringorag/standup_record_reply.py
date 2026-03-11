#!/usr/bin/env python3
"""
standup_record_reply.py — Record a stakeholder reply to a standup session.

Called by the email poller or Telegram handler when a reply is detected.

Usage:
    # Explicit session:
    python3 standup_record_reply.py \
        --session-id 1 \
        --stakeholder-id 2 \
        --text "Working on PvF categorizer, no blockers" \
        --channel email

    # Auto-detect latest active session (collecting or most recent today):
    python3 standup_record_reply.py \
        --stakeholder-id 2 \
        --text "No blockers today" \
        --channel email

Output JSON: {id, session_id, stakeholder_id, status}
"""

import sys
import json
import argparse

sys.path.insert(0, '/home/andrei/.openclaw/workspace/ringorag')
from config import cfg
from standup_journal import journal
import psycopg2


def get_active_session_id(conn) -> int | None:
    """Return the most relevant session for today: prefer 'collecting', else latest of today."""
    with conn.cursor() as cur:
        # First: prefer a collecting session from today
        cur.execute("""
            SELECT id FROM ringorag.standup_sessions
            WHERE date = CURRENT_DATE AND status = 'collecting'
            ORDER BY id DESC LIMIT 1
        """)
        row = cur.fetchone()
        if row:
            return row[0]
        # Fallback: any session from today, latest first
        cur.execute("""
            SELECT id FROM ringorag.standup_sessions
            WHERE date = CURRENT_DATE
            ORDER BY id DESC LIMIT 1
        """)
        row = cur.fetchone()
        return row[0] if row else None


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--session-id", required=False, type=int, default=None,
                        help="Standup session ID. If omitted, auto-detects today's active session.")
    parser.add_argument("--stakeholder-id", required=True, type=int)
    parser.add_argument("--text", required=True)
    parser.add_argument("--channel", required=True, choices=["email", "telegram"])
    args = parser.parse_args()

    conn = psycopg2.connect(**cfg.pg_connect)
    try:
        session_id = args.session_id
        if session_id is None:
            session_id = get_active_session_id(conn)
            if session_id is None:
                print(json.dumps({"status": "error", "message": "No active standup session found for today"}))
                sys.exit(1)

        with conn.cursor() as cur:
            # Verify session exists
            cur.execute("SELECT id, status FROM ringorag.standup_sessions WHERE id = %s", (session_id,))
            row = cur.fetchone()
            if not row:
                print(json.dumps({"status": "error", "message": f"Session {session_id} not found"}))
                sys.exit(1)

            # Verify stakeholder exists
            cur.execute("SELECT id, name FROM ringorag.stakeholders WHERE id = %s", (args.stakeholder_id,))
            row = cur.fetchone()
            if not row:
                print(json.dumps({"status": "error", "message": f"Stakeholder {args.stakeholder_id} not found"}))
                sys.exit(1)

            # Insert reply
            cur.execute("""
                INSERT INTO ringorag.standup_replies
                    (session_id, stakeholder_id, raw_text, channel, received_at, processed)
                VALUES (%s, %s, %s, %s, NOW(), FALSE)
                RETURNING id
            """, (session_id, args.stakeholder_id, args.text, args.channel))
            reply_id = cur.fetchone()[0]
            conn.commit()

        print(json.dumps({
            "status": "ok",
            "id": reply_id,
            "session_id": session_id,
            "stakeholder_id": args.stakeholder_id,
            "channel": args.channel,
        }))

    except Exception as e:
        print(json.dumps({"status": "error", "message": str(e)}))
        sys.exit(1)
    finally:
        conn.close()


if __name__ == "__main__":
    main()

"""
standup_record_reply.py — Record a stakeholder reply to a standup session.

Called by the email poller or Telegram handler when a reply is detected.

Usage:
    python3 standup_record_reply.py \
        --session-id 1 \
        --stakeholder-id 2 \
        --text "Working on PvF categorizer, no blockers" \
        --channel email

Output JSON: {id, session_id, stakeholder_id, status}
"""

import sys
import json
import argparse

sys.path.insert(0, '/home/andrei/.openclaw/workspace/ringorag')
from config import cfg
from standup_journal import journal
import psycopg2


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--session-id", required=True, type=int)
    parser.add_argument("--stakeholder-id", required=True, type=int)
    parser.add_argument("--text", required=True)
    parser.add_argument("--channel", required=True, choices=["email", "telegram"])
    args = parser.parse_args()

    conn = psycopg2.connect(**cfg.pg_connect)
    try:
        with conn.cursor() as cur:
            # Verify session exists
            cur.execute("SELECT id FROM ringorag.standup_sessions WHERE id = %s", (args.session_id,))
            if not cur.fetchone():
                print(json.dumps({"status": "error", "message": f"Session {args.session_id} not found"}))
                sys.exit(1)

            # Verify stakeholder exists
            cur.execute("SELECT id, name FROM ringorag.stakeholders WHERE id = %s", (args.stakeholder_id,))
            row = cur.fetchone()
            if not row:
                print(json.dumps({"status": "error", "message": f"Stakeholder {args.stakeholder_id} not found"}))
                sys.exit(1)

            # Insert reply (idempotent: allow multiple replies per stakeholder per session)
            cur.execute("""
                INSERT INTO ringorag.standup_replies
                    (session_id, stakeholder_id, raw_text, channel, received_at, processed)
                VALUES (%s, %s, %s, %s, NOW(), FALSE)
                RETURNING id
            """, (args.session_id, args.stakeholder_id, args.text, args.channel))
            reply_id = cur.fetchone()[0]
            conn.commit()
            journal("reply_received", session_id=session_id,
                    note=f"stakeholder_id={args.stakeholder_id} channel={args.channel}",
                    data={"preview": args.text[:120].replace('\n', ' ')})

        print(json.dumps({
            "status": "ok",
            "id": reply_id,
            "session_id": args.session_id,
            "stakeholder_id": args.stakeholder_id,
            "channel": args.channel,
        }))

    except Exception as e:
        print(json.dumps({"status": "error", "message": str(e)}))
        sys.exit(1)
    finally:
        conn.close()


if __name__ == "__main__":
    main()
