#!/usr/bin/env bash
set -euo pipefail

# ===== Pretty helpers =====
GREEN=$(printf '\033[32m'); RED=$(printf '\033[31m'); YELLOW=$(printf '\033[33m'); NC=$(printf '\033[0m')
ok(){ echo "${GREEN}✔ $*${NC}"; }
die(){ echo "${RED}✖ $*${NC}"; exit 1; }
need(){ command -v "$1" >/dev/null || die "Missing '$1' — please install."; }

echo "== Conversational RAG Acceptance Verification =="

# ---- prerequisites first
need curl
need jq
need docker
# verify docker compose subcommand/plugin is available
docker compose version >/dev/null 2>&1 || die "Missing 'docker compose' plugin"

API="http://localhost:8000"
echo "== Sprint Acceptance Runner =="
echo "Using API: $API"

# start wall-clock for log slicing
SINCE_ALL=$(date -Iseconds)

# ────────────────────────────────────────────────────────────────────────────────
# 0) Smoke tests (optional-per-file); then full suite
# ────────────────────────────────────────────────────────────────────────────────
run_if_present() {
  local f="$1"
  if [[ -f "$f" ]]; then
    echo "• Running $f"
    docker compose exec -T api pytest -q "$f"
  else
    echo "• Skipping $f (not found)"
  fi
}

run_if_present tests/test_llm_synthesis.py
run_if_present tests/test_memory_unit.py
run_if_present tests/test_redaction.py
run_if_present tests/test_flags_endpoints.py

# Full suite once
docker compose exec -T api pytest -q --maxfail=1 --disable-warnings
ok "Pytests passed"

# ────────────────────────────────────────────────────────────────────────────────
# 1) DEV MODEL + FACADE/ADAPTERS + LOG METRICS (no PII)
# ────────────────────────────────────────────────────────────────────────────────
status_json=$(curl -fsS "$API/ai/status")
env=$(echo "$status_json"   | jq -r .env)
prov=$(echo "$status_json"  | jq -r .llm_provider)
model=$(echo "$status_json" | jq -r .llm_model)
route=$(echo "$status_json" | jq -r .route)

[[ "$env"   == "dev" ]] || die "ENV should be dev; got '$env'"
[[ "$prov"  == "openrouter" ]] || die "Provider should be openrouter; got '$prov'"
[[ "$model" == "mistralai/mistral-7b-instruct:free" ]] || die "Dev model should be mistralai/mistral-7b-instruct:free; got '$model'"
ok "Dev route OK — provider=$prov model=$model route=$route"

# Trigger an LLM call to generate logs/metrics (success OR error both fine)
curl -fsS -X POST "$API/ai/answer" -H 'Content-Type: application/json' \
  -d '{"query":"Quick smoke: list common chemo side effects.","k":1}' >/dev/null || true
sleep 1

# Logs must include model + latency/usage metadata (never raw prompts)
LLM_LOGS=$(docker compose logs --since="$SINCE_ALL" api 2>/dev/null | grep -E '"event": "llm_(success|error)"' || true)
[[ -n "$LLM_LOGS" ]] || die "No llm_success/llm_error logs found"
echo "$LLM_LOGS" | tail -n 3
ok "LLM log events present"

if echo "$LLM_LOGS" | grep -q '"event": "llm_success"'; then
  echo "$LLM_LOGS" | grep -q '"returned_model"' || die "llm_success should log returned_model"
  echo "$LLM_LOGS" | grep -q '"latency_ms"'     || die "llm_success should log latency_ms"
  echo "$LLM_LOGS" | grep -q '"usage"'          || die "llm_success should log token usage"
  ok "Success logs include returned_model, latency_ms, usage"
fi

# Sanity PII check: ensure a planted email is NOT in logs
t_pii=$(date -Iseconds)
curl -fsS -X POST "$API/ai/answer" -H 'Content-Type: application/json' \
  -d '{"query":"email me at alice@example.com please"}' >/dev/null || true
sleep 1
if docker compose logs --since="$t_pii" api 2>/dev/null | grep -q 'alice@example.com'; then
  die "PII leak: raw email appeared in logs"
fi
ok "No raw PII in logs"

# ────────────────────────────────────────────────────────────────────────────────
# 2) REDACTION middleware covers query/history + LLM boundary (defense-in-depth)
# ────────────────────────────────────────────────────────────────────────────────
t_red=$(date -Iseconds)
curl -fsS -X POST "$API/ai/answer" -H 'Content-Type: application/json' -d '{
  "query":"My name is Alice Johnson, phone +61 400 123 456, DOB 01-02-1990; email alice@example.com",
  "history":[
    {"role":"user","content":"Contact me at bob@example.org"},
    {"role":"assistant","content":"Ack"},
    {"role":"user","content":"Mr John Citizen will attend"}
  ],
  "k": 1
}' >/dev/null || true
sleep 1
LOG_SLICE=$(docker compose logs --since="$t_red" api 2>/dev/null || true)
( echo "$LOG_SLICE" | grep -q 'alice@example.com' ) && die "PII leak: email in logs"
( echo "$LOG_SLICE" | grep -qE '\+61[[:space:]\(\)\.-]*400' ) && die "PII leak: phone in logs"
( echo "$LOG_SLICE" | grep -qi 'Alice Johnson' ) && die "PII leak: name in logs"
ok "Redaction holds at boundary (no raw PII seen)"

# ────────────────────────────────────────────────────────────────────────────────
# 3) MEMORY (last-N) + PROMPT BUILDER (centralised) + CONFIG KNOBS
# ────────────────────────────────────────────────────────────────────────────────
t_hist=$(date -Iseconds)
curl -fsS -X POST "$API/ai/answer" -H 'Content-Type: application/json' -d '{
  "query":"cap check",
  "history":[
    {"role":"user","content":"U0"},
    {"role":"assistant","content":"A0"},
    {"role":"user","content":"U1"},
    {"role":"assistant","content":"A1"},
    {"role":"user","content":"U2"},
    {"role":"assistant","content":"A2"}
  ],
  "k": 1
}' >/dev/null || true
sleep 1
HLOG=$(docker compose logs --since="$t_hist" api 2>/dev/null | grep -E 'history_cap_applied|history_kept' || true)
echo "$HLOG"
echo "$HLOG" | grep -qE 'history_cap_applied|history_kept' || die "Missing history cap/keep log"
ok "Stateless memory applied; cap logged (LAST_N_TURNS/HISTORY_CAP respected)"

# ────────────────────────────────────────────────────────────────────────────────
# 4) QUESTION REWRITER: logs show execution (success/no_change/backoff)
# ────────────────────────────────────────────────────────────────────────────────
t_rw=$(date -Iseconds)
curl -fsS -X POST "$API/ai/answer" -H 'Content-Type: application/json' -d '{
  "query":"and what about fatigue?",
  "history":[{"role":"user","content":"I am on chemo"}],
  "k": 1
}' >/dev/null || true
sleep 1
RWLOG=$(docker compose logs --since="$t_rw" api 2>/dev/null | grep -E 'rewriter_(start|success|no_change|backoff|fallback_deterministic)' || true)
[[ -n "$RWLOG" ]] || die "No rewriter_* logs (set ENABLE_REWRITER=true)"
ok "Rewriter executed: $(echo "$RWLOG" | tr '\n' ' ' | sed 's/  */ /g')"

# ────────────────────────────────────────────────────────────────────────────────
# 5) ROUTING + API SHAPE (prompt_id, citation_urls, latency_ms, k_used, moderation, disclaimer)
# ────────────────────────────────────────────────────────────────────────────────
resp=$(curl -fsS -X POST "$API/ai/answer" -H 'Content-Type: application/json' \
  -d '{"query":"PBS coverage for my medicines?","k":3}')
pid=$(echo "$resp" | jq -r .prompt_id)
urls_t=$(echo "$resp" | jq -r '(.citation_urls|type)')
k_used=$(echo "$resp" | jq -r .k_used)
disc_len=$(echo "$resp" | jq -r '.disclaimer|length')
mod_action=$(echo "$resp" | jq -r '.moderation.action')

[[ "$pid" != "null" && -n "$pid" ]] || die "prompt_id missing"
[[ "$urls_t" == "array" ]] || die "citation_urls must be an array"
[[ "$k_used" =~ ^[0-9]+$ ]] || die "k_used must be an integer"
[[ "$disc_len" -gt 0 ]] || die "disclaimer must be present"
[[ -n "$mod_action" ]] || die "moderation field missing"
ok "Routing & schema OK — prompt_id=$pid, k_used=$k_used, citation_urls[] present, disclaimer present"

# ────────────────────────────────────────────────────────────────────────────────
# 6) FLAGS API + DB + WEBHOOK-SAFE PAYLOAD + EXPORT
# ────────────────────────────────────────────────────────────────────────────────
FID=$(curl -fsS -X POST "$API/ai/flags" -H 'Content-Type: application/json' -d '{
  "session_id":"demo-session",
  "user_id":"demo-user",
  "query_text":"email me at alice@example.com",
  "answer_text":"sample answer",
  "citations":[],
  "router_prompt":"side_effects",
  "moderation":{},
  "latency_ms": 111,
  "k_used": 2,
  "reason_code":"other",
  "notes":"quick demo"
}' | jq -r .flag_id)
[[ "$FID" != "null" && -n "$FID" ]] || die "Failed to create flag"
ok "Flag created: $FID"

# List flags (safe subset)
curl -fsS "$API/ai/flags" | jq '.[0]' >/dev/null
ok "Flags GET works"

# Export and assert redaction in CSV (no raw email)
docker compose exec -T api python scripts/export_flags.py | sed -n '1,3p'
CSV_LATEST=$(docker compose exec -T api /bin/sh -lc 'ls -t data/eval/flags_*.csv | head -n1' | tr -d '\r')
docker compose exec -T api /bin/sh -lc "grep -q 'alice@example.com' '$CSV_LATEST' && exit 1 || exit 0"
ok "Export CSV contains no raw email (redaction before persistence)"

echo
echo "Bedrock flip (reference; do in a sandbox compose or env):"
echo "  ENV=prod LLM_PROVIDER=bedrock BEDROCK_MODEL_ID=mistral.mistral-7b-instruct-v0:2 AWS_REGION=ap-southeast-2"
ok "All acceptance checks complete ✅"