from __future__ import annotations
import os
from alembic import context
from sqlalchemy import engine_from_config, pool

# No ORM metadata right now
target_metadata = None


def _normalize_sqlalchemy_url(u: str) -> str:
    """
    Alembic/SQLAlchemy needs driver specific when we didn't install psycopg2
    convert 'postgresql://' -> 'postgresql+psycopg://' only in Alembic
    """
    if u and u.startswith("postgresql://"):
        return "postgresql+psycopg://" + u[len("postgresql://") :]
    return u


def get_url() -> str:
    url = (
        os.getenv("DATABASE_URL")
        or os.getenv("AURORA_URL")
        or os.getenv("LOCAL_DATABASE_URL")
    )
    if not url:
        raise RuntimeError(
            "No DATABASE_URL / AURORA_URL / LOCAL_DATABASE_URL set for Alembic."
        )
    return _normalize_sqlalchemy_url(url)


def run_migrations_offline() -> None:
    url = get_url()
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    url = get_url()
    # use key 'sqlalchemy.url' with prefix 'sqlalchemy.' to match engine_from_config
    connectable = engine_from_config(
        {"sqlalchemy.url": url},
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    with connectable.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata)
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
