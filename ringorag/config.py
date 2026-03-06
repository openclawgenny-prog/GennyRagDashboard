"""
config.py — Ringorag configuration loader for Python scripts.
Usage:
    from config import cfg
    conn = psycopg2.connect(**cfg.pg_connect)
    requests.post(cfg.haystack_index, json={...})
"""

import os
from pathlib import Path
from dotenv import dotenv_values

_HERE = Path(__file__).parent
_CREDS = _HERE / "credentials.env"

if not _CREDS.exists():
    raise FileNotFoundError(f"credentials.env not found at {_CREDS}")

_env = dotenv_values(_CREDS)

class RingoragConfig:
    # Postgres
    pg_host     = _env["RINGORAG_PG_HOST"]
    pg_port     = int(_env["RINGORAG_PG_PORT"])
    pg_db       = _env["RINGORAG_PG_DB"]
    pg_user     = _env["RINGORAG_PG_USER"]
    pg_password = _env["RINGORAG_PG_PASSWORD"]
    pg_schema   = _env["RINGORAG_PG_SCHEMA"]

    @property
    def pg_connect(self):
        return dict(host=self.pg_host, port=self.pg_port, dbname=self.pg_db,
                    user=self.pg_user, password=self.pg_password)

    @property
    def pg_dsn(self):
        return (f"postgresql://{self.pg_user}:{self.pg_password}"
                f"@{self.pg_host}:{self.pg_port}/{self.pg_db}")

    # Haystack
    haystack_url     = _env["RINGORAG_HAYSTACK_URL"]
    haystack_index   = _env["RINGORAG_HAYSTACK_URL"] + _env["RINGORAG_HAYSTACK_INDEX_PATH"]
    haystack_search  = _env["RINGORAG_HAYSTACK_URL"] + _env["RINGORAG_HAYSTACK_SEARCH_PATH"]
    haystack_health  = _env["RINGORAG_HAYSTACK_URL"] + _env["RINGORAG_HAYSTACK_HEALTH_PATH"]
    haystack_api_key = _env.get("RINGORAG_HAYSTACK_API_KEY", "")

    @property
    def haystack_headers(self):
        return {"X-API-Key": self.haystack_api_key} if self.haystack_api_key else {}

    # Ollama
    ollama_url       = _env["RINGORAG_OLLAMA_URL"]
    ollama_embed     = _env["RINGORAG_OLLAMA_URL"] + _env["RINGORAG_OLLAMA_EMBED_PATH"]
    ollama_model     = _env["RINGORAG_OLLAMA_MODEL"]
    ollama_dim       = int(_env["RINGORAG_OLLAMA_EMBED_DIM"])

    # Portainer
    portainer_url    = _env["RINGORAG_PORTAINER_URL"]
    portainer_key    = _env["RINGORAG_PORTAINER_API_KEY"]
    portainer_ep     = _env["RINGORAG_PORTAINER_ENDPOINT_ID"]

    # RAG
    rag_group        = _env["RINGORAG_RAG_GROUP"]
    classify_threshold = float(_env["RINGORAG_CLASSIFY_THRESHOLD"])

    # Agent
    plan_dir         = _env["RINGORAG_PLAN_DIR"]
    workspace        = _env["RINGORAG_WORKSPACE"]
    lookahead_days   = int(_env["RINGORAG_LOOKAHEAD_DAYS"])


cfg = RingoragConfig()
