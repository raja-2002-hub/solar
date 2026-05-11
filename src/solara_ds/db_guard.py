from __future__ import annotations
import os
import re
import threading
from typing import Any, Optional, Iterator
from contextlib import contextmanager

import psycopg
from pgvector.psycopg import register_vector
from .redaction import redact_payload

__all__ = [
    "get_db_url",
    "open_conn",
    "get_db_connection",
    "connect_direct",
    "redact_for_db",
    "AuroraConnection",
    "tenant_context",
]


_SCHEMA_INITIALIZED = False
_SCHEMA_LOCK = threading.RLock()


def _aurora_dsn_from_parts() -> Optional[str]:
    host = os.getenv("AURORA_HOST")
    db = os.getenv("AURORA_DB")
    user = os.getenv("AURORA_USER")
    pw = os.getenv("AURORA_PASSWORD")
    port = os.getenv("AURORA_PORT") or "5432"
    sslmode = os.getenv("AURORA_SSLMODE") or "require"
    if not (host and db and user and pw):
        return None
    return f"postgresql://{user}:{pw}@{host}:{port}/{db}?sslmode={sslmode}"


def get_db_url() -> str:
    """
    Resolve DB URL strictly from DB_MODE:
      - DB_MODE=aurora -> AURORA_URL or AURORA_* parts
      - DB_MODE=local  -> LOCAL_DATABASE_URL
    """
    db_mode = (os.getenv("DB_MODE") or "local").strip().lower()

    if db_mode == "aurora":
        aurora = os.getenv("AURORA_URL") or _aurora_dsn_from_parts()
        if not aurora:
            raise RuntimeError(
                "Aurora selected but AURORA_URL or AURORA_* envs are not set"
            )
        return aurora

    # local/dev
    url = os.getenv("LOCAL_DATABASE_URL")
    if not url:
        # sensible default for local tests
        url = "postgresql://raguser:ragpass@localhost:5432/rag"

    # Only rewrite @db: to @localhost: when running OUTSIDE Docker
    # (for local pytest). Inside Docker, keep @db: as-is.
    import pathlib
    running_in_docker = pathlib.Path("/.dockerenv").exists()

    if not running_in_docker:
        # if someone passed @db:..., rewrite to @localhost:... (common outside docker)
        try:
            import re as _re
            url = _re.sub(r"@db:(?=\d)", "@localhost:", url)
        except Exception:
            pass

    return url


def _connect_with_fallback(url: str, **kwargs) -> psycopg.Connection:
    try:
        return psycopg.connect(url, **kwargs)
    except Exception as e:
        if isinstance(e, psycopg.OperationalError) and ("@db:" in url or "@rag_db:" in url):
            alt = re.sub(r"@(db|rag_db):", "@localhost:", url)
            return psycopg.connect(alt, **kwargs)
        raise


def _run_schema_setup(conn: "psycopg.Connection") -> None:
    with conn.cursor() as cur:
        cur.execute("CREATE EXTENSION IF NOT EXISTS pgcrypto;")

        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS tenants (
                tenant_id TEXT PRIMARY KEY,
                display_name TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'active',
                created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
            );
            """
        )

        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS users (
                user_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
                email TEXT NOT NULL,
                password_hash TEXT NOT NULL,
                display_name TEXT,
                hospital_id TEXT REFERENCES tenants(tenant_id) ON DELETE SET NULL,
                created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
            );
            """
        )
        cur.execute("CREATE UNIQUE INDEX IF NOT EXISTS users_email_key ON users(email);")
        cur.execute("CREATE INDEX IF NOT EXISTS idx_users_hospital_id ON users(hospital_id);")

        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS diagnosis (
                diagnosis_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
                user_id UUID NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
                diagnosis_text TEXT NOT NULL,
                symptoms TEXT,
                prescribed_treatment TEXT,
                notes TEXT,
                created_by TEXT,
                doctor_id TEXT,
                tenant_id TEXT,
                diagnosis_date TIMESTAMPTZ,
                created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
            );
            """
        )
        cur.execute("CREATE INDEX IF NOT EXISTS idx_diagnosis_user_id ON diagnosis(user_id);")
        cur.execute("CREATE INDEX IF NOT EXISTS idx_diagnosis_created_at ON diagnosis(created_at);")

        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS conversations (
                conversation_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
                user_id UUID REFERENCES users(user_id) ON DELETE CASCADE,
                status TEXT NOT NULL DEFAULT 'active',
                created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                last_activity TIMESTAMPTZ NOT NULL DEFAULT NOW()
            );
            """
        )

        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS messages (
                prompt_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
                conversation_id UUID REFERENCES conversations(conversation_id) ON DELETE CASCADE,
                role TEXT NOT NULL,
                content TEXT NOT NULL,
                created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
            );
            """
        )
        cur.execute("CREATE INDEX IF NOT EXISTS idx_messages_conversation_id ON messages(conversation_id);")

        cur.execute(
            """
            CREATE OR REPLACE FUNCTION set_row_updated_at()
            RETURNS TRIGGER AS $$
            BEGIN
                NEW.updated_at = NOW();
                RETURN NEW;
            END;
            $$ LANGUAGE plpgsql;
            """
        )

        for trigger_name, table_name in (
            ("users_set_updated_at", "users"),
            ("diagnosis_set_updated_at", "diagnosis"),
            ("conversations_set_updated_at", "conversations"),
        ):
            cur.execute(
                f"""
                DO $$
                BEGIN
                    IF NOT EXISTS (SELECT 1 FROM pg_trigger WHERE tgname = '{trigger_name}') THEN
                        CREATE TRIGGER {trigger_name}
                        BEFORE UPDATE ON {table_name}
                        FOR EACH ROW
                        EXECUTE FUNCTION set_row_updated_at();
                    END IF;
                END;
                $$;
                """
            )

    if not conn.autocommit:
        conn.commit()


def _ensure_schema_initialized(conn: Optional["psycopg.Connection"] = None, url: Optional[str] = None) -> None:
    global _SCHEMA_INITIALIZED
    if _SCHEMA_INITIALIZED:
        return

    with _SCHEMA_LOCK:
        if _SCHEMA_INITIALIZED:
            return

        close_conn = False
        target_conn = conn

        if target_conn is None:
            if not url:
                url = get_db_url()
            target_conn = _connect_with_fallback(url, autocommit=True)
            close_conn = True

        try:
            _run_schema_setup(target_conn)
            _SCHEMA_INITIALIZED = True
        finally:
            if close_conn:
                target_conn.close()


@contextmanager
def open_conn(autocommit: bool = False) -> Iterator[psycopg.Connection]:
    """Open psycopg connection and ensure pgvector adapter.
    Test-friendly: when DB_MODE=local and hostname 'db' is not resolvable,
    retry with 'localhost' (common when running pytest outside docker).
    """
    url = get_db_url()
    conn = _connect_with_fallback(url, autocommit=autocommit)
    try:
        _ensure_schema_initialized(conn=conn)
        register_vector(conn)
        yield conn
    finally:
        conn.close()


# Alias for backwards compatibility and convenience
get_db_connection = open_conn


def connect_direct(url: Optional[str] = None, **kwargs) -> psycopg.Connection:
    """Connect to the database with schema bootstrap and fallback handling."""
    final_url = url or get_db_url()
    conn = _connect_with_fallback(final_url, **kwargs)
    _ensure_schema_initialized(conn=conn)
    register_vector(conn)
    return conn


@contextmanager
def tenant_context(conn: "psycopg.Connection", hospital_id: Optional[str]):
    """
    Set app.tenant_id for the current transaction so that RLS is automatically applied.
    To be used together with `with conn.transaction():`
    """
    from psycopg import sql

    hid = (hospital_id or "").strip()
    with conn.cursor() as cur:
        if hid:
            # IMPORTANT: Postgres does not support bind parameters with SET LOCAL → must use sql.Literal
            cur.execute(
                sql.SQL("SET LOCAL app.tenant_id = {}").format(sql.Literal(hid))
            )
        else:
            # Clear within the current transaction scope
            cur.execute("SET LOCAL app.tenant_id TO DEFAULT;")
    try:
        yield
    finally:
        # No need to reset again because SET LOCAL is scoped only within this transaction
        pass


def redact_for_db(rec: Any) -> Any:
    return redact_payload(rec)


class AuroraConnection:
    def __init__(self, autocommit: bool = True) -> None:
        self.autocommit = autocommit

    def cursor(self):
        os.environ["DB_MODE"] = "aurora"
        from psycopg.rows import dict_row

        conn = psycopg.connect(get_db_url(), autocommit=self.autocommit)
        register_vector(conn)
        return conn.cursor(row_factory=dict_row)

    def test_connection(self) -> dict:
        os.environ["DB_MODE"] = "aurora"
        from psycopg.rows import dict_row

        with open_conn(autocommit=True) as conn:
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute("SELECT version();")
                row = cur.fetchone()
                if not row:
                    raise RuntimeError("version() returned no row")
                ver = row["version"] if isinstance(row, dict) else row[0]
                cur.execute("CREATE EXTENSION IF NOT EXISTS vector;")
                cur.execute(
                    "SELECT extversion FROM pg_extension WHERE extname='vector';"
                )
                row2 = cur.fetchone()
                pgvector_ok = bool(
                    row2
                    and (
                        (row2.get("extversion") if isinstance(row2, dict) else row2[0])
                        is not None
                    )
                )
        return {"ok": True, "version": ver, "pgvector": pgvector_ok}
