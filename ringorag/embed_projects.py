#!/usr/bin/env python3
"""
Re-embed all rag_projects using nomic-embed-text.
Enriches the embedding text with linked stakeholder names/emails
so that classification improves when email headers contain known contacts.

Run after:
  - Adding/updating a project description
  - Linking new stakeholders to a project via stakeholder_projects
  - Changing the embed model

Usage: python3 embed_projects.py [--force]
"""
import sys, argparse
import psycopg2

sys.path.insert(0, '/home/andrei/.openclaw/workspace/ringorag')
from config import cfg
from utils import embed_text

PG = dict(host="127.0.0.1", port=5432, dbname="vectordb",
          user="andrei", password="PostgressGreenCat1!")


def build_project_embed_text(cur, project_id: int, name: str, description: str) -> str:
    """
    Build enriched text for embedding:
      <description>
      Stakeholders: Name1 (email1), Name2 (email2), ...

    Only includes stakeholders with strong relationships (owner/lead/member)
    who are linked to exactly ONE project — cross-project people (e.g. CEO)
    are excluded because they add noise, not signal.
    """
    lines = [description or name]

    cur.execute("""
        SELECT s.name, s.email, s.organization
        FROM ringorag.stakeholder_projects sp
        JOIN ringorag.stakeholders s ON s.id = sp.stakeholder_id
        -- Only strong relationships
        WHERE sp.project_id = %s
          AND sp.relationship IN ('owner', 'lead', 'member')
          -- Only people exclusive to this project (linked to exactly 1 project)
          AND (
              SELECT COUNT(*) FROM ringorag.stakeholder_projects sp2
              WHERE sp2.stakeholder_id = sp.stakeholder_id
                AND sp2.relationship IN ('owner', 'lead', 'member')
          ) = 1
        ORDER BY s.name
    """, (project_id,))
    stakeholders = cur.fetchall()

    if stakeholders:
        parts = []
        for sname, semail, sorg in stakeholders:
            entry = sname or ""
            if semail:
                entry += f" ({semail})"
            if sorg:
                entry += f" — {sorg}"
            parts.append(entry)
        lines.append("Stakeholders: " + ", ".join(parts))

    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--force", action="store_true",
                        help="Re-embed all projects, not just those with NULL embeddings")
    args = parser.parse_args()

    conn = psycopg2.connect(**PG)
    cur = conn.cursor()

    if args.force:
        cur.execute("SELECT id, name, description FROM public.rag_projects ORDER BY id")
    else:
        cur.execute("""
            SELECT id, name, description FROM public.rag_projects
            WHERE description_embedding IS NULL
              AND description IS NOT NULL AND description != ''
            ORDER BY id
        """)

    rows = cur.fetchall()
    if not rows:
        print("All projects already have embeddings (use --force to re-embed all).")
        conn.close()
        return

    print(f"Embedding {len(rows)} projects with {cfg.ollama_embed_model} (dim={cfg.ollama_dim})")
    for pid, name, desc in rows:
        embed_text_content = build_project_embed_text(cur, pid, name, desc or "")
        print(f"  [{pid}] {name}")
        print(f"    embed text: {embed_text_content[:120].replace(chr(10), ' ')!r}")
        emb = embed_text(cfg, embed_text_content)
        if emb is None:
            print(f"    ✗ embedding failed (Ollama unavailable)")
            continue
        cur.execute(
            "UPDATE public.rag_projects SET description_embedding = %s WHERE id = %s",
            (emb, pid)
        )
        print(f"    ✓ {len(emb)} dims")

    conn.commit()
    conn.close()
    print("Done.")


if __name__ == "__main__":
    main()
