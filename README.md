# Solara DS – RAG v1 Baseline

This project provides the baseline environment for **RAG v1**:  
Dockerised API + Postgres (pgvector), ingestion scripts, hospital-first retrieval, citation handling with date precision, and a simple safety classifier.

---

# 📑 Table of Contents

1. [Project Structure](#1-project-structure)
2. [Install Docker](#2-install-docker)
3. [OS / Chip Notes (Platform Overrides)](#3-os--chip-notes-platform-overrides)
4. [(Windows Users Only): Installing `make`](#4-windows-users-only-installing-make)
5. [Setup](#5-setup)
6. [Quick Start Flow](#6-quick-start-flow)
7. [API Endpoints](#7-api-endpoints)
8. [Local Development (Optional)](#8-local-development-optional)
9. [Troubleshooting](#9-troubleshooting)
10. [Using pgAdmin (Optional)](#10-using-pgadmin-optional)

- [10.1 Start pgAdmin](#101-start-pgadmin)
- [10.2 Open pgAdmin in your browser](#102-open-pgadmin-in-your-browser)
- [10.3 Add a new server connection (to our Postgres in Docker)](#103-add-a-new-server-connection-to-our-postgres-in-docker)
- [10.4 Quick checks in pgAdmin](#104-quick-checks-in-pgadmin)

11. [Using DBeaver (Optional)](#11-using-dbeaver-optional)

- [11.1 Install DBeaver](#111-install-dbeaver)
- [11.2 Start services](#112-start-services)
- [11.3 Connect to Postgres from DBeaver](#113-connect-to-postgres-from-dbeaver)
- [11.4 Quick queries in DBeaver](#114-quick-queries-in-dbeaver)
- [11.5 Common gotchas](#115-common-gotchas)

---

## [1. Project Structure](#1-project-structure)

```bash
solara-ds/
├── api/
│   ├── main.py
│   └── schemas.py
│
├── src/solara_ds/
│   ├── __init__.py
│   ├── chunking.py
│   ├── embeddings.py
│   ├── retrieval.py
│   ├── rag_chain.py
│   ├── citations.py
│   └── moderation.py
│
├── scripts/
│   ├── ingest_demo.py
│   ├── search_api.py
│   └── search_db.py
│
├── db/
│   ├── README-DB.md            # Deep dive on schema, indexes, sanity queries
│   └── init/
│       ├── 002-schema.sql      # Canonical schema: docs/chunks (vector(384), IVFFlat cosine)
│       └── 003-seed.sql        # Seeds 1 sample doc + 1 384-dim chunk on first run
│
├── data/
│   ├── uterine-cancer.txt
│   ├── advance-care-planning.txt
│   └── cancer-treatment.txt
│
├── docker/
│   └── Dockerfile.api
│
├── tests/
│   ├── test_answer_api.py
│   ├── test_moderation.py
│   └── test_ingestion.py
│
├── docker-compose.yaml
├── requirements.txt
├── .env.example
└── README.md
```

👉 Structure summary:

- **api/** = endpoints only
- **src/** = reusable core logic
- **scripts/** = one-off helper scripts
- **db/** = schema migrations
- **data/** = local docs
- **docker/** = Dockerfiles
- **tests/** = unit tests

---

## [2. Install Docker](#2-install-docker)

You must install Docker before running this project.

### macOS

- **Option A**: Download [**Docker Desktop for Mac**](https://docs.docker.com/desktop/setup/install/mac-install/) from the Docker website.
- **Option B**: Install via Homebrew:

  ```bash
  brew install --cask docker   # Docker Desktop (recommended)
  brew install docker          # CLI only (requires Desktop running)
  ```

After installation, open Docker Desktop once to initialise the engine.

### Windows

- Install [**Docker Desktop for Windows**](https://docs.docker.com/desktop/setup/install/windows-install/)
- Ensure **WSL2** is enabled

### Linux

- Follow the official guide to install [**Docker Engine for Linux**](https://docs.docker.com/desktop/setup/install/linux/)

---

## [3. OS / Chip Notes (Platform Overrides)](#3-os--chip-notes-platform-overrides)

Some systems need to force a specific platform in `docker-compose.yaml`.

| System                          | What to Do                                                                                                              |
| ------------------------------- | ----------------------------------------------------------------------------------------------------------------------- |
| **macOS (Intel)**               | Open `docker-compose.yaml`, go to each service section and **uncomment**:<br>`platform: linux/amd64`         |
| **macOS (Apple Silicon M1–M3)** | **No changes needed** (uses arm64 natively — smaller & faster)                                                          |
| **Windows (with WSL2)**         | Same as Mac Intel → **uncomment** `platform: linux/amd64` in `docker-compose.yaml` to avoid oversized images |
| **Linux (amd64 CPU)**           | **Uncomment** `platform: linux/amd64` in `docker-compose.yaml` to force native amd64                         |
| **Linux (arm64 CPU)**           | **No changes needed** (uses arm64 natively)                                                                             |

In `docker-compose.yaml` you will see this line under each service:

```yaml
# If you are on macOS Intel, Windows, or Linux that using amd64, please uncomment this line:
# platform: linux/amd64
```

---

## [4. (Windows Users Only): Installing `make`](#4-windows-users-only-installing-make)

Windows does not have `make` by default. Options:

1. **Chocolatey (recommended)**

   ```powershell
   choco install make
   ```

2. **Scoop**

   ```powershell
   scoop install make
   ```

3. **MSYS2 / Git Bash**

   ```bash
   pacman -S make
   ```

👉 Or, replace `make` commands with `docker compose`. Example:

```bash
make install     # Mac/Linux
docker compose build --no-cache   # Windows alternative
```

---

## [5. Setup](#5-setup)

1. **Create your environment file**

   Copy the example file and rename it:

   ```bash
   cp .env.example .env
   ```

   Then edit `.env` and fill in your API keys and configuration:

   ```ini
   # --- LLM Keys --- (must provide your own)
   # OPENROUTER_API_KEY=changeme        # Change this to your OpenRouter API key
   ```

   You can get your API Key from [OpenRouter website](https://openrouter.ai/mistralai/mistral-small-3.2-24b-instruct:free).
   This model (Mistral-small-3.2-24b-instruct) is free and recommended for this project.

   ⚠️ **Do not commit `.env`** — it contains secrets.

2. **Build images**

   ```bash
   make install
   ```

3. **Start services (DB + API)**

   ```bash
   make up
   ```

4. **Check logs**

   ```bash
   make logs
   ```

   Wait until you see: `Application startup complete.`

5. **Health check**

   - API: `http://localhost:${API_PORT}/ai/status`
     → Default: [http://localhost:8000/ai/status](http://localhost:8000/ai/status) and should return `{"status":"ok"}`
   - Swagger UI: `http://localhost:${API_PORT}/docs`
     → Default: [http://localhost:8000/docs](http://localhost:8000/docs)

   (You can change `API_PORT` in `.env`.)

---

## [6. Quick Start & Make Targets](#6-quick-start--make-targets)

```bash
make install            # Build images
make up                 # Start API + DB
make ingest             # Load demo docs (docs/chunks)
make search-api q="uterine cancer" k=3
make search-api-i            # Interactive prompts (q/k/hospital/no-llm)
make search-db  q="uterine cancer" k=3 probes=10   # DEV-ONLY + IVFFlat probes
make logs               # Follow API logs
make ps                 # Container status
make psql               # Open psql inside DB container
make reset-db           # Drop volumes & start DB fresh (then: make ingest)
make drop-legacy        # Drop legacy tables (documents/document_chunks) if present
```

---

## [7. API Endpoints](#7-api-endpoints)

- **GET /ai/status**
  Returns `{"status":"ok"}` for health check

- **POST /ai/answer** (stable for local dev)

  ```json
  {
    "query": "How to cope with fatigue during chemotherapy?",
    "hospital_id": "peter_mac",
    "k": 3,
    "no_llm": true
  }
  ```

  Response includes:  
  - `answer`
  - `citations[]` with precise date (`YYYY-MM-DD`, `Feb 2025`, `2023`, or `n.d.`)
  - `disclaimer` *(always present)*
  - `safety` *(optional; allow | crisis | diagnosis)*

  If OPENROUTER_API_KEY is not set, the API uses an extractive fallback (no generation).

---

## [8. Local Development (Optional)](#8-local-development-optional)

```bash
python3 -m venv .venv
source .venv/bin/activate   # (Windows: .venv\Scripts\activate)
pip install -r requirements.txt
uvicorn api.main:app --reload --port 8002
```

Open: `http://localhost:8002/docs`

> ⚠️ Use a **venv** – do not install packages globally.

---

## [9. Troubleshooting](#9-troubleshooting)

- **Port already in use (8000)**

  👉 Sometimes the API cannot start because **another process is already bound to port 8000**.

  ### macOS / Linux

  - Check what is using the port:

    ```bash
    lsof -nP -iTCP:8000 -sTCP:LISTEN
    ```

  - Check + kill in one line:

    ```bash
    kill -9 $(lsof -t -iTCP:8000 -sTCP:LISTEN)
    ```

  - Alternative (Linux only):

    ```bash
    fuser -k 8000/tcp
    ```

  ### Windows (PowerShell)

  - Check what is using the port:

    ```powershell
    netstat -ano | findstr :8000
    ```

    This gives you a PID (e.g. 12345).

  - Kill that process:

    ```powershell
    taskkill /PID 12345 /F
    ```

  - One-liner check + kill:

    ```powershell
    for /f "tokens=5" %a in ('netstat -ano ^| findstr :8000') do taskkill /PID %a /F
    ```

  ### Alternative

  - Change API port in `.env`:

    ```ini
    API_PORT=8001
    ```

    Restart:

    ```bash
    make down && make up
    ```

- **Schema not applied after SQL changes**

  ```bash
  docker compose down -v
  make up
  ```

- **DB not ready when API starts**

  ```bash
  docker compose ps
  ```

- **ImportError in local dev**

  ```bash
  source .venv/bin/activate
  pip install -r requirements.txt
  ```

- **Check pgvector extension/index**

  ```bash
  docker compose exec db psql -U $POSTGRES_USER -d $POSTGRES_DB -c "\dx"
  docker compose exec db psql -U $POSTGRES_USER -d $POSTGRES_DB -c "\di"
  ```

---

## [10. Using pgAdmin (Optional)](#10-using-pgadmin-optional)

`pgadmin` is defined under a profile, so it does **not** start automatically. Follow these steps.

### [10.1 Start pgAdmin](#101-start-pgadmin)

- Start only pgAdmin with the `tools` profile:

  ```bash
  docker compose --profile tools up -d pgadmin
  ```

* Verify it’s running:

  ```bash
  docker compose ps
  ```

  You should see `pgadmin` **Up** with ports like `0.0.0.0:5050->80/tcp`.

> If port `5050` is taken, edit the mapping in `.env`:
>
> ```yaml
> pgadmin:
>   ports:
>     - "5051:80"
> ```
>
> Then open `http://localhost:5051` instead.

### [10.2 Open pgAdmin in your browser](#102-open-pgadmin-in-your-browser)

- Go to: `http://localhost:5050` (or `http://localhost:5051` if you changed the port)
- Login with the credentials from `.env` (you can change these later):

  - **Email:** `admin@example.com`
  - **Password:** `admin`

### [10.3 Add a new server connection (to our Postgres in Docker)](#103-add-a-new-server-connection-to-our-postgres-in-docker)

In pgAdmin UI:

1. **Add New Server** (right-click “Servers” → _Create_ → _Server…_)
2. **General** tab

   - **Name:** `RAG DB` (any name is fine)

3. **Connection** tab

   - **Host name/address:** `db` ← (service name from `docker-compose.yaml`, **not** `localhost`)
   - **Port:** `5432`
   - **Maintenance database:** `${POSTGRES_DB}` (default `rag`)
   - **Username:** `${POSTGRES_USER}` (default `raguser`)
   - **Password:** `${POSTGRES_PASSWORD}` (default `ragpass`)

4. Click **Save**. You should now see your database and tables.

### [10.4 Quick checks in pgAdmin](#104-quick-checks-in-pgadmin)

- Expand your database → **Schemas → public → Tables** to see `docs`, `chunks`.
- Run a quick query (Tools → Query Tool):

```sql
SELECT COUNT(*) FROM docs;
SELECT COUNT(*) FROM chunks;
```

> **Tip:** pgAdmin is a container app connecting to another container over the Docker network. That’s why **Host = `db`** (service name), not `localhost`.

---

## [11. Using DBeaver (Optional)](#11-using-dbeaver-optional)

**DBeaver** is a desktop GUI client that runs on your machine (macOS/Windows/Linux) and connects to Postgres exposed on your host port. It’s great if you prefer a native app.

### [11.1 Install DBeaver](#111-install-dbeaver)

- **macOS**

  - Download from [https://dbeaver.io/download/](https://dbeaver.io/download/) (DMG), or:

    ```bash
    brew install --cask dbeaver-community
    ```

- **Windows**

  - Download `.exe` from [https://dbeaver.io/download/](https://dbeaver.io/download/) and install
  - (Chocolatey alternative):

    ```powershell
    choco install dbeaver
    ```

- **Linux**

  - Ubuntu/Debian:

    ```bash
    sudo apt update
    sudo apt install dbeaver-ce
    ```

  - Fedora/RHEL:

    ```bash
    sudo dnf install dbeaver-ce
    ```

### [11.2 Start services](#112-start-services)

Make sure the stack is up so Postgres is listening on your host:

```bash
make up
# or: docker compose up -d
```

### [11.3 Connect to Postgres from DBeaver](#113-connect-to-postgres-from-dbeaver)

1. Open DBeaver → **Database → New Database Connection**
2. Choose **PostgreSQL**
3. Fill in (values must match your `.env` or use defaults):

   - **Host:** `localhost` ← (DBeaver runs on your host)
   - **Port:** `5432` (or your `${POSTGRES_PORT}`)
   - **Database:** `${POSTGRES_DB}` (default `rag`)
   - **Username:** `${POSTGRES_USER}` (default `raguser`)
   - **Password:** `${POSTGRES_PASSWORD}` (default `ragpass`)

4. Click **Test Connection** → **Finish**

> **Why `localhost` here?**
> DBeaver runs on your host machine and connects to the container via the published port `5432:5432`. Different from pgAdmin (which runs in a container and talks to `db` over Docker network).

### [11.4 Quick queries in DBeaver](#114-quick-queries-in-dbeaver)

Open the SQL Editor (right-click your database → _SQL Editor → New Script_) and run:

```sql
SELECT version();
SELECT * FROM docs   LIMIT 10;
SELECT * FROM chunks LIMIT 10;
```

### [11.5 Common gotchas](#115-common-gotchas)

- **Connection refused**: ensure containers are up → `docker compose ps`
- **Wrong credentials**: confirm `.env` values or defaults in `docker-compose.yaml`
- **Different port**: if you changed `${POSTGRES_PORT}` in `.env`, use that in DBeaver

> **Security note:** If you ever expose Postgres beyond `localhost`, change default passwords immediately and consider network rules.

## [12. Database Setup & Sanity Queries](#12-database-setup--sanity-queries)

This project uses Postgres + pgvector with a minimal schema optimised for **MiniLM-384** (Sprint-1).
The schema is automatically applied when the database container starts.

### [12.1 Start the Database](#121-start-the-database)

```bash
docker compose down -v
docker compose up -d db
docker compose logs -f db
```

Wait until you see:

```bash
database system is ready to accept connections
```

---

### 12.2 Connect with `psql`

```bash
docker compose exec db bash -lc 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB"'
\pset pager off
```

---

### 12.3 Check Extensions

```sql
\dx
```

Output should include:

```
vector | ... | public | vector data type and ivfflat / hnsw access methods
```

---

### 12.4 Tables

```sql
\dt
```

Output should only show:

```
 public | docs   | table | <owner>
 public | chunks | table | <owner>
```

---

### 12.5 Sanity Queries

**Basic reads**

```sql
SELECT doc_id, source_name, source_year, source_month, source_date_precision
FROM docs LIMIT 5;

SELECT chunk_id, left(text, 60) AS snippet, vector_dims(embedding) AS dims
FROM chunks LIMIT 5;
```

Expected:

* One sample doc (`cancer_australia_guideline`)
* One sample chunk with `dims = 384`

---

**Similarity query (unit vector)**
⚠️ Use a unit vector (not all zeros) to avoid NaN.

```sql
WITH q AS (
  SELECT (ARRAY[1.0]::float4[] || array_fill(0.0::float4, ARRAY[383]))::vector(384) AS emb
)
SELECT chunk_id,
       1 - (embedding <=> q.emb) AS cosine_sim
FROM chunks, q
ORDER BY embedding <=> q.emb
LIMIT 3;
```

Expected:

```
 chunk_id  | cosine_sim
-----------+------------
 chunk-001 | <numeric value>
```

---

### 12.6 Schema & Seed Files

* `db/init/002-schema.sql` → defines docs and chunks with indexes (IVFFlat cosine)
* `db/init/003-seed.sql` → inserts one sample document and one 384-dim unit vector chunk

> **IVFFlat & probes:** The `chunks` cosine index uses IVFFlat. Increase recall during dev by raising probes (higher = more CPU):

```bash
make search-db q="..." k=5 probes=10      # higher = more CPU
```

---

### 12.7 Reset Database (if needed)

If legacy tables appear, reset volumes:

```bash
docker compose down -v
docker compose up -d db
```

Or drop legacy tables manually:

```sql
DROP TABLE IF EXISTS documents CASCADE;
DROP TABLE IF EXISTS document_chunks CASCADE;
```

See also: [`db/README-DB.md`](db/README-DB.md) for a deep dive on schema, indexes, and sanity queries.