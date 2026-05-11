#!/usr/bin/env bash
set -euo pipefail

echo "==> Alembic upgrade on Aurora..."
docker compose exec -T api sh -lc 'cd /app/api && DATABASE_URL="$AURORA_URL" alembic upgrade head'

echo "==> R/W probe writer + read reader..."
docker compose exec -T api sh -lc 'python - << "PY"
import os, psycopg
def dsn(host_env):
    host = os.getenv(host_env)
    user = os.getenv("AURORA_USER", "postgres")
    pw   = os.getenv("AURORA_PASSWORD", "")
    db   = os.getenv("AURORA_DB", "postgres")
    port = os.getenv("AURORA_PORT", "5432")
    ssl  = os.getenv("AURORA_SSLMODE", "require")
    return f"postgresql://{user}:{pw}@{host}:{port}/{db}?sslmode={ssl}"

with psycopg.connect(dsn("AURORA_HOST")) as conn, conn.cursor() as cur:
    cur.execute("CREATE TABLE IF NOT EXISTS poc_probe(id serial PRIMARY KEY, note text)")
    cur.execute("DELETE FROM poc_probe WHERE note=%s", ("hello aurora",))
    cur.execute("INSERT INTO poc_probe(note) VALUES (%s)", ("hello aurora",))
    cur.execute("SELECT count(*) FROM poc_probe")
    print("writer probe_count:", cur.fetchone()[0])

with psycopg.connect(dsn("AURORA_READ_HOST")) as conn, conn.cursor() as cur:
    cur.execute("SELECT count(*) FROM poc_probe")
    print("reader probe_count:", cur.fetchone()[0])

print("✅ Aurora smoketest completed.")
PY'