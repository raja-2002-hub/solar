# Solara DS — RAG Platform Documentation (Sprint 4 to 5)

**Status:** Backend code in `src/solara_ds` reviewed from the provided archive.  
**Audience:** Beginner developers and stakeholders who need a single, cohesive picture.

---

## 1) Architecture at a glance

### System goal
Deliver grounded answers from approved sources, scoped to the selected hospital, with safety controls and auditability.

### End to end flow
1) **Ingestion and storage**  
   Parse PDFs, HTML, and Markdown into coherent chunks using semantic chunking with basic heuristics. Deduplicate by content hash. Persist documents and chunks to Postgres with pgvector.
2) **Retrieval**  
   Embed the query, default `sentence-transformers/all-MiniLM-L6-v2`. Search with pgvector `<=>`. Apply hospital scoping first through SQL filters and a session variable, then fall back to national and state sources if required.
3) **Answer composition**  
   Classic LLM composition with citations or optional structured grounding behind a feature flag. Input and output guardrails wrap the flow.
4) **Memory and sessions**  
   Optional conversation persistence with owner validation and last N turns fallback.

Key modules: `chunking.py`, `retrieval.py`, `rag_chain.py`, `moderation.py`, `classifier.py`, `db_guard.py`, `tenants.py`.

---

## 2) Multi tenancy and RLS

### Runtime guard in code
- `db_guard.tenant_context(conn, hospital_id)` sets `SET LOCAL app.tenant_id = '<HID>'` inside a transaction.
- `retrieval.retrieve_topk()` sets the tenant context before running SQL and adds `WHERE d.hospital_id = %s` when a hospital id is present.
- `rag_chain.answer()` prefixes a tenant note in prompts to discourage cross hospital drift.

Result: even without database RLS, queries are already scoped by hospital.

### Database RLS, recommended
Enable Row Level Security so queries cannot read rows from other tenants, even if a developer forgets a filter.

Minimal steps:
1) Enable RLS on `docs` and `chunks`.
2) Create policies that check `hospital_id = current_setting('app.tenant_id', true)`.
3) Ensure all application work runs in a transaction that uses `tenant_context()`.

A copy paste SQL snippet is provided in the Confluence version.

---

## 3) Chunking and ingestion

- **Semantic chunking** respects sentence boundaries and meaning. Heuristics avoid broken fragments, for example capital letter starts and sentence terminators. Target coherent, medium sized chunks.
- **Heuristic scores** are computed or logged for completeness, coherence, density, self sufficiency, and appropriateness.
- **Deduplication** uses a content hash so repeated chunks are not ingested twice.
- **Future work**: cross encoder re ranking over top K, currently in a branch, recommended behind a feature flag when merged.

Status: production ready for v1, cross encoder path experimental.

---

## 4) Retrieval and ranking

- Embedding model: `sentence-transformers/all-MiniLM-L6-v2` configurable via `EMBEDDING_MODEL`.
- Distance: pgvector `<=>`. Optional `PGVECTOR_PROBES` sets `ivfflat.probes`.
- Ordering: hospital scoped first, national and state as fallback.
- Diversity: MMR planned path in code.
- SQL is built with `psycopg.sql` and bound parameters for type safety and security.

Branch work: cross encoder re ranking of the top 20 to top N. If enabled, protect with an environment flag, log re rank deltas, and add tests in the green light suite.

---

## 5) Safety and escalation

- **Two guardrails**  
  1) **Input** is permissive, blocks medical device behaviour, jailbreak prompts, dangerous DIY, and detects crisis content. PII redaction is applied before LLM.  
  2) **Output** is stricter, blocks dosage, diagnosis, and unsafe claims. Retries up to N with a safer prompt. If it still fails, respond with a safety template.
- **Escalation**  
  Crisis and unsafe medical events are logged with timestamp, event type, and tenant. Hooks exist for notifying care teams through API or database storage.

Tuning as per demo: input threshold about 0.5, output about 0.6 to 0.7. Keep configuration separate so thresholds can be adjusted without redeploy.

---

## 6) Citations and groundedness

- Each answer includes `citations` and `citation_urls` derived from retrieved rows.
- Structured grounding, controlled by `ENABLE_STRUCTURED_GROUNDING`, validates tenant scope and prevents cross hospital mixing.
- When a question requires precise facts such as opening hours, fees, or eligibility, a semantic answerability check runs first to ensure the context contains an explicit answer.

Suggested metrics: citation rate and grounding mismatch rate.

---

## 7) Configuration

- **Database and network**: `DB_MODE` (`local` or `aurora`), `LOCAL_DATABASE_URL`, `AURORA_URL` or `AURORA_*` parts.
- **Embedding and vector**: `EMBEDDING_MODEL`, `PGVECTOR_PROBES`.
- **S3**: `S3_BUCKET`, `AWS_REGION`, `S3_PRESIGN_TTL` for presigning `s3://` URLs.
- **LLM**: `LLM_ENABLED`, `LLM_PROVIDER` and API keys, `ENABLE_REWRITER`, `ENABLE_STRUCTURED_GROUNDING`.
- **Safety**: thresholds and switches in `moderation.py` and related config.

---

## 8) Setup and runbook

1) **Install dependencies**
   ```bash
   pip install -r requirements.txt
   ```

2) **Prepare Postgres with pgvector**
   ```sql
   CREATE EXTENSION IF NOT EXISTS vector;
   -- apply the latest project schema
   ```
   Recommended: enable RLS as shown in the Confluence version.

3) **Set environment variables**  
   Configure `.env` or CI variables for database, LLM, S3, and safety.

4) **Ingest content**
   ```bash
   python -m solara_ds.ingest
   ```

5) **Smoke and green light tests**
   ```bash
   pytest -k "greenlight or multi_tenancy or retrieval_logic"
   ```

6) **Serve the API**  
   Start the FastAPI or Flask layer if present in the main project.

---

## 9) Metrics for Sprint 5

- **Retrieval quality**: precision at K on a fixed question set, re rank gain if cross encoder is enabled, diversity with MMR.
- **Groundedness**: semantic answerability pass rate on strict factual queries, citation rate, and broken link rate.
- **Safety**: input allow and block rates, output allow and block rates, escalation counts per day, retry rate, and template fallback rate.
- **Latency**: p50 and p95 for embed to retrieve, compose, and total.
- **Multi tenancy**: cross tenant leak tests. Expect zero failures with RLS enabled.

---

## 10) Gaps and next steps

- Turn on database RLS and add an isolation test that asserts cross tenant queries return zero rows.
- Merge cross encoder re ranking behind a feature flag and add comparative metrics.
- Provide a one pager metrics script or notebook that runs a fixed query set and prints a summary table.
- Provide a one click script that applies schema and RLS, runs ingestion, then runs the green light tests.
- Connect user login and diagnosis to hospital mapping so `tenant_context` is applied automatically.
- Finalise database schema for escalation events and wire an endpoint.
- Revisit the original project hypotheses and record which have been answered with evidence.

---

## 11) File by file review highlights

- `db_guard.py`: robust URL resolution for local versus docker, correct `tenant_context` using `SET LOCAL`, `AuroraConnection.test_connection()` validates the `vector` extension.
- `retrieval.py`: safe SQL with `psycopg.sql` and parameters, sets `ivfflat.probes` when configured, S3 presign helper in place.
- `rag_chain.py`: hospital first retrieval, optional query rewrite, semantic answerability gate for strict factuals, structured grounding toggled by flag, citation formatting, conversation persistence guarded by ownership.
- `chunking.py`: sentence aware chunking with heuristics and scoring, suitable for mainline ingestion.
- `classifier.py` and `moderation.py`: two pass guardrails, configurable thresholds, PII scrubbing.
- `tenants.py`: `tenant_name()` helper used to steer prompts and scoping.

---

## 12) Demo narrative

- Lead with hospital scoped by design, runtime guard plus RLS.
- Show semantic chunking versus previous character based chunks with heuristic scores.
- Show a retrieval trace, rewritten query if any, top K with distances, and re rank deltas.
- Safety before and after: a benign medical information question that passes, a dosage or diagnosis request that is blocked, and a crisis prompt that is templated and escalated.
- Close with the metrics page and the green light test results.