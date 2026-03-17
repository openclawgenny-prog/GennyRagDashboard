#!/usr/bin/env python3
"""
list_projects.py — Print all RingoRag projects with their descriptions.
Used by the /projects slash command (zero agent tokens).
"""
import sys
sys.path.insert(0, '/home/andrei/.openclaw/workspace/ringorag')
from config import cfg
import psycopg2

conn = psycopg2.connect(**cfg.pg_connect)
cur = conn.cursor()
cur.execute("""
    SELECT name, description
    FROM ringorag.rag_projects
    ORDER BY name
""")
rows = cur.fetchall()
conn.close()

if not rows:
    print("No projects found.")
    sys.exit(0)

lines = ["📁 *RingoRag Projects*\n"]
for name, description in rows:
    desc = (description or "").strip()
    if not desc:
        desc = "_No description_"
    elif len(desc) > 300:
        desc = desc[:297] + "..."
    lines.append(f"*{name}*\n{desc}\n")

print("\n".join(lines).strip())
