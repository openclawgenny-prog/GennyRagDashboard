#!/usr/bin/env python3
"""
embed_projects.py — Re-embed all rag_projects with NULL or stale description_embedding.
Run after adding/updating a project description.
"""
import sys, psycopg2
sys.path.insert(0, '/home/andrei/.openclaw/workspace/ringorag')
from config import cfg
from utils import embed_text

PG = dict(host="127.0.0.1", port=5432, dbname="vectordb", user="andrei",
          password="PostgressGreenCat1!")

conn = psycopg2.connect(**PG)
cur = conn.cursor()

cur.execute("""
    SELECT id, name, description FROM public.rag_projects
    WHERE description IS NOT NULL AND description != ''
      AND description_embedding IS NULL
""")
rows = cur.fetchall()

if not rows:
    print("All projects already have embeddings.")
else:
    for pid, name, desc in rows:
        emb = embed_text(cfg, desc)
        if not emb:
            print(f"SKIP {name!r}: embedding returned empty")
            continue
        emb_str = '[' + ','.join(str(x) for x in emb) + ']'
        cur.execute(
            "UPDATE public.rag_projects SET description_embedding = %s::vector WHERE id = %s",
            (emb_str, pid)
        )
        print(f"✅ {name!r}: embedded ({len(emb)} dims)")
    conn.commit()

conn.close()
print("Done.")
