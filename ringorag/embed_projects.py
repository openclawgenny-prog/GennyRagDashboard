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
    Build text for embedding — description only.

    Stakeholder names are excluded: they're too ambiguous (a CEO touches everything).
    Domain signals are handled separately as a deterministic fast-path, not via embedding.
    Only the semantic content of the project description drives cosine similarity.
    """
    return description or name


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--force", action="store_true",
                        help="Re-embed all projects, not just those with NULL embeddings")
    args = parser.parse_args()

    conn = psycopg2.connect(**PG)
    cur = conn.cursor()

    if args.force:
        cur.execute("SELECT id, name, description FROM ringorag.rag_projects ORDER BY id")
    else:
        cur.execute("""
            SELECT id, name, description FROM ringorag.rag_projects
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
            "UPDATE ringorag.rag_projects SET description_embedding = %s WHERE id = %s",
            (emb, pid)
        )
        print(f"    ✓ {len(emb)} dims")

    conn.commit()
    conn.close()
    print("Done.")


if __name__ == "__main__":
    main()
