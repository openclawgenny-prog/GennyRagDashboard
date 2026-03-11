#!/usr/bin/env python3
"""
standup_process.py — Phase 5: Extract action points from report and store as tasks.

Usage:
    python3 standup_process.py --session-id <id>

Output JSON: {session_id, extracted_items[], status}
"""

import sys
import json
import argparse
import subprocess

sys.path.insert(0, '/home/andrei/.openclaw/workspace/ringorag')
from config import cfg
from standup_journal import journal
import psycopg2
import psycopg2.extras


def load_session(conn, session_id: int) -> dict:
    with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
        cur.execute("SELECT * FROM ringorag.standup_sessions WHERE id = %s", (session_id,))
        return cur.fetchone()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--session-id", required=True, type=int)
    args = parser.parse_args()

    conn = psycopg2.connect(**cfg.pg_connect)
    result = {"session_id": args.session_id, "extracted_items": [], "status": "ok"}

    try:
        session = load_session(conn, args.session_id)
        if not session:
            print(json.dumps({"status": "error", "message": f"Session {args.session_id} not found"}))
            sys.exit(1)

        report = session.get("report_draft") or ""
        if not report:
            print(json.dumps({"status": "error", "message": "No report_draft — run standup_generate_report first"}))
            sys.exit(1)

        # Run extract_action_points.py on the full report text
        script = "/home/andrei/.openclaw/workspace/ringorag/extract_action_points.py"
        cmd = [
            sys.executable, script,
            "--message", report,
            "--channel", "standup_report",
            "--sender", f"standup_session_{args.session_id}",
        ]
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=120)

        if proc.returncode != 0:
            print(json.dumps({
                "status": "error",
                "message": f"extract_action_points failed: {proc.stderr[:300]}",
            }))
            sys.exit(1)

        try:
            extraction = json.loads(proc.stdout.strip())
        except json.JSONDecodeError:
            print(json.dumps({"status": "error", "message": f"Bad JSON from extractor: {proc.stdout[:200]}"}))
            sys.exit(1)

        result["extracted_items"] = extraction.get("stored", [])
        result["action_points_found"] = extraction.get("action_points_found", 0)
        result["failed"] = extraction.get("failed", [])

        # Mark session as processed
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE ringorag.standup_sessions SET status = 'processed', updated_at = NOW() WHERE id = %s",
                (args.session_id,)
            )
            conn.commit()
        result["status"] = "processed"
        n_items = len(result.get('extracted_items', []))
        journal("session_closed", session_id=args.session_id,
                note=f"Standup session complete — {n_items} action points extracted",
                data={"action_points": n_items, "status": "processed"})

    except Exception as e:
        result["status"] = "error"
        result["message"] = str(e)
        sys.exit(1)
    finally:
        conn.close()

    print(json.dumps(result, indent=2, default=str))


if __name__ == "__main__":
    main()
