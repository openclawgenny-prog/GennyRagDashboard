---
name: docker-orchestrator
description: Build Docker images locally and deploy to Portainer as a managed stack. Also supports pushing to GHCR and deploying from there. Use when you need to: (1) build images from local Dockerfiles, (2) deploy as a Portainer stack, (3) optionally push to GHCR first.
---

# docker-orchestrator

This skill automates building Docker images and deploying them to Portainer.

---

## ✅ PREFERRED: Local Build → Portainer Deploy (no registry needed)

This is the simplest approach when Portainer runs on the same host as the Docker daemon.

### Why it works
Portainer shares the host Docker daemon. Images built locally are immediately available to Portainer stacks — no push to any registry needed.

### Constraints
- User `andrei` is NOT in the docker group — use **`elevated: true`** in exec calls for all `docker` commands
- Never use `docker` CLI without elevated exec
- Never use Docker socket directly — use Portainer API for all container/stack management operations

### Step 1: Build images (elevated exec required)
```bash
# Build backend
docker build -t my-service-backend:latest /path/to/backend

# Build frontend
docker build -t my-service-frontend:latest /path/to/frontend
```

### Step 2: Prepare docker-compose.yml (image refs, no build contexts)
```yaml
version: '3.8'
services:
  backend:
    image: my-service-backend:latest   # local image, no build:
    ports:
      - "4000:4000"
    ...
  frontend:
    image: my-service-frontend:latest  # local image, no build:
    ports:
      - "3000:80"
    ...
```

**Key:** Remove all `build:` sections. Portainer cannot resolve local filesystem paths in `build:` contexts.

### Step 3: Deploy stack via Portainer API
```bash
COMPOSE_CONTENT=$(cat docker-compose.yml)

curl -s -X POST "http://127.0.0.1:9000/api/stacks/create/standalone/string" \
  -H "X-API-Key: ptr_KIihZqMjydnFofN4j/ypFBa8di1xT9JnXiL4gkQy0R4=" \
  -H "Content-Type: application/json" \
  -d "{
    \"name\": \"my-stack\",
    \"stackFileContent\": $(echo "$COMPOSE_CONTENT" | python3 -c 'import sys,json; print(json.dumps(sys.stdin.read()))'),
    \"endpointId\": 3
  }"
```

### Step 4: Update existing stack (redeploy)
```bash
# Get stack ID first
STACK_ID=$(curl -s "http://127.0.0.1:9000/api/stacks" \
  -H "X-API-Key: ptr_KIihZqMjydnFofN4j/ypFBa8di1xT9JnXiL4gkQy0R4=" | \
  python3 -c "import sys,json; [print(s['Id']) for s in json.load(sys.stdin) if s['Name']=='my-stack']")

# Update
curl -s -X PUT "http://127.0.0.1:9000/api/stacks/${STACK_ID}?endpointId=3" \
  -H "X-API-Key: ptr_KIihZqMjydnFofN4j/ypFBa8di1xT9JnXiL4gkQy0R4=" \
  -H "Content-Type: application/json" \
  -d "{\"stackFileContent\": $(cat docker-compose.yml | python3 -c 'import sys,json; print(json.dumps(sys.stdin.read()))'), \"prune\": true}"
```

### Step 5: Verify containers healthy
```bash
curl -s "http://127.0.0.1:9000/api/endpoints/3/docker/containers/json" \
  -H "X-API-Key: ptr_KIihZqMjydnFofN4j/ypFBa8di1xT9JnXiL4gkQy0R4=" | \
  python3 -c "
import sys,json
for c in json.load(sys.stdin):
    name = ' '.join(c.get('Names',[]))
    print(name, '|', c['State'], '|', c['Status'])
"
```

### Known gotchas
- **nginx healthcheck**: `wget -qO- http://localhost:80` may fail on Alpine nginx (IPv6 bind issue). Use `wget -qO- http://127.0.0.1:80` instead.
- **DB init.sql**: If your compose mounts `./backend/db/init.sql`, the path is relative to where Portainer resolves it — may fail. Embed SQL in image or use an absolute host path.
- **Stop local processes** before deploying: check `ss -tlnp | grep ':4000\|:3000'` and kill any local node/serve processes using those ports first.
- **Portainer stack create endpoint**: use `/api/stacks/create/standalone/string` (not `/api/stacks?method=string` — that returns 405 on this version).

---

## Alternative: Build → Push to GHCR → Deploy

Use this when you need images available across multiple hosts or want CI/CD pipelines.

### GHCR credentials
- org: `openclawgenny-prog`
- credentials: check `~/.openclaw/workspace/.env` or OpenClaw credential registry

```bash
# Login
echo "$GHCR_PAT" | docker login ghcr.io -u openclawgenny-prog --password-stdin

# Build and push
docker build -t ghcr.io/openclawgenny-prog/my-service-backend:latest ./backend
docker push ghcr.io/openclawgenny-prog/my-service-backend:latest
```

Then use `image: ghcr.io/openclawgenny-prog/my-service-backend:latest` in compose.

---

## Infrastructure Reference (this host)
- **Portainer:** http://127.0.0.1:9000
- **API Key:** ptr_KIihZqMjydnFofN4j/ypFBa8di1xT9JnXiL4gkQy0R4=
- **Endpoint ID:** 3
- **Docker access:** elevated exec only (`elevated: true`)
