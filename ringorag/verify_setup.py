#!/usr/bin/env python3
"""
verify_setup.py — Ringorag startup health check.

Usage:
    python3 verify_setup.py

Prints OK/WARN/FAIL for each check. Exit 0 if no FAILs, exit 1 if any FAIL.
"""

import sys
import requests

sys.path.insert(0, '/home/andrei/.openclaw/workspace/ringorag')
from config import cfg

EXPECTED_TABLES = [
    "tasks", "events", "stakeholders", "stakeholder_projects",
    "stakeholder_identities", "source_files", "source_file_projects",
    "embeddings_log", "pending_classification", "permissions",
    "stakeholder_permissions",
]

has_fail = False


def report(name, status, detail=""):
    global has_fail
    icon = {"OK": "✅", "WARN": "⚠️", "FAIL": "❌"}[status]
    suffix = f" — {detail}" if detail else ""
    print(f"[{name}] {icon} {status}{suffix}")
    if status == "FAIL":
        has_fail = True


def check_postgres():
    try:
        import psycopg2
        conn = psycopg2.connect(**cfg.pg_connect)

        # 1. Schema exists
        with conn.cursor() as cur:
            cur.execute(
                "SELECT schema_name FROM information_schema.schemata WHERE schema_name = 'ringorag'"
            )
            row = cur.fetchone()
        if row:
            report("Postgres-Schema", "OK", "ringorag schema exists")
        else:
            report("Postgres-Schema", "FAIL", "ringorag schema NOT found — run schema.sql first")
            conn.close()
            return

        # 2. Tables exist
        with conn.cursor() as cur:
            cur.execute(
                "SELECT table_name FROM information_schema.tables "
                "WHERE table_schema = 'ringorag'"
            )
            existing = {r[0] for r in cur.fetchall()}

        missing = [t for t in EXPECTED_TABLES if t not in existing]
        if not missing:
            report("Postgres-Tables", "OK", f"all {len(EXPECTED_TABLES)} tables present")
        else:
            for t in missing:
                report("Postgres-Tables", "WARN", f"table '{t}' missing")

        # 3. ToBeClassified project
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id FROM ringorag.rag_projects WHERE name = 'ToBeClassified' LIMIT 1"
            )
            row = cur.fetchone()
        if row:
            report("Postgres-ToBeClassified", "OK", f"project id={row[0]}")
        else:
            report(
                "Postgres-ToBeClassified", "WARN",
                "⚠️ ToBeClassified project not found — create it in the RAG Dashboard"
            )

        conn.close()

    except Exception as e:
        report("Postgres-Schema", "FAIL", str(e))


def check_haystack():
    try:
        resp = requests.get(cfg.haystack_health, headers=cfg.haystack_headers, timeout=5)
        if resp.status_code == 200:
            report("Haystack", "OK", f"HTTP {resp.status_code}")
        else:
            report("Haystack", "FAIL", f"HTTP {resp.status_code}: {resp.text[:100]}")
    except Exception as e:
        report("Haystack", "FAIL", str(e))


def check_ollama():
    try:
        resp = requests.post(
            cfg.ollama_embed,
            json={"model": cfg.ollama_model, "prompt": "test"},
            timeout=10,
        )
        resp.raise_for_status()
        data = resp.json()
        emb = data.get("embedding", [])
        if len(emb) == cfg.ollama_dim:
            report("Ollama", "OK", f"embedding dim={len(emb)}")
        else:
            report("Ollama", "FAIL", f"expected dim={cfg.ollama_dim}, got {len(emb)}")
    except Exception as e:
        report("Ollama", "FAIL", str(e))


if __name__ == "__main__":
    print("=== Ringorag Setup Verification ===\n")
    check_postgres()
    check_haystack()
    check_ollama()
    print()
    if has_fail:
        print("❌ One or more checks FAILED — review above before running scripts.")
        sys.exit(1)
    else:
        print("✅ All checks passed (OK or WARN). Ready to run.")
        sys.exit(0)
