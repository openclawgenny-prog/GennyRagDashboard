#!/usr/bin/env bash
# config.sh — Ringorag configuration loader
# Usage: source ./config.sh
# After sourcing, all RINGORAG_* variables are available in the shell.
# Python scripts can call: python3 -c "exec(open('config.py').read())"

set -a  # auto-export all variables

CREDENTIALS_FILE="$(dirname "${BASH_SOURCE[0]}")/credentials.env"

if [[ ! -f "$CREDENTIALS_FILE" ]]; then
  echo "ERROR: credentials.env not found at $CREDENTIALS_FILE" >&2
  exit 1
fi

# shellcheck source=credentials.env
source "$CREDENTIALS_FILE"

set +a

# Derived convenience variables (built from credentials, not hardcoded)
export RINGORAG_PG_DSN="postgresql://${RINGORAG_PG_USER}:${RINGORAG_PG_PASSWORD}@${RINGORAG_PG_HOST}:${RINGORAG_PG_PORT}/${RINGORAG_PG_DB}"
export RINGORAG_HAYSTACK_INDEX="${RINGORAG_HAYSTACK_URL}${RINGORAG_HAYSTACK_INDEX_PATH}"
export RINGORAG_HAYSTACK_SEARCH="${RINGORAG_HAYSTACK_URL}${RINGORAG_HAYSTACK_SEARCH_PATH}"
export RINGORAG_HAYSTACK_HEALTH="${RINGORAG_HAYSTACK_URL}${RINGORAG_HAYSTACK_HEALTH_PATH}"
export RINGORAG_OLLAMA_EMBED="${RINGORAG_OLLAMA_URL}${RINGORAG_OLLAMA_EMBED_PATH}"

# Optional: print loaded config (pass --verbose to see it)
if [[ "$1" == "--verbose" ]]; then
  echo "Ringorag config loaded:"
  echo "  PG:       ${RINGORAG_PG_HOST}:${RINGORAG_PG_PORT}/${RINGORAG_PG_DB} (schema: ${RINGORAG_PG_SCHEMA})"
  echo "  Haystack: ${RINGORAG_HAYSTACK_URL}"
  echo "  Ollama:   ${RINGORAG_OLLAMA_URL} model=${RINGORAG_OLLAMA_MODEL}"
  echo "  RAG group: ${RINGORAG_RAG_GROUP}"
fi
