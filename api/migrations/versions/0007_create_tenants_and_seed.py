"""“create_tenants_and_seed”

Revision ID: 0007
Revises: 0006
Create Date: 2025-10-06 21:19:00.085750+11:00

"""

from typing import Sequence, Union

from alembic import op


# revision identifiers, used by Alembic.
revision: str = "0007"
down_revision: Union[str, Sequence[str], None] = "0006"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS tenants (
        tenant_id TEXT PRIMARY KEY,
        display_name TEXT,
        status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active','inactive')),
        region TEXT,
        created_at timestamptz NOT NULL DEFAULT now()
        );
        """
    )

    # Seed from docs and conversations if any present
    op.execute(
        """
        INSERT INTO tenants(tenant_id)
        SELECT DISTINCT hospital_id FROM docs WHERE hospital_id IS NOT NULL
        ON CONFLICT DO NOTHING;
        """
    )
    op.execute(
        """
        INSERT INTO tenants(tenant_id)
        SELECT DISTINCT hospital_id FROM conversations WHERE hospital_id IS NOT NULL
        ON CONFLICT DO NOTHING;
        """
    )
    op.execute("CREATE INDEX IF NOT EXISTS idx_tenants_status ON tenants(status);")


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS idx_tenants_status;")
    op.execute("DROP TABLE IF EXISTS tenants;")
