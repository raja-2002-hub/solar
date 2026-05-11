# Multi tenancy and Row Level Security (RLS)

This document explains how the platform separates hospitals (tenants) across the API, database, ingestion, retrieval and safety layers, and how Row Level Security is applied in Postgres. The content reflects the implementation in `src/solara_ds` and the recommended database configuration for production.

---

## Key terms

- **Tenant or hospital** - An organisation namespace such as `peter_mac` or `rch`.
- **`hospital_id`** - The primary tenant identifier used across ingestion, retrieval and conversations.
- **`tenant_id`** - Accepted by the API for convenience and normalised to `hospital_id`.
- **Conversation binding** - A conversation is bound to one hospital on first use and keeps it for its lifetime.

---

## Behaviour summary

- The API accepts either `hospital_id` or `tenant_id` and normalises to `hospital_id`.
- A conversation binds to one hospital at first use.
  - If a conversation is unbound, retrieval uses national and state sources only.
  - If a conversation is bound with `hospital_id = T`, retrieval uses documents for hospital T plus national and state.
- Ingestion directories
  - `resources/tenants/<hospital_id>/*.md` for hospital content
  - `resources/national/*.md` and `resources/state/*.md` for shared content
- Optional ranking tweak: `PRIORITISE_NATIONAL=true` nudges overlapping results toward national content after base ranking.
- Database migrations introduce multi tenancy columns and tables, see the schema folder in the repository.

---

## Retrieval scope

Two pools of content exist: hospital content and national or state content.

With `hospital_id = T` the candidate set is:
- `source_type = 'hospital' AND hospital_id = T`
- or `source_type IN ('national','state')`

Without `hospital_id` the candidate set is:
- `source_type IN ('national','state')`

Ranking and de duplication happen after building the candidate set. Other hospitals are never included when a `hospital_id` is present.

### Conceptual SQL

```sql
-- With T
SELECT * FROM docs d
WHERE (d.source_type = 'hospital' AND d.hospital_id = $1)
   OR d.source_type IN ('national','state');

-- Without T
SELECT * FROM docs d
WHERE d.source_type IN ('national','state');
```

---

## Conversation binding

- On the first request that includes a `hospital_id`, the conversation is saved with this value.
- Later turns in that conversation must use the same hospital. Attempts to switch are rejected by upstream logic.
- When no `hospital_id` is provided and the conversation is new, retrieval falls back to national and state only.

---

## Code level guard for tenancy

Runtime scoping is enforced in code as a first line of defence.

- `db_guard.tenant_context(conn, hospital_id)` sets a session variable in Postgres using `SET LOCAL app.tenant_id = '<HID>'` inside a transaction.
- `retrieval.retrieve_topk()` sets the tenant context before running SQL and adds `WHERE d.hospital_id = %s` when a `hospital_id` is present.
- `rag_chain.answer()` prefixes a tenant note in prompts to discourage cross hospital drift and calls retrieval with the correct filter set.

Result: even without database RLS, queries are already scoped by hospital.

---

## Database RLS design

RLS is recommended so that queries cannot read rows from other tenants even if a developer forgets a filter. The application already sets `SET LOCAL app.tenant_id` at the start of a transaction, so the database can enforce policies centrally.

### 1) Enable RLS on relevant tables

```sql
ALTER TABLE tenants ENABLE ROW LEVEL SECURITY;
ALTER TABLE docs ENABLE ROW LEVEL SECURITY;
ALTER TABLE chunks ENABLE ROW LEVEL SECURITY;
ALTER TABLE conversations ENABLE ROW LEVEL SECURITY;
```

### 2) Helper function for safe GUC access (optional but recommended)

```sql
CREATE OR REPLACE FUNCTION app.current_tenant() RETURNS text AS $$
BEGIN
  RETURN current_setting('app.tenant_id', true);
END;
$$ LANGUAGE plpgsql STABLE;
```

### 3) Policies

The examples assume that:
- `docs.hospital_id` is `NULL` for national and state documents
- `docs.hospital_id` equals a tenant id for hospital documents
- `chunks.doc_id` references `docs.doc_id`
- `conversations.hospital_id` stores the bound tenant for that conversation

```sql
-- Tenants table: readable only when the id matches the current tenant
CREATE POLICY tenant_self_read
  ON tenants
  FOR SELECT
  USING (tenant_id = app.current_tenant());

-- Docs: allow current tenant to see its hospital docs and all shared docs
CREATE POLICY docs_by_tenant
  ON docs
  FOR SELECT
  USING (
    (source_type IN ('national','state') AND hospital_id IS NULL)
    OR (source_type = 'hospital' AND hospital_id = app.current_tenant())
  );

-- Chunks: visibility follows their parent doc
CREATE POLICY chunks_by_tenant
  ON chunks
  FOR SELECT
  USING (EXISTS (
    SELECT 1 FROM docs d
    WHERE d.doc_id = chunks.doc_id
      AND (
        (d.source_type IN ('national','state') AND d.hospital_id IS NULL)
        OR (d.source_type = 'hospital' AND d.hospital_id = app.current_tenant())
      )
  ));

-- Conversations: only see conversations for the current tenant
CREATE POLICY conv_by_tenant
  ON conversations
  FOR SELECT
  USING (hospital_id = app.current_tenant());
```

### 4) Session variable requirement

All application queries must run inside a transaction where `SET LOCAL app.tenant_id = '<HID>'` has been executed. The code already does this:
- `db_guard.tenant_context(...)` sets the GUC at transaction scope
- `retrieval.retrieve_topk(...)` calls `tenant_context` before any SQL

If the tenant is not known and the request is national or state only, set the variable to `NULL` and let the doc policy admit only shared content.

### 5) Migration checklist

1. Ensure `vector` extension exists for pgvector.
2. Add the `app.current_tenant()` function if using it.
3. Enable RLS on `tenants`, `docs`, `chunks`, and `conversations`.
4. Create the policies shown above.
5. Verify that the application sets `SET LOCAL app.tenant_id` for each request inside a transaction.

---

## Integration points in code

```python
# db_guard.py
@contextmanager
def tenant_context(conn: "psycopg.Connection", hospital_id: Optional[str]):
    from psycopg import sql
    hid = (hospital_id or "").strip()
    with conn.cursor() as cur:
        if hid:
            cur.execute(sql.SQL("SET LOCAL app.tenant_id = {}").format(sql.Literal(hid)))
        else:
            cur.execute("SET LOCAL app.tenant_id TO DEFAULT;")
    try:
        yield
    finally:
        pass
```

```python
# retrieval.py excerpt
with _db_connect() as conn:
    with conn.transaction():
        if hospital_id:
            with conn.cursor() as cur0:
                cur0.execute("SET LOCAL app.tenant_id = %s;", (hospital_id,))
        with conn.cursor(row_factory=dict_row) as cur:
            if DEFAULT_PROBES > 0:
                cur.execute("SET LOCAL ivfflat.probes = %s;", (DEFAULT_PROBES,))
            cur.execute(query_sql, params)
            rows = list(cur.fetchall())
```

These calls ensure the session variable is in place before any read. With RLS enabled, accidental cross tenant reads are blocked by Postgres itself.

---

## Ingestion layout

```
resources/
├─ national/
│  ├─ example.md
│  └─ ...
├─ state/
│  ├─ example.md
│  └─ ...
└─ tenants/
   ├─ peter_mac/
   │  ├─ visiting.md
   │  └─ ...
   └─ rch/
      ├─ family-hub.md
      └─ ...
```

- The folder under `tenants/` must match the `hospital_id`.
- The ingest pipeline sets metadata such as `source_type` and `hospital_id` from the path. Content is saved into `docs` and `chunks` with embeddings.

---

## API examples

No hospital (national and state only)
```bash
curl -X POST http://localhost:8000/ai/answer \
  -H 'Content-Type: application/json' \
  -d '{
    "query": "What are visitor parking options?",
    "k": 4
}'
```

With hospital (hospital plus national and state)
```bash
curl -X POST http://localhost:8000/ai/answer \
  -H 'Content-Type: application/json' \
  -d '{
    "query": "Where is the Family Hub located?",
    "hospital_id": "rch",
    "k": 4
}'
```

The API also accepts `tenant_id`. It is normalised to `hospital_id` by the backend.

---

## Answer composition and scope gate

- Answers use retrieved context only. If context is insufficient, the assistant says so or asks a short clarifying question.
- A scope gate checks for explicit hospital names in the question. If the name differs from the bound hospital, a short clarification is returned, for example:
  - `I can provide information for Peter Mac only. Your question appears to refer to a different hospital. Would you like information for Peter Mac instead?`

---

## Environment variables

| Variable                         | Purpose                                                                 |
|----------------------------------|-------------------------------------------------------------------------|
| `PRIORITISE_NATIONAL`            | `"true"` to prefer national content on overlaps after ranking.          |
| `ENABLE_STRUCTURED_GROUNDING`    | `"true"` to use structured JSON grounding and verification.             |
| `RAG_K`, `MAX_CONTEXT_TOKENS`    | Retrieval and context sizing.                                           |
| `LLM_ENABLED`, `LLM_PROVIDER`    | Control LLM usage and provider.                                         |
| `OPENROUTER_API_KEY`             | Key for OpenRouter or equivalent provider.                              |

Database specific
| Variable              | Purpose                                                                        |
|-----------------------|--------------------------------------------------------------------------------|
| `DB_MODE`             | `local` or `aurora`.                                                           |
| `LOCAL_DATABASE_URL`  | Postgres connection string for local development.                              |
| `AURORA_URL`          | Postgres connection string for Aurora.                                         |
| `AURORA_*` parts      | Host, port, db, user, password, sslmode when building the Aurora DSN in code.  |

---

## Testing and green light checks

Recommended pytest coverage:
- No hospital returns only national and state documents.
- With hospital T returns documents for T plus national and state. Other hospitals do not appear.
- Conversation binding is persisted and enforced.
- `PRIORITISE_NATIONAL` can be toggled and affects tie breaking only.
- RLS on: a query without setting `app.tenant_id` should only see shared docs. A query with `app.tenant_id = T` must not see other hospitals, even if the SQL is missing an explicit hospital filter.

Example assertion idea
```python
def test_rls_blocks_cross_tenant(conn):
    with conn.transaction():
        with conn.cursor() as cur:
            # No tenant set: only shared docs should be visible
            cur.execute("SET LOCAL app.tenant_id TO DEFAULT;")
            cur.execute(\"\"\"SELECT COUNT(*) FROM docs WHERE source_type='hospital'\"\"\")
            assert cur.fetchone()[0] == 0
```

---

## Troubleshooting

- Seeing zero results for hospital queries
  - Ensure `tenant_context` sets `app.tenant_id` before any SQL. Confirm the code path runs inside `with conn.transaction():`.
  - Check the `docs` rows for the correct `hospital_id` value and `source_type='hospital'`.
- National or state documents missing
  - Confirm `docs.hospital_id` is `NULL` for shared documents in the ingest pipeline.
- Permission denied after enabling RLS
  - Verify that all policies were created and that the application sets `SET LOCAL app.tenant_id` for every request.
- Switching hospital mid conversation
  - The API rejects this by design. Start a new conversation to change hospitals.

---

## Adding a new hospital

1. Create a row in `tenants` with `tenant_id` and `display_name`.
2. Add Markdown files under `resources/tenants/<hospital_id>/`.
3. Run the ingest pipeline to populate `docs` and `chunks`.
4. Test retrieval with `hospital_id=<hospital_id>` and confirm that other hospitals do not appear.
5. With RLS enabled, verify that queries without `app.tenant_id` set only see shared documents.

---

## Rationale

- Simple and auditable boundaries at both application and database layers.
- Shared national and state guidance remains accessible to all tenants while preserving hospital specific content.
- RLS lowers the risk of accidental cross tenant leakage by enforcing isolation in the database engine.
