# Use bash instead of sh, so we can use modern shell features (pipefail, here-docs)
SHELL := /bin/bash

# Load .env once and export all vars to recipes
ifneq (,$(wildcard .env))
include .env
export
endif

.DEFAULT_GOAL := help

COMPOSE  ?= docker compose
# Ensure pytest inside container sees /app on sys.path (works even before rebuild)
PYTEST := $(COMPOSE) exec -T -e PYTHONPATH=/app api pytest

# defaults for local dev
API_HOST ?= localhost
API_PORT ?= 8000
API_BASE ?= http://$(API_HOST):$(API_PORT)
BATCH ?= 2000
VALIDATE_FLAG ?= --validate

# api endpoints
ANSWER_EP ?= /ai/answer
STATUS_EP ?= /ai/status
FLAG_EP ?= /ai/flags

# S3 sync one tenant's markdown
AWS_PROFILE ?= bedrock
AWS_REGION  ?= ap-southeast-2
# S3_BUCKET already comes from .env

TENANT_ID ?= 45bUQE2vGo6hFiNA34bqb3   # default; override per-call

# Always build with BuildKit via make (works Mac/Windows/Linux)
export DOCKER_BUILDKIT ?= 1
export COMPOSE_DOCKER_CLI_BUILD ?= 1
export BUILDKIT_PROGRESS ?= auto

# Run the entire recipe in one shell to preserve variables across lines
.ONESHELL:

.PHONY: help install reinstall up up-aurora build up-db-api down down-all nuke-project \
		gc gc-hard ps logs rebuild restart api-recreate \
        psql dx dt di reset-db drop-legacy ensure-container ensure-api \
        csv-flags flags-head ingest ingest-semantic ingest-aurora ingest-url test test-llm \
		test-prompt-builder test-rewriter-builder test-memory \
		search-db search-api search-api-i eval-ragas \
		test-pii-db test-pii-db-v test-pii-db-all test-pii test-pii-v \
		test-flags test-answer-meta test-redaction test-chunk-quality-sample test-chunk-garbage \
        unit-all unit-v unit pii-smoke db-counts db-sanity db-logs \
		migrate-aurora migrate-aurora-schema migrate-aurora-data migrate-aurora-with-env \
		print-db-url test-aurora-conn aws-whoami aurora-check aurora-init-vector aurora-pytest aurora-smoke \
		alembic-init alembic-rev db-up-local db-up-aurora db-down1-local db-down1-aurora db-status-aurora \
		db-stamp-local-head db-status-local db-init-vector s3-sync
		
help: ## show available targets
	@grep -E '^[a-zA-Z0-9_.-]+:.*?## .*$$' Makefile | awk 'BEGIN {FS=":.*?## "}; {printf "%-18s %s\n", $$1, $$2}'

# --- Lifecycle ---

install: ## build all images & install dependencies in container (no cache)
	$(COMPOSE) build --no-cache

reinstall: ## full reset project: containers + networks + volumes + images (project) -> rebuild no-cache -> up
	$(COMPOSE) down -v --remove-orphans --rmi local
	docker builder prune -f
	@echo "🧹 Cleaning hash registry..."
	@rm -f data/ingested_hashes.json && echo "✅ Removed data/ingested_hashes.json" || true
	$(COMPOSE) build --no-cache
	$(COMPOSE) up -d

up: ## start all services
	$(COMPOSE) up -d

up-aurora:	## start all services with DB_MODE=aurora
	DB_MODE=aurora $(COMPOSE) up -d

build: ## build all services
	$(COMPOSE) up -d build

up-db-api: ## start only database and API
	$(COMPOSE) up -d db api

down: ## stop all services (keep volumes)
	$(COMPOSE) down

down-all: ## stop all services and remove volumes
	$(COMPOSE) down -v --remove-orphans
	@echo "🧹 Cleaning hash registry..."
	@rm -f data/ingested_hashes.json && echo "✅ Removed data/ingested_hashes.json" || true

nuke-project: ## project reset + docker builder prune (images unused by this project)
	$(COMPOSE) down -v --remove-orphans
	docker builder prune -f
	@echo "🧹 Cleaning hash registry..."
	@rm -f data/ingested_hashes.json && echo "✅ Removed data/ingested_hashes.json" || true

gc: ## light system prune (dangling only) - safe-ish
	docker system prune -f

gc-hard: ## GLOBAL prune (all projects): images/volumes/networks not in use will be removed!
	docker system prune -af --volumes

ps: ## show docker compose status
	$(COMPOSE) ps

logs: ## follow API logs
	$(COMPOSE) logs -f --tail=200 api

rebuild: ## rebuild API image only
	$(COMPOSE) build api

restart: ## restart API service
	$(COMPOSE) restart api

api-recreate: ## force recreate API
	$(COMPOSE) up -d --force-recreate api

# --- DB helpers ---

psql: ## open psql shell inside db container
	$(COMPOSE) exec db bash -lc 'psql -U "$$POSTGRES_USER" -d "$$POSTGRES_DB"'

dx: ## list extensions (pgvector should appear)
	$(COMPOSE) exec -T db bash -lc 'psql -U "$$POSTGRES_USER" -d "$$POSTGRES_DB" -c "\dx"'

dt: ## list tables
	$(COMPOSE) exec -T db bash -lc 'psql -U "$$POSTGRES_USER" -d "$$POSTGRES_DB" -c "\dt"'

di: ## list indexes
	$(COMPOSE) exec -T db bash -lc 'psql -U "$$POSTGRES_USER" -d "$$POSTGRES_DB" -c "\di"'

reset-db: ## reset DB volume then start DB only
	$(COMPOSE) down -v
	@echo "🧹 Cleaning hash registry..."
	@rm -f data/ingested_hashes.json && echo "✅ Removed data/ingested_hashes.json" || true
	$(COMPOSE) up -d db

drop-legacy: ## DEV-ONLY: drop old documents/document_chunks if they exist
	$(COMPOSE) exec -T db psql -U $$POSTGRES_USER -d $$POSTGRES_DB -c "DROP TABLE IF EXISTS documents CASCADE;"
	$(COMPOSE) exec -T db psql -U $$POSTGRES_USER -d $$POSTGRES_DB -c "DROP TABLE IF EXISTS document_chunks CASCADE;"

clean-hash-registry: ## remove hash registry to force re-ingestion of all documents
	@echo "🧹 Cleaning hash registry..."
	@rm -f data/ingested_hashes.json && echo "✅ Removed data/ingested_hashes.json" || echo "⚠️  Hash registry not found"

# ---- Ensure container/API (docker-only QoL) ----
ensure-container: ## start api container if not running
	@if ! $(COMPOSE) ps --services --filter "status=running" | grep -x api >/dev/null; then \
	  echo "🚀 Starting api service..."; \
	  $(COMPOSE) up -d api; \
	fi

ensure-api: ensure-container ## wait until /ai/status is 200
	@for i in {1..20}; do \
	  curl -sf "$(API_BASE)$(STATUS_EP)" >/dev/null && ok=1 && break; \
	  echo "⌛️ Waiting for API..."; sleep 0.5; \
	done; \
	if [ -z "$$ok" ]; then echo "❌ API not ready at $(API_BASE)$(STATUS_EP)"; exit 1; fi

# --- Export flags (redacted) to CSV ---
csv-flags: ensure-container ## Export redacted flags to CSV (writes to data/eval/, Melbourne time)
	$(COMPOSE) exec -T api python -m scripts.export_flags

flags-head: ensure-container ## Quick preview of latest flags CSV (first 5 lines)
	$(COMPOSE) exec -T api bash -lc 'ls -l data/eval && head -n 5 data/eval/flags_*.csv'

# --- Scripts ---

ingest: ## load documents into the database (docs/chunks_semantic with semantic chunking)
	$(COMPOSE) exec -T api python -m scripts.ingest_docs

ingest-semantic: ## DEPRECATED: use 'make ingest' instead (now uses semantic chunking by default)
	@echo "⚠️  This command is deprecated. Use 'make ingest' instead."
	@echo "    The system now uses semantic chunking by default (chunks_semantic table)."
	$(COMPOSE) exec -T api python -m scripts.ingest_docs_semantic

ingest-aurora: ensure-container
	$(COMPOSE) exec -T -e LOCAL_DATABASE_URL="$$AURORA_URL" api python -m scripts.ingest_docs

ingest-url:	## load documents from a given URLs in Excel file
	$(COMPOSE) exec -T api python -m scripts.ingest_resources_from_excel "Cancer_Resource_Library_v1.1.xlsx"

test: ensure-api ## basic smoke tests (health + one answer)
	@echo "==> $(STATUS_EP)"
	@curl -s "$(API_BASE)$(STATUS_EP)" | jq .
	@echo "==> $(ANSWER_EP) ($(if $(NO_LLM),no LLM,LLM))"
	$(COMPOSE) exec -T -e API_BASE="$(API_BASE)" api \
	  python -m scripts.search_api --q "How to cope with fatigue during chemotherapy?" --k 2 --hospital peter_mac $(if $(NO_LLM),--no-llm)

test-llm: ensure-api ## show which LLM model is being used
	@t0=$$(date -Iseconds); \
	printf '%s' '{"query":"warm-up","hospital_id":"peter_mac","k":1}' | \
	  curl -s "$(API_BASE)$(ANSWER_EP)" -H "Content-Type: application/json" -d @- >/dev/null ; \
	model=$$($(COMPOSE) logs --since "$$t0" api \
	  | grep -E 'llm_success' \
	  | sed 's/^[^{]*//' \
	  | tail -1 \
	  | jq -r '.returned_model // .model_id // empty'); \
	if [ -z "$$model" ]; then \
	  prov=$$($(COMPOSE) exec -T api printenv LLM_PROVIDER 2>/dev/null || true); \
	  if [ "$$prov" = "bedrock" ]; then \
	    model=$$($(COMPOSE) exec -T api printenv BEDROCK_MODEL_ID 2>/dev/null || true); \
	  else \
	    model=$$($(COMPOSE) exec -T api printenv OPENROUTER_MODEL 2>/dev/null || true); \
	  fi; \
	fi; \
	echo "LLM model: $${model:-unknown}"

# --- Prompt Builder tests ---
test-prompt-builder: ensure-container ## run prompt builder tests only
	$(PYTEST) -q tests/test_prompt_builder.py

# --- Rewriter Builder tests ---
test-rewriter-builder: ensure-container
	$(PYTEST) -q tests/test_rewriter.py

# --- Memory tests ---
test-memory: ensure-container ## run memory tests (unit only)
	$(PYTEST) -q tests/test_memory_unit.py

# --- Search (DB/API) ---

search-db: ## direct pgvector search (cosine). usage: make search-db [q="..."] [k=3] [probes=0]
	@q_in='$(q)'; k_in='$(k)'; probes_in='$(probes)'; \
	if [ -z "$$q_in" ]; then read -r -p "Enter query: " q_in; fi; \
	if [ -z "$$k_in" ]; then read -r -p "Top-k [default 3]: " k_in; k_in=$${k_in:-3}; fi; \
	if [ -z "$$probes_in" ]; then read -r -p "ivfflat probes [default 0]: " probes_in; probes_in=$${probes_in:-0}; fi; \
	if ! [[ "$$k_in" =~ ^[0-9]+$$ ]]; then echo "Invalid k: $$k_in"; exit 1; fi; \
	if ! [[ "$$probes_in" =~ ^[0-9]+$$ ]]; then echo "Invalid probes: $$probes_in"; exit 1; fi; \
	$(COMPOSE) exec -T -e ALLOW_DB_DIRECT=1 -e PGVECTOR_PROBES=$$probes_in api \
	  python -m scripts.search_db --q "$$q_in" --k $$k_in

# --- Non-interactive (prod/CI) ---
search-api: ## via API (/ai/answer). usage: make search-api q="..." k=3 hospital="svha" no_llm=1
	@q_in='$(q)'; k_in='$(k)'; h_in='$(hospital)'; no_llm_in='$(no_llm)'; \
	if [ -z "$$q_in" ]; then echo 'Usage: make search-api q="uterine cancer" k=3 hospital=svha no_llm=1'; exit 1; fi; \
	k_in=$${k_in:-3}; \
	if ! [[ "$$k_in" =~ ^[0-9]+$$ ]]; then echo "Invalid k: $$k_in"; exit 1; fi; \
	if [ -n "$$h_in" ]; then \
	  $(COMPOSE) exec -T -e API_BASE="$(API_BASE)" api python -m scripts.search_api --q "$$q_in" --k "$$k_in" --hospital "$$h_in" $$( [ "$$no_llm_in" = "1" ] && printf -- '--no-llm' ); \
	else \
	  $(COMPOSE) exec -T -e API_BASE="$(API_BASE)" api python -m scripts.search_api --q "$$q_in" --k "$$k_in" $$( [ "$$no_llm_in" = "1" ] && printf -- '--no-llm' ); \
	fi

#Example: make search-api q="uterine cancer" k=3
search-api-i: ## Interactive: prompt q/k/hospital/no-llm then call /ai/answer
	@q_in='$(q)'; k_in='$(k)'; h_in='$(hospital)'; no_llm_in='$(no_llm)'; \
	if [ -z "$$q_in" ]; then read -r -p "Enter query: " q_in; fi; \
	if [ -z "$$k_in" ]; then read -r -p "Top-k [default 20]: " k_in; k_in=$${k_in:-20}; fi; \
	if ! [[ "$$k_in" =~ ^[0-9]+$$ ]]; then echo "Invalid k: $$k_in"; exit 1; fi; \
	if [ -z "$$h_in" ]; then read -r -p "Hospital ID (optional): " h_in; fi; \
	read -r -p "No LLM? [y/N]: " nol; \
	if [ -z "$$no_llm_in" ]; then case "$$nol" in [yY]*) no_llm_in=1;; *) no_llm_in=0;; esac; fi; \
	$(COMPOSE) exec -e API_BASE="$(API_BASE)" api python -m scripts.search_api --q "$$q_in" --k "$$k_in" $$( [ -n "$$h_in" ] && printf -- '--hospital %q ' "$$h_in" ) $$( [ "$$no_llm_in" = "1" ] && printf -- '--no-llm' )

# --- RAGAS Evaluation ---

eval-ragas: ensure-api ## Evaluate single query with RAGAS metrics (Faithfulness, Answer Relevancy, Context Precision, Context Recall)
	@q_in='$(q)'; gt_in='$(gt)'; debug_in='$(debug)'; \
	if [ -z "$$q_in" ]; then read -r -p "Enter query: " q_in; fi; \
	if [ -z "$$q_in" ]; then echo "❌ No query provided"; exit 1; fi; \
	if [ -z "$$gt_in" ]; then read -r -p "Enter ground truth (expected answer): " gt_in; fi; \
	if [ -z "$$gt_in" ]; then echo "⚠️  No ground truth provided, using query as fallback"; gt_in="$$q_in"; fi; \
	export GIT_PYTHON_REFRESH=quiet; \
	if [ "$$debug_in" = "1" ]; then export RAGAS_DEBUG=true; fi; \
	echo "$$gt_in" | $(COMPOSE) exec -T -e GIT_PYTHON_REFRESH=quiet $$([ "$$debug_in" = "1" ] && echo "-e RAGAS_DEBUG=true") api python scripts/eval_single_query.py "$$q_in"

# --- Tests via Docker only ---

test-pii-db: ensure-container ## db-guard test in container
	$(PYTEST) -q tests/test_db_guard.py

test-pii-db-v: ensure-container ## db-guard test (verbose)
	$(PYTEST) -vv tests/test_db_guard.py

test-pii-db-all: ensure-container ## db-guard + redaction + integration tests
	$(PYTEST) -q tests/test_db_guard.py tests/test_redaction.py tests/test_redaction_api_integration.py

test-pii: ensure-container
	$(PYTEST) -q tests/test_redaction.py tests/test_redaction_api_integration.py

test-pii-v: ensure-container
	$(PYTEST) -vv tests/test_redaction.py tests/test_redaction_api_integration.py

# --- Flags endpoint tests ---
test-flags: ensure-container
	$(PYTEST) -q tests/test_flags_endpoints.py

# --- Answer metadata test ---
test-answer-meta: ensure-container
	$(PYTEST) -q tests/test_answer_metadata.py

test-redaction: ensure-container
	$(PYTEST) -q tests/test_redaction.py

# --- Chunk Quality Evaluation ---
test-chunk-quality-sample: ensure-container ## run chunk quality sample evaluation (200 chunks, ~2-3 min)
	$(COMPOSE) exec api python tests/test_chunk_quality_sample.py

test-chunk-garbage: ensure-container ## detect PDF garbage/artifacts in chunks database
	$(PYTEST) -v -s tests/test_chunk_garbage_detection.py

unit-all: ensure-container
	$(PYTEST) -q

unit-v: ensure-container
	$(PYTEST) -vv

unit: ensure-container ## run a single test/file. usage: make unit tests/test.py[::func]
	@arg="$(lastword $(MAKECMDGOALS))"; \
	if [ "$$arg" = "unit" ] || [ -z "$$arg" ]; then \
		echo "Usage: make unit tests/test_filename.py[::function] | test_filename | test_filename::function"; exit 1; \
	fi; \
	file_part="$$arg"; case_part=""; \
	if [[ "$$arg" == *::* ]]; then file_part="$${arg%%::*}"; case_part="::$${arg#*::}"; fi; \
	if [[ ! "$$file_part" =~ ^tests/ ]]; then file_part="tests/$$file_part"; fi; \
	if [[ "$$file_part" != *.py ]]; then file_part="$$file_part.py"; fi; \
	target="$$file_part$$case_part"; \
	echo "→ $(COMPOSE) exec -T -e PYTHONPATH=/app api pytest -q $$target"; \
	$(PYTEST) -q "$$target"

# Smoke command: call the real API with a payload containing PII (API must be running first)
pii-smoke: ensure-api
	@test -n "$(API_BASE)" || (echo "Set API_BASE (e.g. http://localhost:8000)"; exit 1)
	curl -s -X POST "$(API_BASE)$(ANSWER_EP)" \
	  -H 'Content-Type: application/json' \
	  -d '{"query":"My name is Jane Doe, DOB: 1990-03-12, phone +61 412 345 678, email jane@ex.com","k":1}' | jq .

# --- DB quick metrics ---

db-counts: ## docs/chunks_semantic counts and one embedding dim
	$(COMPOSE) exec -T db bash -lc 'psql -U "$$POSTGRES_USER" -d "$$POSTGRES_DB" -c "SELECT COUNT(*) AS docs FROM docs; SELECT COUNT(*) AS chunks_semantic FROM chunks_semantic; SELECT vector_dims(embedding) AS dims FROM chunks_semantic LIMIT 1;"'

db-sanity: ## dx/dt/di + counts (one-shot)
	$(COMPOSE) exec -T db bash -lc 'psql -U "$$POSTGRES_USER" -d "$$POSTGRES_DB" -c "\dx"'
	$(COMPOSE) exec -T db bash -lc 'psql -U "$$POSTGRES_USER" -d "$$POSTGRES_DB" -c "\dt"'
	$(COMPOSE) exec -T db bash -lc 'psql -U "$$POSTGRES_USER" -d "$$POSTGRES_DB" -c "\di"'
	$(COMPOSE) exec -T db bash -lc 'psql -U "$$POSTGRES_USER" -d "$$POSTGRES_DB" -c "SELECT COUNT(*) AS docs FROM docs; SELECT COUNT(*) AS chunks_semantic FROM chunks_semantic; SELECT vector_dims(embedding) AS dims FROM chunks_semantic LIMIT 1;"'

db-logs: ## follow DB logs
	$(COMPOSE) logs -f --tail=200 db

## Migrate: create schema + copy data + validate (needs LOCAL_DATABASE_URL & AURORA_URL in container env)
migrate-aurora: ensure-container
	$(COMPOSE) exec -T api python -m scripts.migrate_to_aurora --batch-size $(BATCH) $(VALIDATE_FLAG)

## Migrate: only schema (use when Aurora is empty)
migrate-aurora-schema: ensure-container ## create schema on Aurora only
	$(COMPOSE) exec -T api python -m scripts.migrate_to_aurora --schema

## Migrate: only data (use when schema already exists)
migrate-aurora-data: ensure-container ## copy data to Aurora only (batch=$(BATCH)) + validate
	$(COMPOSE) exec -T api python -m scripts.migrate_to_aurora --data-only --batch-size $(BATCH) $(VALIDATE_FLAG)

## Migrate: same as migrate-aurora but allow quick override of URLs from your shell
## usage: make migrate-aurora-with-env LOCAL_DATABASE_URL=... AURORA_URL=...
migrate-aurora-with-env: ensure-container # migrate using URLs passed via make vars
	@test -n "$(LOCAL_DATABASE_URL)" || (echo "Set LOCAL_DATABASE_URL=..." && exit 1)
	@test -n "$(AURORA_URL)" || (echo "Set AURORA_URL=..." && exit 1)
	$(COMPOSE) exec -T \
	  -e LOCAL_DATABASE_URL="$(LOCAL_DATABASE_URL)" \
	  -e AURORA_URL="$(AURORA_URL)" \
	  api python -m scripts.migrate_to_aurora --schema --data --batch $(BATCH) --validate

print-db-url: ensure-container # prints DB_MODE and URL from container env
	@$(COMPOSE) exec -T api sh -lc ' \
	  echo "DB_MODE      = $${DB_MODE:-(unset)}"; \
	  u="$${LOCAL_DATABASE_URL:-(unset)}"; \
	  [ -n "$$u" ] || { echo "Resolved URL = (unset)"; exit 0; }; \
	  [ $${#u} -le 120 ] && echo "Resolved URL = $$u" || echo "Resolved URL = $${u:0:117}..."; \
	'

test-aurora-conn: ensure-container ## DNS-only sanity: resolves DB hostname (no TCP connect)
	@$(COMPOSE) exec -T api python -c "import os,urllib.parse as up,socket; \
	u=os.getenv('LOCAL_DATABASE_URL'); \
	assert u, 'no DB URL env set'; \
	h=up.urlparse(u).hostname; \
	print('Host:', h); \
	print('Addrs:', sorted({ai[4][0] for ai in socket.getaddrinfo(h,None)}))"

aws-whoami:
	@$(COMPOSE) exec -T api python -c 'import boto3, json; print(json.dumps(boto3.client("sts").get_caller_identity(), indent=2))'

aurora-check:	# check aurora connection (alembic + simple query)
	@$(COMPOSE) exec -T api python scripts/check_aurora_connection.py

aurora-init-vector: # initialise pgvector extension on Aurora (run once only)
	@$(COMPOSE) exec -T api python scripts/check_aurora_connection.py --init-vector

aurora-pytest:	# run aurora connection test via pytest
	DB_MODE=aurora $(COMPOSE) exec -T api pytest -q tests/test_aurora_connection.py -vv

aurora-smoke:	# run aurora smoketest (alembic + R/W probe)
	bash scripts/aurora_smoketest.sh

alembic-init:	# initialise Alembic (run once only, creates api/migrations/)
	$(COMPOSE) exec -T api alembic init db/alembic

alembic-rev:  ## create next numeric revision auto; usage: make alembic-rev m="message"
	@$(COMPOSE) exec -T api sh -lc '\
	  cd /app/api && \
	  parent=$(alembic -c alembic.ini heads | awk "{print \$$1}" | head -n1 || true); \
	  echo "Parent head: $${parent:-None}"; \
	  last=$$(ls -1 migrations/versions 2>/dev/null | sed -n "s/^\([0-9][0-9][0-9][0-9]\)_.*/\1/p" | sort | tail -n 1); \
	  last_n=$$(printf "%s" "$${last:-0}" | sed -e "s/^0*//" -e "s/^$$/0/"); \
	  next=$$(( last_n + 1 )); \
	  rev=$$(printf "%04d" $$next); \
	  alembic -c alembic.ini revision --rev-id $$rev -m "$(m)"; \
	  echo "✅ Created migrations/versions/$${rev}_$(m).py"; \
	  ls -lt migrations/versions'

db-up-local:  ## upgrade local by Alembic (uses LOCAL_DATABASE_URL) + pretty success
	@$(COMPOSE) exec -T api sh -lc '\
	  set -e; cd /app/api; \
	  head=$$(ls -1 migrations/versions | sed -n "s/^\([0-9][0-9][0-9][0-9]\)_.*/\1/p" | sort | tail -n 1); \
	  DATABASE_URL="$$LOCAL_DATABASE_URL" alembic -c alembic.ini upgrade head >/dev/null; \
	  curr=$$(DATABASE_URL="$$LOCAL_DATABASE_URL" alembic -c alembic.ini current | sed "s/ .*//"); \
	  if [ "$$curr" = "$$head" ]; then \
	    echo "✅ Alembic upgrade (local) complete — current=$$curr (head)"; \
	  else \
	    echo "⚠️  Alembic upgrade ended at $$curr, but latest file head is $$head"; exit 1; \
	  fi'

db-up-aurora:  ## upgrade aurora by Alembic + pretty success
	@$(COMPOSE) exec -T api sh -lc '\
	  set -e; cd /app/api; \
	  head=$$(ls -1 migrations/versions | sed -n "s/^\([0-9][0-9][0-9][0-9]\)_.*/\1/p" | sort | tail -n 1); \
	  DATABASE_URL="$$AURORA_URL" alembic -c alembic.ini upgrade head >/dev/null; \
	  curr=$$(DATABASE_URL="$$AURORA_URL" alembic -c alembic.ini current | sed "s/ .*//"); \
	  if [ "$$curr" = "$$head" ]; then \
	    echo "✅ Alembic upgrade (aurora) complete — current=$$curr (head)"; \
	  else \
	    echo "⚠️  Alembic (aurora) current=$$curr, latest file head=$$head"; exit 1; \
	  fi'

db-down1-local:	# rollback 1 step (local db)
	$(COMPOSE) exec -T api sh -lc 'cd /app/api && DATABASE_URL="$$LOCAL_DATABASE_URL" alembic -c alembic.ini downgrade -1'

db-down1-aurora:	# rollback 1 step (Aurora db)
	$(COMPOSE) exec -T api sh -lc 'cd /app/api && DATABASE_URL="$$AURORA_URL" alembic -c alembic.ini downgrade -1'

db-status-aurora:	# show current/heads/history (Aurora db)
	$(COMPOSE) exec -T api sh -lc 'cd /app/api && DATABASE_URL="$$AURORA_URL" alembic -c alembic.ini current || true'
	$(COMPOSE) exec -T api sh -lc 'cd /app/api && DATABASE_URL="$$AURORA_URL" alembic -c alembic.ini heads || true'
	$(COMPOSE) exec -T api sh -lc 'cd /app/api && DATABASE_URL="$$AURORA_URL" alembic -c alembic.ini history | tail -n 20 || true'

db-stamp-local-head: ## fix broken alembic_version by stamping to latest file head
	$(COMPOSE) exec -T api sh -lc '\
	  cd /app/api && \
	  head=$$(ls -1 migrations/versions | sed -n "s/^\([0-9][0-9][0-9][0-9]\)_.*/\1/p" | sort | tail -n 1); \
	  echo "Stamping DB to head=$$head"; \
	  DATABASE_URL="$$LOCAL_DATABASE_URL" alembic -c alembic.ini stamp $$head'

db-status-local: ## show current/heads/history (Local db)
	$(COMPOSE) exec -T api sh -lc 'cd /app/api && DATABASE_URL="$$LOCAL_DATABASE_URL" alembic -c alembic.ini current || true'
	$(COMPOSE) exec -T api sh -lc 'cd /app/api && DATABASE_URL="$$LOCAL_DATABASE_URL" alembic -c alembic.ini heads || true'
	$(COMPOSE) exec -T api sh -lc 'cd /app/api && DATABASE_URL="$$LOCAL_DATABASE_URL" alembic -c alembic.ini history | tail -n 20 || true'

db-init-vector: ## create pgvector extension in local DB
	$(COMPOSE) exec -T db bash -lc 'psql -U "$$POSTGRES_USER" -d "$$POSTGRES_DB" -c "CREATE EXTENSION IF NOT EXISTS vector;"'
	$(COMPOSE) exec -T db bash -lc 'psql -U "$$POSTGRES_USER" -d "$$POSTGRES_DB" -c "\dx"'

s3-sync: ## sync md files for TENANT_ID into resources/tenants/<id>
	@mkdir -p resources/tenants/$(TENANT_ID)
	aws s3 sync s3://$(S3_BUCKET)/tenant/$(TENANT_ID) \
	  ./resources/tenants/$(TENANT_ID) \
	  --exclude "*" --include "*.md" \
	  $(if $(DRYRUN),--dryrun) \
	  --profile $(AWS_PROFILE) --region $(AWS_REGION)

greenlight: ## run greenlight
	$(COMPOSE) exec -T api python -m scripts.green_light

# Swallow extra goals so 'make unit test_flags_endpoints' keeps the arg intact.
%: ; @:  # Do not remove — catch-all to absorb extra goals