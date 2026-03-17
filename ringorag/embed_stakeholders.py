"""
embed_stakeholders.py — Backfill name_embedding for all stakeholders missing it.

Usage:
    python3 embed_stakeholders.py
"""

import psycopg2
from config import cfg
from utils import embed_text


def main():
    conn = psycopg2.connect(**cfg.pg_connect)
    embedded = 0
    skipped = 0

    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id, name, job_title FROM ringorag.stakeholders ORDER BY id"
            )
            rows = cur.fetchall()

        for (sid, name, role) in rows:
            # Check if already has embedding
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT name_embedding IS NOT NULL FROM ringorag.stakeholders WHERE id = %s",
                    (sid,)
                )
                has_emb = cur.fetchone()[0]

            if has_emb:
                skipped += 1
                continue

            text = name  # embed name only; job_title is context, not part of identity
            vec = embed_text(cfg, text)
            if vec is None:
                print(f"  FAILED (no embedding returned): {name}")
                continue

            with conn.cursor() as cur:
                cur.execute(
                    "UPDATE ringorag.stakeholders SET name_embedding = %s::vector WHERE id = %s",
                    (str(vec), sid)
                )
            conn.commit()
            print(f"Embedded: {name}")
            embedded += 1

    finally:
        conn.close()

    print(f"\nDone: {embedded} embedded, {skipped} skipped (already had embedding)")


if __name__ == "__main__":
    main()
