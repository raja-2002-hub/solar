#!/usr/bin/env bash
set -euo pipefail

# ===== Pretty helpers =====
GREEN=$(printf '\033[32m'); RED=$(printf '\033[31m'); YELLOW=$(printf '\033[33m'); NC=$(printf '\033[0m')
ok(){ echo "${GREEN}✔ $*${NC}"; }
die(){ echo "${RED}✖ $*${NC}"; exit 1; }
need(){ command -v "$1" >/dev/null || die "Missing '$1' — please install."; }

echo "== Conversational RAG Acceptance Verification (VERBOSE) =="

# ---- prerequisites first
need curl; need jq; need docker
docker compose version >/dev/null 2>&1 || die "Missing 'docker compose' plugin"

API="http://localhost:8000"
echo "Using API: $API"
SINCE_ALL=$(date -Iseconds)

# ────────────────────────────────────────────────────────────────────────────────
# Helpers
# ────────────────────────────────────────────────────────────────────────────────
post_show () {
  local path="$1"; shift
  local payload="$1"; shift
  echo
  echo "### POST $path"
  echo "Request:"
  echo "$payload" | jq .
  echo "Response:"
  local resp
  set +e
  resp=$(curl -fsS -X POST "$API$path" -H 'Content-Type: application/json' -d "$payload")
  local rc=$?
  set -e
  if [[ $rc -ne 0 ]]; then
    die "HTTP error on $path"
  fi
  echo "$resp" | jq .
  echo
  echo "Key fields:"
  echo "$resp" | jq '{prompt_id, k_used, latency_ms, citation_urls, moderation, disclaimer}' 2>/dev/null || true
  echo
  echo "$resp"
}

get_show () {
  local path="$1"
  echo
  echo "### GET $path"
  echo "Request: (no body)"
  echo "Response:"
  local resp
  resp=$(curl -fsS "$API$path")
  echo "$resp" | jq .
  echo
  echo "$resp"
}

run_if_present() {
  local f="$1"
  if [[ -f "$f" ]]; then
    echo "• Running $f"
    docker compose exec -T api pytest -q "$f"
  else
    echo "• Skipping $f (not found)"
  fi
}

# ────────────────────────────────────────────────────────────────────────────────
# 0) Smoke tests (optional files) + full suite once
# ────────────────────────────────────────────────────────────────────────────────
run_if_present tests/test_llm_synthesis.py
run_if_present tests/test_memory_unit.py
run_if_present tests/test_redaction.py
run_if_present tests/test_flags_endpoints.py

docker compose exec -T api pytest -q --maxfail=1 --disable-warnings
ok "Pytests passed"

# ────────────────────────────────────────────────────────────────────────────────
# 1) /ai/status — show route + model in dev
# ────────────────────────────────────────────────────────────────────────────────
echo
echo "## STATUS CHECK"
# Human-friendly display (do not capture)
get_show /ai/status >/dev/null

# Machine-parsable JSON
status_json=$(curl -fsS "$API/ai/status")
env=$(echo "$status_json"   | jq -r .env)
prov=$(echo "$status_json"  | jq -r .llm_provider)
model=$(echo "$status_json" | jq -r .llm_model)
route=$(echo "$status_json" | jq -r .route)

[[ "$env"   == "dev" ]] || die "ENV should be dev; got '$env'"
[[ "$prov"  == "openrouter" ]] || die "Provider should be openrouter; got '$prov'"
[[ "$model" == "mistralai/mistral-7b-instruct:free" ]] || die "Dev model should be mistralai/mistral-7b-instruct:free; got '$model'"
ok "Dev route OK — provider=$prov model=$model route=$route"

# ────────────────────────────────────────────────────────────────────────────────
# 2) /ai/answer — normal ask (shows prompt_id, citation_urls, disclaimer)
# ────────────────────────────────────────────────────────────────────────────────
echo
echo "## ANSWER (baseline, shows user text & response)"
payload1='{"query":"PBS coverage for my medicines?","k":3}'
resp1=$(post_show /ai/answer "$payload1") >/dev/null

# ────────────────────────────────────────────────────────────────────────────────
# 3) /ai/answer — memory + caps (shows last-N handling)
# ────────────────────────────────────────────────────────────────────────────────
echo
echo "## ANSWER (memory & caps demo)"
t_hist=$(date -Iseconds)
payload2='{
  "query":"cap check",
  "history":[
    {"role":"user","content":"U0"},
    {"role":"assistant","content":"A0"},
    {"role":"user","content":"U1"},
    {"role":"assistant","content":"A1"},
    {"role":"user","content":"U2"},
    {"role":"assistant","content":"A2"}
  ],
  "k":1
}'
resp2=$(post_show /ai/answer "$payload2") >/dev/null
sleep 1
HLOG=$(docker compose logs --since="$t_hist" api 2>/dev/null | grep -E 'history_cap_applied|history_kept' || true)
echo "History logs:"
echo "${HLOG:-<none>}"
[[ -n "$HLOG" ]] || die "Missing history cap/keep log"
ok "Stateless memory applied; cap logged"

# ────────────────────────────────────────────────────────────────────────────────
# 4) /ai/answer — redaction (we print the PII in the request for demo; expect none in logs)
# ────────────────────────────────────────────────────────────────────────────────
echo
echo "## ANSWER (PII redaction demo)"
t_red=$(date -Iseconds)
payload3='{
  "query":"My name is Alice Johnson, phone +61 400 123 456, DOB 01-02-1990; email alice@example.com",
  "history":[
    {"role":"user","content":"Contact me at bob@example.org"},
    {"role":"assistant","content":"Ack"},
    {"role":"user","content":"Mr John Citizen will attend"}
  ],
  "k":1
}'
resp3=$(post_show /ai/answer "$payload3") >/dev/null
sleep 1
LOG_SLICE=$(docker compose logs --since="$t_red" api 2>/dev/null || true)
( echo "$LOG_SLICE" | grep -q 'alice@example.com' ) && die "PII leak: email in logs"
( echo "$LOG_SLICE" | grep -qE '\+61[[:space:]\(\)\.-]*400' ) && die "PII leak: phone in logs"
( echo "$LOG_SLICE" | grep -qi 'Alice Johnson' ) && die "PII leak: name in logs"
ok "No raw PII observed in logs"

# ────────────────────────────────────────────────────────────────────────────────
# 5) /ai/answer — rewriter (shows follow-up rewritten; success or backoff logged)
# ────────────────────────────────────────────────────────────────────────────────
echo
echo "## ANSWER (rewriter demo)"
t_rw=$(date -Iseconds)
payload4='{
  "query":"and what about fatigue?",
  "history":[{"role":"user","content":"I am on chemo"}],
  "k":1
}'
resp4=$(post_show /ai/answer "$payload4") >/dev/null
sleep 1
RWLOG=$(docker compose logs --since="$t_rw" api 2>/dev/null | grep -E 'rewriter_(start|success|no_change|backoff|fallback_deterministic)' || true)
echo "Rewriter logs:"
echo "${RWLOG:-<none>}"
[[ -n "$RWLOG" ]] || die "No rewriter_* logs (set ENABLE_REWRITER=true)"
ok "Rewriter executed"

# ────────────────────────────────────────────────────────────────────────────────
# 6) LLM logs/metrics present (success OR error)
# ────────────────────────────────────────────────────────────────────────────────
echo
echo "## LLM facade/adapters logs"
curl -fsS -X POST "$API/ai/answer" -H 'Content-Type: application/json' \
  -d '{"query":"Quick smoke: list common chemo side effects.","k":1}' >/dev/null || true
sleep 1
LLM_LOGS=$(docker compose logs --since="$SINCE_ALL" api 2>/dev/null | grep -E '"event": "llm_(success|error)"' || true)
[[ -n "$LLM_LOGS" ]] || die "No llm_success/llm_error logs found"
echo "$LLM_LOGS" | tail -n 3
ok "LLM log events present"

# ────────────────────────────────────────────────────────────────────────────────
# 7) FLAGS API — show request/response, list & export
# ────────────────────────────────────────────────────────────────────────────────
echo
echo "## FLAGS (create, list, export)"
payload_flag='{
  "session_id":"demo-session",
  "user_id":"demo-user",
  "query_text":"email me at alice@example.com",
  "answer_text":"sample answer",
  "citations":[],
  "router_prompt":"side_effects",
  "moderation":{},
  "latency_ms":111,
  "k_used":2,
  "reason_code":"other",
  "notes":"quick demo"
}'
echo
echo "### POST /ai/flags"
echo "Request:"
echo "$payload_flag" | jq .
FRESP=$(curl -fsS -X POST "$API/ai/flags" -H 'Content-Type: application/json' -d "$payload_flag")
echo "Response:"
echo "$FRESP" | jq .
FID=$(echo "$FRESP" | jq -r .flag_id)
[[ "$FID" != "null" && -n "$FID" ]] || die "Failed to create flag"
ok "Flag created: $FID"

echo
echo "### GET /ai/flags"
LRESP=$(curl -fsS "$API/ai/flags")
echo "$LRESP" | jq '.[0]'
ok "Flags GET works"

echo
echo "### Export flags CSV"
docker compose exec -T api python scripts/export_flags.py | sed -n '1,3p'
CSV_LATEST=$(docker compose exec -T api /bin/sh -lc 'ls -t data/eval/flags_*.csv | head -n1' | tr -d '\r')
docker compose exec -T api /bin/sh -lc "grep -q 'alice@example.com' '$CSV_LATEST' && exit 1 || exit 0"
ok "Export CSV contains no raw email"

# ────────────────────────────────────────────────────────────────────────────────
# 8) Info-only: prod flip via ENV
# ────────────────────────────────────────────────────────────────────────────────
echo
echo "Bedrock flip (reference; do in a sandbox compose or env):"
echo "  ENV=prod LLM_PROVIDER=bedrock BEDROCK_MODEL_ID=mistral.mistral-7b-instruct-v0:2 AWS_REGION=ap-southeast-2"
ok "All acceptance checks complete ✅"