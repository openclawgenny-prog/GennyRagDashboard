#!/usr/bin/env python3
"""
resolve_contact.py — Authoritative stakeholder contact resolver for Ringorag.

Usage:
    python3 resolve_contact.py --name "Elo" [--preferred-channel email]

Returns JSON with the best contact details, ambiguity signal, or not-found.
"""

import argparse
import json
import sys

import math
import psycopg2
import requests

from config import cfg

CHANNEL_PRIORITY = ["email", "telegram", "phone", "slack", "discord"]


def embed_name(name: str) -> list[float]:
    resp = requests.post(
        cfg.ollama_embed,
        json={"model": "nomic-embed-text:latest", "prompt": name},
        timeout=30,
    )
    resp.raise_for_status()
    data = resp.json()
    # Ollama /api/embeddings returns {"embedding": [...]}
    if "embedding" in data:
        return data["embedding"]
    # Ollama /api/embed returns {"embeddings": [[...]]}
    if "embeddings" in data:
        return data["embeddings"][0]
    raise ValueError(f"Unexpected Ollama response: {list(data.keys())}")


def cosine_similarity(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    norm_a = math.sqrt(sum(x * x for x in a))
    norm_b = math.sqrt(sum(x * x for x in b))
    if norm_a == 0 or norm_b == 0:
        return 0.0
    return dot / (norm_a * norm_b)


def resolve(name: str, preferred_channel: str | None = None) -> dict:
    conn = psycopg2.connect(**cfg.pg_connect)
    try:
        schema = cfg.pg_schema

        # 1. Fast path: exact or ILIKE match (split on spaces for multi-word names)
        parts = [p.strip() for p in name.split() if p.strip()]
        with conn.cursor() as cur:
            # Match any part of the full name (first name, last name, etc.)
            conditions = " OR ".join(["name ILIKE %s"] * len(parts))
            cur.execute(
                f"SELECT id, name FROM {schema}.stakeholders WHERE {conditions} ORDER BY name",
                [f"%{p}%" for p in parts],
            )
            ilike_rows = cur.fetchall()

        if len(ilike_rows) == 1:
            top_id, top_name = ilike_rows[0]
            top_sim = 1.0
        elif len(ilike_rows) > 1:
            # Multiple text matches — use embedding to rank among them
            query_vec = embed_name(name)
            scored = []
            with conn.cursor() as cur:
                ids = [r[0] for r in ilike_rows]
                cur.execute(
                    f"SELECT id, name, name_embedding FROM {schema}.stakeholders "
                    f"WHERE id = ANY(%s) AND name_embedding IS NOT NULL",
                    (ids,),
                )
                emb_rows = cur.fetchall()
            emb_by_id = {}
            for sid, sname, emb in emb_rows:
                if isinstance(emb, str):
                    emb = json.loads(emb)
                emb_by_id[sid] = (sname, emb)
            for rid, rname in ilike_rows:
                if rid in emb_by_id:
                    sim = cosine_similarity(query_vec, emb_by_id[rid][1])
                else:
                    sim = 0.5  # no embedding — neutral score
                scored.append((sim, rid, rname))
            scored.sort(key=lambda x: x[0], reverse=True)
            top_sim, top_id, top_name = scored[0]
            # If top two are within 0.05 of each other, flag as ambiguous
            if len(scored) >= 2 and (scored[0][0] - scored[1][0]) < 0.05:
                candidates = [
                    {"id": s[1], "name": s[2], "similarity": round(s[0], 4)}
                    for s in scored[:5]
                ]
                return {"status": "ambiguous", "candidates": candidates}
        else:
            # No ILIKE match — fall back to pure embedding search across all stakeholders
            query_vec = embed_name(name)
            with conn.cursor() as cur:
                cur.execute(
                    f"SELECT id, name, name_embedding FROM {schema}.stakeholders "
                    f"WHERE name_embedding IS NOT NULL"
                )
                rows = cur.fetchall()
            if not rows:
                return {"status": "not_found", "message": f"No stakeholder matching '{name}'"}
            scored = []
            for sid, sname, emb in rows:
                if isinstance(emb, str):
                    emb = json.loads(emb)
                sim = cosine_similarity(query_vec, emb)
                scored.append((sim, sid, sname))
            scored.sort(key=lambda x: x[0], reverse=True)
            top_sim, top_id, top_name = scored[0]

            # Embedding-only matches need a higher confidence bar
            if top_sim < 0.75:
                return {"status": "not_found", "message": f"No stakeholder matching '{name}'"}
            if len(scored) >= 2 and (scored[0][0] - scored[1][0]) < 0.05:
                candidates = [
                    {"id": s[1], "name": s[2], "similarity": round(s[0], 4)}
                    for s in scored[:5] if s[0] >= 0.5
                ]
                return {"status": "ambiguous", "candidates": candidates}

        # 4. Found — load identities
        with conn.cursor() as cur:
            cur.execute(
                f"SELECT channel, identifier FROM {schema}.stakeholder_identities "
                f"WHERE stakeholder_id = %s",
                (top_id,),
            )
            identities = cur.fetchall()  # [(channel, identifier), ...]

    finally:
        conn.close()

    if not identities:
        return {
            "status": "ok",
            "stakeholder_id": top_id,
            "name": top_name,
            "similarity": round(top_sim, 4),
            "channel": None,
            "identifier": None,
            "needs_user_choice": False,
            "alternatives": [],
        }

    # 5. Preferred channel requested
    if preferred_channel:
        matches = [(ch, ident) for ch, ident in identities if ch == preferred_channel]
        if matches:
            best_ch, best_ident = matches[0]
            alts = [{"channel": ch, "identifier": i} for ch, i in matches[1:]]
            return {
                "status": "ok",
                "stakeholder_id": top_id,
                "name": top_name,
                "similarity": round(top_sim, 4),
                "channel": best_ch,
                "identifier": best_ident,
                "needs_user_choice": len(matches) > 1,
                "alternatives": alts,
            }
        # Fall back to best available (continue below)

    # 6. No preferred channel (or preferred not found) — use priority order
    # Group by channel
    by_channel: dict[str, list[str]] = {}
    for ch, ident in identities:
        by_channel.setdefault(ch, []).append(ident)

    # Find highest-priority channel that has at least one identity
    chosen_channel = None
    for pch in CHANNEL_PRIORITY:
        if pch in by_channel:
            chosen_channel = pch
            break
    if chosen_channel is None:
        # Use whatever first channel exists (non-priority)
        chosen_channel = next(iter(by_channel))

    channel_identifiers = by_channel[chosen_channel]
    needs_choice = len(channel_identifiers) > 1
    primary_ident = channel_identifiers[0]
    alts = [{"channel": chosen_channel, "identifier": i} for i in channel_identifiers[1:]]

    # Add all other channels as alternatives too
    for ch, idents in by_channel.items():
        if ch != chosen_channel:
            for i in idents:
                alts.append({"channel": ch, "identifier": i})

    return {
        "status": "ok",
        "stakeholder_id": top_id,
        "name": top_name,
        "similarity": round(top_sim, 4),
        "channel": chosen_channel,
        "identifier": primary_ident,
        "needs_user_choice": needs_choice,
        "alternatives": alts,
    }


def main():
    parser = argparse.ArgumentParser(
        description="Resolve a stakeholder's contact details from the Ringorag DB."
    )
    parser.add_argument("--name", required=True, help="Stakeholder name to look up")
    parser.add_argument(
        "--preferred-channel",
        default=None,
        help="Preferred contact channel (email, telegram, phone, slack, discord, ...)",
    )
    args = parser.parse_args()

    result = resolve(args.name, args.preferred_channel)
    print(json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
