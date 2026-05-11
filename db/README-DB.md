# Database schema & pgvector index (Deep Dive)

## 1) Prerequisites

- Docker Desktop (enable WSL2 on Windows)
- Project repo checked out locally
- If you’re on macOS **Intel** / Windows / Linux **amd64**, you need to uncomment in `docker-compose.yaml`:

```yaml
# platform: linux/amd64
````

## 2) Environment

Create your `.env` from the example:

```bash
cp .env.example .env
```

(Ensure `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD`, and `POSTGRES_PORT` are set.)

## 3) Start database only

From the project root:

```bash
docker compose down -v
docker compose up -d db
docker compose logs -f db
```

Example logs (abridged):

```
CREATE EXTENSION
CREATE TABLE
CREATE INDEX
NOTICE:  ivfflat index created with little data
database system is ready to accept connections
```

### 3.1 Populate sample data (optional but recommended)

Once the DB is up, load the demo docs/chunks:

```bash
docker compose exec api python -m scripts.ingest_demo
```

You should see `✅ Done!` at the end. Now `docs`/`chunks` will contain sample rows for the sanity queries below.

## 4) Connect with psql

Open a shell + `psql`:

```bash
docker compose exec db bash -lc 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB"'
\pset pager off
```

### 4.1 Extensions

```
\dx;
```

You should see `vector` (pgvector) listed.

### 4.2 Tables

```
\dt;
```

**Expected canonical schema:**

```
 Schema | Name   | Type  | Owner
--------+--------+-------+--------
 public | docs   | table | raguser
 public | chunks | table | raguser
```

> If you still see `documents / document_chunks`, legacy tables are present → see **Reset / Cleanup**.

### 4.3 Indexes

```
\di;
```

**Expected:**

```
 Schema |             Name             | Type  |  Owner  | Table
--------+------------------------------+-------+---------+--------
 public | docs_pkey                    | index | raguser | docs
 public | chunks_pkey                  | index | raguser | chunks
 public | idx_docs_type                | index | raguser | docs
 public | idx_docs_year_month          | index | raguser | docs
 public | idx_chunks_embedding_cos     | index | raguser | chunks
```

## 5) Schema & seed files

* `db/init/002-schema.sql` — defines `docs` and `chunks` + pgvector indexes
* `db/init/003-seed.sql` — inserts one sample document and one 384-dim chunk

## 6) Sanity queries

### 6.1 Basic reads

```sql
SELECT doc_id, source_name, source_year, source_month, source_date_precision
FROM docs
LIMIT 5;

SELECT chunk_id, left(text, 60) AS snippet, vector_dims(embedding) AS dims
FROM chunks
LIMIT 5;
```

**Expected:** `dims = 384`

### 6.2 Similarity query (unit vector — avoid NaN)

Use a **unit vector** (not all zeros) to avoid `NaN`:

```sql
WITH q AS (
  SELECT (ARRAY[1.0]::float4[] || array_fill(0.0::float4, ARRAY[383]))::vector(384) AS emb
)
SELECT
  c.chunk_id,
  1 - (c.embedding <=> q.emb) AS cosine_sim  -- <=> = cosine distance; 1 - dist = similarity
FROM chunks c
CROSS JOIN q
ORDER BY c.embedding <=> q.emb               -- smaller distance = more similar
LIMIT 3;
```

### 6.3 (Optional) Improve recall with `ivfflat.probes`

Higher probes ⇒ better recall (slower). Try e.g. 10–20:

```sql
SET LOCAL ivfflat.probes = 10;
-- then run the similarity query again
```

**Note (psql login gotcha):**
If you see `FATAL: role "root" does not exist`, make sure you connect via:

```bash
docker compose exec db bash -lc 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB"'
```

…and that your `.env` has matching `POSTGRES_USER`/`POSTGRES_DB`.

## 7) Reset / Cleanup (if legacy tables exist)

**Clean volumes (safe for local dev):**

```bash
docker compose down -v
docker compose up -d db
```

**Or drop only the legacy tables:**

```sql
DROP TABLE IF EXISTS documents CASCADE;
DROP TABLE IF EXISTS document_chunks CASCADE;
```

## 8) Reference commands (quick recap)

```bash
docker compose down -v
docker compose up -d db
docker compose logs -f db
docker compose exec db bash -lc 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB"'
# inside psql:
\pset pager off
\dx;  \dt;  \di;
-- then run the sanity queries from section 6
```