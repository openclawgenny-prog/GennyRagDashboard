#!/usr/bin/env python3
"""
standup_generate_report.py — Phase 3: Generate standup report via Ollama.

Usage:
    python3 standup_generate_report.py --session-id <id>

Output JSON: {session_id, report (first 500 chars), status}
"""

import sys
import json
import argparse
import requests

sys.path.insert(0, '/home/andrei/.openclaw/workspace/ringorag')
from config import cfg
from standup_journal import journal
from llm import chat as llm_chat
import psycopg2
import psycopg2.extras

OLLAMA_URL = "http://172.17.0.2:11434"
OLLAMA_MODEL = cfg.ollama_model  # qwen3:8b per config


def load_session(conn, session_id: int) -> dict:
    with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
        cur.execute("SELECT * FROM ringorag.standup_sessions WHERE id = %s", (session_id,))
        return cur.fetchone()


def load_replies(conn, session_id: int) -> list:
    with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
        cur.execute("""
            SELECT r.*, s.name AS stakeholder_name
            FROM ringorag.standup_replies r
            JOIN ringorag.stakeholders s ON s.id = r.stakeholder_id
            WHERE r.session_id = %s
            ORDER BY r.received_at
        """, (session_id,))
        return cur.fetchall()


def load_aipilots_stakeholders(conn) -> list:
    with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
        cur.execute("""
            SELECT id, name FROM ringorag.stakeholders
            WHERE LOWER(organization) = 'aipilots'
            ORDER BY name
        """)
        return cur.fetchall()


def generate_report(session_date, replies: list, all_stakeholders: list) -> str:
    replied_ids = {r["stakeholder_id"] for r in replies}
    no_reply = [s["name"] for s in all_stakeholders if s["id"] not in replied_ids]

    replies_block = "\n\n".join([
        f"**{r['stakeholder_name']} ({r['channel']}):**\n{r['raw_text']}"
        for r in replies
    ]) if replies else "(No replies received)"

    no_reply_block = ", ".join(no_reply) if no_reply else "None"

    system = (
        "You are Ringorag, an AI project manager. Generate a concise daily standup report. "
        "Use sections: ✅ Completed, 🔄 In progress, ⚠️ Blockers, 📅 Deadlines, 🔇 No update. "
        "Be concise, use bullet points, base it strictly on the replies provided."
    )
    prompt = f"""Generate a standup report for {session_date}.

Standup replies received:
{replies_block}

No update received from: {no_reply_block}

Output the standup report with sections: ✅ Completed since yesterday, 🔄 In progress today, ⚠️ Blockers, 📅 Deadlines today/this week, 🔇 No update received."""

    # Primary: use OpenClaw Gateway LLM (same as rest of codebase)
    try:
        return llm_chat(prompt, system=system, max_tokens=1000, temperature=0.3)
    except Exception as gateway_err:
        # Fallback: try Ollama direct if available
        try:
            resp = requests.post(
                f"{OLLAMA_URL}/api/generate",
                json={"model": OLLAMA_MODEL, "prompt": f"{system}\n\n{prompt}", "stream": False},
                timeout=120,
            )
            resp.raise_for_status()
            return resp.json().get("response", "").strip()
        except Exception as ollama_err:
            raise RuntimeError(f"Both LLM backends failed — Gateway: {gateway_err}, Ollama: {ollama_err}")


def save_report(conn, session_id: int, report: str):
    with conn.cursor() as cur:
        cur.execute("""
            UPDATE ringorag.standup_sessions
            SET report_draft = %s, status = 'review', updated_at = NOW()
            WHERE id = %s
        """, (report, session_id))
        conn.commit()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--session-id", required=True, type=int)
    args = parser.parse_args()

    conn = psycopg2.connect(**cfg.pg_connect)
    try:
        session = load_session(conn, args.session_id)
        if not session:
            print(json.dumps({"status": "error", "message": f"Session {args.session_id} not found"}))
            sys.exit(1)

        replies = load_replies(conn, args.session_id)
        all_stakeholders = load_aipilots_stakeholders(conn)

        report = generate_report(session["date"], replies, all_stakeholders)

        if not report:
            print(json.dumps({"status": "error", "message": "Ollama returned empty report"}))
            sys.exit(1)

        save_report(conn, args.session_id, report)
        journal("report_generated", session_id=args.session_id,
                note=f"{len(replies)} replies received, {len(report)} chars",
                data={"status": "review"})

        print(json.dumps({
            "status": "ok",
            "session_id": args.session_id,
            "report": report[:500],
            "report_length": len(report),
            "replies_count": len(replies),
            "no_reply_count": len(all_stakeholders) - len({r["stakeholder_id"] for r in replies}),
        }, default=str))

    except Exception as e:
        print(json.dumps({"status": "error", "message": str(e)}))
        sys.exit(1)
    finally:
        conn.close()


if __name__ == "__main__":
    main()
