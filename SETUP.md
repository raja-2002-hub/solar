# Solara DS — Setup Guide

## Prerequisites

Before you start, make sure you have these installed:

- **Docker Desktop** — [download here](https://www.docker.com/products/docker-desktop/)
- **Git** — [download here](https://git-scm.com/downloads)
- **Make** (Windows only) — install via Chocolatey: `choco install make`
  - Or use [GnuWin32 Make](http://gnuwin32.sourceforge.net/packages/make.htm)
- **AWS CLI** (optional, for Bedrock LLM) — [download here](https://aws.amazon.com/cli/)

---

## 1. Clone and configure

```bash
git clone https://github.com/raja-2002-hub/solar.git
cd solar
```

Copy the environment template and fill in your credentials:

```bash
# macOS/Linux
cp .env.example .env

# Windows CMD
copy .env.example .env
```

Edit `.env` and set your real values for:

```
POSTGRES_USER=solara
POSTGRES_PASSWORD=solara
POSTGRES_DB=solara
AWS_ACCESS_KEY_ID=your-key-here
AWS_SECRET_ACCESS_KEY=your-secret-here
AWS_REGION=ap-southeast-2
LLM_PROVIDER=bedrock
```

---

## 2. Start the backend (API + Database)

```bash
# Build and start everything
make install

# Or if you just want to start (already built)
make up
```

This starts two containers:
- **rag_db** — PostgreSQL with pgvector on port `5432`
- **ai_api** — FastAPI backend on port `8000`

Wait until both are healthy:

```bash
make ps
```

You should see both containers as "running" / "healthy".

---

## 3. Run database migrations

```bash
make db-up-local
```

This runs all 18 Alembic migrations to create the schema.

---

## 4. Ingest data

```bash
# Ingest documents with semantic chunking
make ingest
```

This reads the markdown files and chunked data, generates embeddings, and loads everything into PostgreSQL.

---

## 5. Verify it works

```bash
# Health check
make test

# Try a query
make search-api q="What are the side effects of chemotherapy?"
```

The API is now live at **http://localhost:8000**

Key endpoints:
- `GET  /ai/status` — health check
- `POST /ai/answer` — ask a question (main RAG endpoint)
- `GET  /ai/flags` — view flagged conversations
- API docs at **http://localhost:8000/docs** (Swagger UI)

---

## 6. Start the dashboard (frontend)

The dashboard is a Streamlit app. Run it from your local machine (not inside Docker):

```bash
# Install Streamlit (one time)
pip install streamlit pandas numpy

# Run the dashboard
streamlit run dashboard/streamlit_app_professional.py
```

The dashboard opens at **http://localhost:8501** and connects to the API at `localhost:8000`.

---

## Common commands

| Command | What it does |
|---------|-------------|
| `make up` | Start all services |
| `make down` | Stop services (keep data) |
| `make down-all` | Stop and delete all data |
| `make logs` | Follow API logs |
| `make psql` | Open PostgreSQL shell |
| `make rebuild` | Rebuild API container |
| `make restart` | Restart API |
| `make test` | Run smoke tests |
| `make db-up-local` | Run migrations |
| `make ingest` | Load documents |
| `make db-sanity` | Check DB tables and counts |
| `make search-api q="..."` | Test a query |

---

## Project structure

```
solara-ds-dev/
├── src/solara_ds/          # Core application (RAG chain, retrieval, safety)
├── api/                    # FastAPI routes + Alembic migrations
├── scripts/                # Ingestion, training, evaluation scripts
├── tests/                  # Test suite + Red Team security tests
├── models/                 # Trained ML models (KNN safety + LR classifier)
├── data/
│   ├── markdown/           # Source content (78 cancer council docs)
│   ├── chunked/medium/     # Pre-chunked + embedded data
│   └── eval/               # Evaluation datasets
├── Documentation/          # Architecture and design docs
├── resources/tenants/      # Hospital-specific content (Peter Mac, RCH)
├── dashboard/              # Streamlit evaluation dashboard
├── config/                 # Moderation config
├── db/                     # DB init scripts
├── docker/                 # Dockerfile
├── docker-compose.yaml
├── requirements.txt
├── Makefile
└── README.md
```

---

## Troubleshooting

**Docker won't start?**
- Make sure Docker Desktop is running
- On Windows, enable WSL2 in Docker settings

**Port 5432 already in use?**
- Another PostgreSQL is running locally. Either stop it or change `POSTGRES_PORT` in `.env`

**Port 8000 already in use?**
- Change `API_PORT` in `.env`

**AWS Bedrock errors?**
- Check your AWS credentials in `.env`
- Ensure your IAM user has `bedrock:InvokeModel` permission
- Check the region matches: `ap-southeast-2`

**Streamlit can't connect to API?**
- Make sure `make up` is running first
- Check the API is healthy: `curl http://localhost:8000/ai/status`

**Windows: 'make' not recognized?**
- Install via Chocolatey: `choco install make`
- Or run Docker commands directly: `docker compose up -d`
