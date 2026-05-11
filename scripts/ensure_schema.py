from __future__ import annotations
import os
from pathlib import Path
import psycopg
from alembic.config import Config
from alembic import command

ALEMBIC_INI_CANDIDATES = [
    "/app/api/alembic.ini",
    str(Path(__file__).resolve().parents[1] / "api" / "alembic.ini"),
]


def _alembic_ini_path() -> str:
    for p in ALEMBIC_INI_CANDIDATES:
        if Path(p).is_file():
            return p
    raise RuntimeError(
        "alembic.ini not found (tried: %s)" % ", ".join(ALEMBIC_INI_CANDIDATES)
    )


def table_exists(url: str, table: str) -> bool:
    with psycopg.connect(url) as c, c.cursor() as cur:
        cur.execute(
            """
            SELECT 1
            FROM information_schema.tables
            WHERE table_schema='public' AND table_name=%s
        """,
            (table,),
        )
        return cur.fetchone() is not None


def ensure_schema(url: str) -> None:
    """If core tables missing, run Alembic upgrade head against given URL."""
    have_docs = table_exists(url, "docs")
    have_chunks_semantic = table_exists(url, "chunks_semantic")
    have_flags = table_exists(url, "flags")
    have_conversations = table_exists(url, "conversations")
    have_messages = table_exists(url, "messages")

    if (
        have_docs
        and have_chunks_semantic
        and have_flags
        and have_conversations
        and have_messages
    ):
        return

    ini = _alembic_ini_path()
    cfg = Config(ini)
    cfg.set_main_option("sqlalchemy.url", url)
    command.upgrade(cfg, "head")
