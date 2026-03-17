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
    haystack_url      = _env["RINGORAG_HAYSTACK_URL"]
    haystack_api_key  = _env.get("RINGORAG_HAYSTACK_API_KEY", "")
    _haystack_index_path  = _env["RINGORAG_HAYSTACK_INDEX_PATH"]
    _haystack_search_path = _env["RINGORAG_HAYSTACK_SEARCH_PATH"]
    _haystack_health_path = _env["RINGORAG_HAYSTACK_HEALTH_PATH"]

    @property
    def haystack_index(self):
        return self.haystack_url + self._haystack_index_path

    @property
    def haystack_search(self):
        return self.haystack_url + self._haystack_search_path

    @property
    def haystack_health(self):
        return self.haystack_url + self._haystack_health_path

    @property
    def haystack_headers(self):
        return {"X-API-Key": self.haystack_api_key} if self.haystack_api_key else {}

    # Ollama
    ollama_url        = _env["RINGORAG_OLLAMA_URL"]
    ollama_model      = _env["RINGORAG_OLLAMA_MODEL"]
    ollama_embed_model = _env.get("RINGORAG_OLLAMA_EMBED_MODEL", _env["RINGORAG_OLLAMA_MODEL"])
    ollama_dim        = int(_env["RINGORAG_OLLAMA_EMBED_DIM"])
    _ollama_embed_path = _env["RINGORAG_OLLAMA_EMBED_PATH"]

    @property
    def ollama_embed(self):
        return self.ollama_url + self._ollama_embed_path

    # Portainer
    portainer_url    = _env["RINGORAG_PORTAINER_URL"]
    portainer_key    = _env["RINGORAG_PORTAINER_API_KEY"]
    portainer_ep     = _env["RINGORAG_PORTAINER_ENDPOINT_ID"]

    # RAG
    rag_group        = _env["RINGORAG_RAG_GROUP"]
    classify_threshold = float(_env["RINGORAG_CLASSIFY_THRESHOLD"])
    identity_confidence_threshold = float(_env.get("RINGORAG_IDENTITY_CONFIDENCE_THRESHOLD", "0.7"))

    # LLM
    llm_model = _env.get("RINGORAG_LLM_MODEL", "github-copilot/gemini-3-flash-preview")

    # Agent
    plan_dir         = _env["RINGORAG_PLAN_DIR"]
    workspace        = _env["RINGORAG_WORKSPACE"]
    lookahead_days   = int(_env["RINGORAG_LOOKAHEAD_DAYS"])

    def __repr__(self):
        return (
            f"RingoragConfig("
            f"pg_host={self.pg_host!r}, pg_db={self.pg_db!r}, pg_user={self.pg_user!r}, "
            f"pg_password='***', "
            f"haystack_url={self.haystack_url!r}, "
            f"ollama_url={self.ollama_url!r}, "
            f"rag_group={self.rag_group!r})"
        )

    def __str__(self):
        return self.__repr__()


cfg = RingoragConfig()
