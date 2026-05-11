import os
import pytest
import psycopg

pytestmark = pytest.mark.skipif(
    os.getenv("DB_MODE") != "aurora",
    reason="Set DB_MODE=aurora to run Aurora tests.",
)


def _dsn() -> str:
    url = os.getenv("AURORA_URL")
    if url:
        return url
    host = os.getenv("AURORA_HOST")
    if not host:
        pytest.skip("AURORA_URL or AURORA_HOST must be set for Aurora tests")
    db = os.getenv("AURORA_DB", "postgres")
    user = os.getenv("AURORA_USER", "postgres")
    pw = os.getenv("AURORA_PASSWORD", "")
    port = os.getenv("AURORA_PORT", "5432")
    ssl = os.getenv("AURORA_SSLMODE", "require")
    return f"postgresql://{user}:{pw}@{host}:{port}/{db}?sslmode={ssl}"


def test_aurora_basic_and_pgvector():
    dsn = _dsn()
    with psycopg.connect(dsn) as conn, conn.cursor() as cur:
        cur.execute("SELECT current_setting('server_version')")
        row = cur.fetchone()
        assert row is not None, "server_version query returned no row"
        ver = row[0]
        assert (
            isinstance(ver, str) and ver.strip()
        ), "server_version should be non-empty"

        cur.execute(
            "SELECT extname, extversion FROM pg_extension WHERE extname='vector'"
        )
        row = cur.fetchone()
        assert (
            row is not None
        ), "pgvector extension must be installed (CREATE EXTENSION vector)"
