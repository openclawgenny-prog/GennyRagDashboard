"""
utils.py — Shared utilities for Ringorag scripts.
- retry helper for HTTP calls
- embed_text: get embedding from Ollama
- haystack_index_doc: index document in Haystack
- cosine_similarity: pure Python cosine sim
"""

import time
import hashlib
import json
import requests
import logging

logger = logging.getLogger(__name__)


def retry(fn, attempts=3, backoff=1.5, on_fail=None):
    """
    Call fn() up to `attempts` times with exponential backoff.
    If all attempts fail and on_fail is provided, return on_fail.
    Otherwise re-raise the last exception.
    """
    last_exc = None
    delay = 1.0
    for i in range(attempts):
        try:
            return fn()
        except Exception as e:
            last_exc = e
            if i < attempts - 1:
                logger.warning(f"Attempt {i+1}/{attempts} failed: {e}. Retrying in {delay:.1f}s...")
                time.sleep(delay)
                delay *= backoff
    if on_fail is not None:
        logger.error(f"All {attempts} attempts failed: {last_exc}. Returning fallback value.")
        return on_fail
    raise last_exc


def embed_text(cfg, text: str):
    """
    Embed text via Ollama. Returns list of floats or None on failure.
    On Ollama failure, returns None (caller stores NULL, flags for re-embed).
    """
    def _call():
        resp = requests.post(
            cfg.ollama_embed,
            json={"model": getattr(cfg, "ollama_embed_model", cfg.ollama_model), "prompt": text},
            timeout=30,
        )
        resp.raise_for_status()
        return resp.json()["embedding"]

    result = retry(_call, attempts=3, backoff=1.5, on_fail=None)
    if result is None:
        logger.warning("Ollama embedding failed after all retries — returning None.")
    return result


def haystack_index_doc(cfg, content: str, meta: dict) -> str:
    """
    Index a document in Haystack. Returns haystack_doc_id.
    Raises on failure (caller falls back to Postgres-only).
    """
    import uuid as _uuid
    doc_id = meta.get("haystack_doc_id") or str(_uuid.uuid4())
    meta = {**meta, "haystack_doc_id": doc_id}

    def _call():
        resp = requests.post(
            cfg.haystack_index,
            json={"documents": [{"content": content, "meta": meta}]},
            headers=cfg.haystack_headers,
            timeout=30,
        )
        resp.raise_for_status()
        return doc_id

    return retry(_call, attempts=3, backoff=1.5)


def haystack_search(cfg, query: str, top_k: int = 5) -> list:
    """
    Search Haystack. Raises with clear message on failure.
    """
    def _call():
        resp = requests.post(
            cfg.haystack_search,
            json={"query": query, "top_k": top_k},
            headers=cfg.haystack_headers,
            timeout=30,
        )
        resp.raise_for_status()
        return resp.json().get("results", resp.json().get("documents", []))

    try:
        return retry(_call, attempts=3, backoff=1.5)
    except Exception as e:
        raise RuntimeError(f"Haystack search failed: {e}") from e


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def cosine_similarity(a: list, b: list) -> float:
    """Pure Python cosine similarity between two equal-length float lists."""
    if not a or not b:
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    norm_a = sum(x * x for x in a) ** 0.5
    norm_b = sum(x * x for x in b) ** 0.5
    if norm_a == 0 or norm_b == 0:
        return 0.0
    return dot / (norm_a * norm_b)
