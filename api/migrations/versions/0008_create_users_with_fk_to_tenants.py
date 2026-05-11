"""“create_users_with_fk_to_tenants”

Revision ID: 0008
Revises: 0007
Create Date: 2025-10-06 21:19:06.489729+11:00

"""

from typing import Sequence, Union

from alembic import op


# revision identifiers, used by Alembic.
revision: str = "0008"
down_revision: Union[str, Sequence[str], None] = "0007"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS pgcrypto;")
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS users (
        user_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
        email TEXT NOT NULL,
        password_hash TEXT NOT NULL,
        display_name TEXT,
        hospital_id TEXT REFERENCES tenants(tenant_id),
        created_at timestamptz NOT NULL DEFAULT now(),
        UNIQUE (email, hospital_id)
        );
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_users_email_hospital ON users(email, hospital_id);"
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS idx_users_email_hospital;")
    op.execute("DROP TABLE IF EXISTS users;")
