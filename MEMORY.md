# MEMORY.md — Long-term Memory

## User
- **Name:** Andrei (MrGreen / mrGreenCat)
- **Telegram:** @mrGreenCat, chat_id: 191406357
- **Timezone:** Europe/Amsterdam (GMT+1)
- **Location:** Den Haag, Netherlands

## Docker Access Rule — IMPORTANT
- **Never use `docker` CLI or Docker socket directly** — agents do not have access to the system Docker daemon
- **Always use Portainer API** for all container/stack operations
- Portainer: http://127.0.0.1:9000, API Key: ptr_KIihZqMjydnFofN4j/ypFBa8di1xT9JnXiL4gkQy0R4=, Endpoint ID: 3
- Stack deploy: `POST /api/stacks/create/standalone/string`
- Stack list: `GET /api/stacks`
- Container list: `GET /api/endpoints/3/docker/containers/json`
- Container restart: `POST /api/endpoints/3/docker/containers/{id}/restart`
- This applies to main agent AND all subagents (coder, tester, sysadmin, PM, etc.)


- **Host:** andrei-Venus-series (192.168.178.53), Linux 6.17
- **Portainer:** http://127.0.0.1:9000, API Key: ptr_KIihZqMjydnFofN4j/ypFBa8di1xT9JnXiL4gkQy0R4=, Endpoint ID: 3
- **Gateway:** http://127.0.0.1:18789, token: `1b35d827c072c228392b8d9155a06e9ce95bd3e8069ef285d9135441731ef9f9`
- **Hooks token:** same as gateway token (reconfigured 2026-03-11); hooks enabled at `/hooks`, allowedAgents: ringorag/main
- **Ollama:** running on bridge network (172.17.0.2:11434), models: all-minilm:latest (embeddings), qwen3:8b (chat/coding)
- **Postgres/pgvector:** container postgres-pgvector-db-1, network: postgres-pgvector_default, db: vectordb, user: andrei
- **Embedding model:** `nomic-embed-text:latest` (768-dim) — `all-minilm` is NOT installed. All vector columns must be 768-dim. `ringorag.stakeholders.name_embedding` was fixed from 384→768 on 2026-03-09.
- **Haystack:** stack ID=50, image deepset/haystack:base-v2.12.1, port 8000, pipeline at haystack_app volume, connects to postgres + ollama
- **AgentMail:** inbox openclawgenny@agentmail.to (Genny), API key in ~/.openclaw/workspace/.env
- **Telegram bot:** token 8156733398:AAFe9biccx6Ye_ZskwC4q3RZ4tVokJVINIU, bot @OC_Genny_bot

## Skills installed
- agent-browser (0.16.3) — headless Chromium, ~/.openclaw/skills/agent-browser/
- agentmail (0.2.23) — email send/receive, ~/.openclaw/skills/agentmail/

## Delegation Architecture (IMPORTANT)
- **"Fix with team" / any coding task** → spawn `project-manager` first (agentId: "project-manager")
- PM orchestrates: Architect (opt) → coding-engineer → tester-debugger → iterate → lead-developer on escalation
- **Main agent must NEVER bypass PM and go directly to coding-engineer**
- Skill: `~/.openclaw/workspace/skills/project-manager/SKILL.md` — read it before acting as PM
- Decided: 2026-03-05 based on user feedback that PM was not being used

## Behaviors & Preferences
### Knowledge & Improvement Tips
- Andrei enjoys learning — share short, interesting knowledge tips from time to time (tech, tools, concepts)
- When reviewing code, configs, or system design: proactively flag anything that could be more efficient or better designed — with a short "why it's better" explanation
- Keep tips concise and actionable; don't flood, just surface when relevant


### Morning Greeting (first message of the day)
- **Skill:** `morning-greeting` at `~/.openclaw/workspace/skills/morning-greeting/`
- **Trigger:** First message of the day after 05:30 local time, when `memory/heartbeat-state.json` → `morning_greeting_date` ≠ today
- **Action:** Spawn a subagent using the morning-greeting skill; it collects weather, news, tips, and Word of the Day, then delivers the full briefing
- Full briefing spec is in the skill's SKILL.md — do not duplicate it here

## To Watch / Learn
- **OpenClaw Full Course (TechWithTim)** — YouTube, covers setup, skills, voice, memory. Search "OpenClaw Full Course TechWithTim". (noted 2026-03-09)
- **Enable OpenClaw auth** — currently off by default; go through auth setup once to secure the instance. (noted 2026-03-09)

## Infrastructure Notes
- Andrei has a sauna with pipes that can freeze — warn if temps drop below ~2°C
- **Disk usage:** Check dynamically with `df -h /` — warn Andrei if usage exceeds 85%

## Agent Implementation Best Practices

### Pattern: Deterministic Python Scripts for Agent Actions (learned 2026-03-11)

When building agents that perform structured operations (email processing, DB lookups, permission checks, ingestion, classification), **never have the LLM implement the logic inline**. Instead:

1. **Offload all deterministic steps to Python scripts** — DB queries, API calls, file ops, permission checks, email parsing, classification, embedding. Scripts are fast, testable, and don't burn LLM tokens.
2. **LLM orchestrates, scripts execute** — the agent reads JSON output and decides what to do next. It never guesses DB content from memory or context.
3. **Scripts return structured JSON** — agent branches on `allowed`, `found`, `error` fields. No ambiguity, no hallucination.
4. **LLM only for reasoning steps** — natural language understanding, ambiguity resolution, drafting replies, synthesizing summaries. Everything with a deterministic answer → script.
5. **Real-world example (Ringorag):**
   - `check_permission.py` → is this sender allowed?
   - `classify_project.py` → which project does this belong to?
   - `extract_action_points.py` → what tasks/events are in this text?
   - `resolve_contact.py` → what's this person's email?
   - LLM reads outputs and decides next action, writes replies, handles ambiguity

**Key insight from bug chain (2026-03-11):** Two bugs in `email_poller.py` were both cases where deterministic logic (stakeholder lookup, URL construction) was done ad-hoc inline instead of through a validated script — causing silent failures. Scripts with clear contracts prevent this class of bug entirely.

**Rule of thumb:** If you can write a unit test for it, it belongs in a script, not in the LLM prompt.

