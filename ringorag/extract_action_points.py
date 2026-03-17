#!/usr/bin/env python3
"""
extract_action_points.py — LLM-powered action point extractor for Ringorag.

This script calls the LLM with a hyper-focused prompt asking ONLY for a JSON
array of action points. It then calls store_action_point.py for each one.

Usage:
    python3 extract_action_points.py \
        --message "for skilled voice agent we should check how the KB is working" \
        --channel telegram \
        --sender "MrGreen"

Output JSON:
    {
        "action_points_found": 2,
        "stored": [
            {"id": 5, "title": "...", "project": "...", "deadline": "...", "haystack_doc_id": "..."},
            ...
        ],
        "failed": [],
        "summary": "✅ Check KB functionality → PvF Skilled Voice Agent, due 2026-03-11 09:00 CET"
    }

If no action points found:
    {"action_points_found": 0, "stored": [], "failed": [], "summary": ""}
"""

import sys
import json
import argparse
import subprocess
import os
import re

sys.path.insert(0, '/home/andrei/.openclaw/workspace/ringorag')
from config import cfg
import psycopg2
from llm import chat as llm_chat

# Load project names for the prompt
def get_project_names() -> list[str]:
    try:
        conn = psycopg2.connect(**cfg.pg_connect)
        cur = conn.cursor()
        cur.execute("SELECT name FROM ringorag.rag_projects ORDER BY name")
        names = [r[0] for r in cur.fetchall()]
        conn.close()
        return names
    except Exception:
        return []


PROJECT_MGMT_PATTERNS = [
    r'\badd\s+project\b',
    r'\bcreate\s+project\b',
    r'\bnew\s+project\b',
    r'\bremove\s+project\b',
    r'\bdelete\s+project\b',
    r'\barchive\s+project\b',
    r'\bupdate\s+project\b',
    r'\blist\s+projects?\b',
    r'\bshow\s+projects?\b',
]

def is_project_management_command(message: str) -> bool:
    msg = message.lower()
    return any(re.search(p, msg) for p in PROJECT_MGMT_PATTERNS)


EXTRACT_SYSTEM = """You are an action point extractor. Your ONLY job is to output a JSON array.

Rules:
- Output ONLY a raw JSON array. No markdown, no explanation, no preamble.
- Each item: {"title": "...", "project": "...", "deadline": "..."}
- "title": concise imperative action (e.g. "Check knowledge base functionality")
- "project": best matching project name from the list provided, or empty string if unclear
- "deadline": copy the EXACT phrase from the message (e.g. "in 2 weeks", "tomorrow", "next Monday", "end of day"). Do NOT resolve to a date. If no deadline mentioned, use "tomorrow".
- If NO action points exist, output exactly: []

Do NOT extract as action points:
- Direct commands addressed to the assistant: "write email to X", "send X to Y", "look up X", "create a task for X", "tell X that..."
- Messages where the user is instructing the assistant to do something RIGHT NOW (2nd-person imperative)
These are immediate actions — not future commitments to store.

Action points ARE:
- Future commitments: "I should...", "we need to...", "I'll send...", "remind me to..."
- Delegated to-dos where someone other than the assistant is the actor
- Follow-up items from meetings/notes

Action points include:
- Explicit tasks: "please do X", "we need to Y", "check Z"
- Implicit commitments: "we should X", "let's check", "I'll send"
- Follow-ups: "remind me", "don't forget", "I'll get back"
- Scheduling tasks: "pick a date", "decide on X", "shall be picked/decided" — extract as a task even if the rest of the message is about a deadline or project fact
- Events / meetings: "meeting planned", "call scheduled", "demo on Thursday" — extract as "Attend meeting with X" or "Join call with X"

IMPORTANT: A message can contain BOTH a project fact (deadline, status) AND an action point (pick a date, decide on something).
Extract the action point even if most of the message is factual.
Example: "deadline in 2 weeks, somewhere next days shall be picked" → [{"title": "Pick start date", "project": "...", "deadline": "in 2 days"}]
Example: "meeting with Unicom planned for coming Thursday" → [{"title": "Attend meeting with Unicom", "project": "Unicom voice agent", "deadline": "coming Thursday"}]

Do NOT include pure FYI statements with zero implied next step.
"""


def extract_with_llm(message: str, project_names: list[str]) -> list[dict]:
    projects_str = ", ".join(project_names) if project_names else "unknown"
    prompt = f"""Known projects: {projects_str}

Message:
\"\"\"{message}\"\"\"

Extract all action points as a JSON array."""

    raw = llm_chat(
        prompt,
        system=EXTRACT_SYSTEM,
        model="github-copilot/gpt-5-mini",
        max_tokens=500,
        temperature=0.0,
    )

    # Strip any markdown fences just in case
    text = raw.strip()
    text = re.sub(r'^```[a-z]*\n?', '', text)
    text = re.sub(r'\n?```$', '', text)
    text = text.strip()

    if not text or text == "[]":
        return []

    parsed = json.loads(text)
    if not isinstance(parsed, list):
        return []
    return parsed


def store_one(item: dict, channel: str, raw_text: str) -> dict:
    """Call store_action_point.py for one action point. Returns result dict."""
    script = "/home/andrei/.openclaw/workspace/ringorag/store_action_point.py"
    cmd = [
        sys.executable, script,
        "--title", item.get("title", "").strip(),
        "--project", item.get("project", "").strip(),
        "--deadline", item.get("deadline", "tomorrow"),
        "--channel", channel,
        "--raw_text", raw_text[:500],
    ]
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
        return json.loads(result.stdout.strip())
    except Exception as e:
        return {"status": "error", "message": str(e), "title": item.get("title", "")}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--message", required=True, help="Inbound message text")
    parser.add_argument("--channel", default="unknown")
    parser.add_argument("--sender", default="unknown")
    args = parser.parse_args()

    project_names = get_project_names()

    if is_project_management_command(args.message):
        print(json.dumps({"action_points_found": 0, "stored": [], "failed": [], "summary": ""}))
        sys.exit(0)

    # Extract action points via focused LLM call
    try:
        action_points = extract_with_llm(args.message, project_names)
    except json.JSONDecodeError:
        # LLM returned garbage — no action points
        action_points = []
    except Exception as e:
        print(json.dumps({"status": "error", "message": f"LLM extraction failed: {e}"}))
        sys.exit(1)

    stored = []
    failed = []

    for item in action_points:
        if not item.get("title"):
            continue
        result = store_one(item, args.channel, args.message)
        if result.get("status") == "ok":
            stored.append(result)
        else:
            failed.append(result)

    # Build one-line summary for Ringorag to confirm to user
    if stored:
        lines = [f"✅ {r['title']} → {r['project']}, due {r['deadline']}" for r in stored]
        summary = "\n".join(lines)
    else:
        summary = ""

    print(json.dumps({
        "action_points_found": len(action_points),
        "stored": stored,
        "failed": failed,
        "summary": summary,
    }))


if __name__ == "__main__":
    main()
