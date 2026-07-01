#!/usr/bin/env bash
# One-command reproduction of the ContextForge "structured-only tool result" bug.
#
# Stands up stock mcp-contextforge-gateway==1.0.4 (SQLite, no Docker) + a tiny demo MCP server that returns
# {content: [], structuredContent: {...}} for a tool declaring an outputSchema, federates the demo, and calls
# it through the gateway's /mcp endpoint BEFORE and AFTER a one-line fix.
#
# Requires: uv (https://docs.astral.sh/uv) and Python 3.11-3.13. Run:  ./run.sh
set -euo pipefail
cd "$(dirname "$0")"
CF=1.0.4 MCP=1.27.2

echo "==> install mcp-contextforge-gateway==$CF (+ mcp client) into .venv"
[ -d .venv ] || uv venv --python 3.12 .venv >/dev/null 2>&1   # re-run safe (don't fail on an existing venv)
uv pip install --python .venv --quiet "mcp-contextforge-gateway==$CF" "mcp==$MCP" anyio

# Dev-only env: SQLite, allow the loopback demo server, skip prod-only first-login/telemetry guards.
# None of these affect the bug — it is purely the `if not result.content` guard in the gateway.
export DATABASE_URL="sqlite:///$PWD/mcp.db" \
  JWT_SECRET_KEY="repro-jwt-secret-key-at-least-32-bytes-long-0001" \
  AUTH_ENCRYPTION_SECRET="repro-auth-encryption-secret-32-bytes-min-000001" \
  JWT_ALGORITHM=HS256 EMAIL_AUTH_ENABLED=true \
  PLATFORM_ADMIN_EMAIL=admin@example.com PLATFORM_ADMIN_PASSWORD="Repro-Admin-123!" \
  HOST=127.0.0.1 PORT=4444 OTEL_ENABLE_OBSERVABILITY=false MCPGATEWAY_UI_ENABLED=false \
  AUTH_REQUIRED=false MCP_REQUIRE_AUTH=false SSRF_ALLOW_LOCALHOST=true \
  ADMIN_REQUIRE_PASSWORD_CHANGE_ON_BOOTSTRAP=false PASSWORD_CHANGE_ENFORCEMENT_ENABLED=false

.venv/bin/python patch.py revert >/dev/null   # idempotent: ensure stock code so BEFORE shows the bug
pkill -f "uvicorn mcpgateway.main:app" 2>/dev/null || true
pkill -f "demo_server.py" 2>/dev/null || true
rm -f mcp.db* ; sleep 1

GW="" DEMO=""
trap '[ -n "$GW" ] && kill $GW 2>/dev/null; [ -n "$DEMO" ] && kill $DEMO 2>/dev/null; true' EXIT
start_gateway() {
  .venv/bin/python -m uvicorn mcpgateway.main:app --host 127.0.0.1 --port 4444 >gateway.log 2>&1 & GW=$!
  for _ in $(seq 1 40); do curl -sf http://127.0.0.1:4444/health >/dev/null 2>&1 && return; sleep 1; done
  echo "gateway failed to start:"; tail -20 gateway.log; exit 1
}
mint_token() { .venv/bin/python -m mcpgateway.utils.create_jwt_token -u admin@example.com --admin -e 120 2>/dev/null | tail -1 | tr -d '[:space:]'; }

echo "==> start the demo MCP server + the gateway"
.venv/bin/python demo_server.py 9000 >demo.log 2>&1 & DEMO=$!
start_gateway

echo "==> federate the demo server into the gateway"
JWT=$(curl -s -X POST http://127.0.0.1:4444/auth/email/login -H 'Content-Type: application/json' \
  -d '{"email":"admin@example.com","password":"Repro-Admin-123!"}' \
  | .venv/bin/python -c 'import sys,json;print(json.load(sys.stdin)["access_token"])')
curl -s -X POST http://127.0.0.1:4444/gateways -H "Authorization: Bearer $JWT" -H 'Content-Type: application/json' \
  -d '{"name":"demo","url":"http://127.0.0.1:9000/","transport":"STREAMABLEHTTP","visibility":"public"}' >/dev/null
sleep 2

printf '\n================== BEFORE fix (stock v%s) ==================\n' "$CF"
GATEWAY_TOKEN=$(mint_token) .venv/bin/python mcp_call.py
echo "   ^ BUG: the real data (structuredContent) is discarded and replaced with a validation error."

printf '\n==> apply the one-line fix, restart the gateway\n'
.venv/bin/python patch.py apply
kill $GW 2>/dev/null || true; sleep 1; start_gateway

printf '\n================== AFTER fix ==================\n'
GATEWAY_TOKEN=$(mint_token) .venv/bin/python mcp_call.py
echo "   ^ FIXED: structuredContent (the real payload) is returned; isError is False."
printf '\nDone.\n'
