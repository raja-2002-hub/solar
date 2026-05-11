"""create_doctors_table

Revision ID: 0015
Revises: 0014
Create Date: 2025-10-23 00:00:00.000000+11:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '0015'
down_revision: Union[str, Sequence[str], None] = '0014'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Create doctors table for healthcare providers."""
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS doctors (
            doctor_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            email TEXT NOT NULL UNIQUE,
            password_hash TEXT NOT NULL,
            display_name TEXT NOT NULL,
            tenant_id TEXT NOT NULL REFERENCES tenants(tenant_id) ON DELETE RESTRICT,
            specialty TEXT,
            license_number TEXT,
            phone TEXT,
            status TEXT NOT NULL DEFAULT 'active'
                CHECK (status IN ('active', 'inactive', 'suspended')),
            created_at timestamptz NOT NULL DEFAULT now(),
            updated_at timestamptz NOT NULL DEFAULT now()
        );
        """
    )

    # Create indexes for efficient queries
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_doctors_tenant ON doctors(tenant_id);"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_doctors_email ON doctors(email);"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_doctors_status ON doctors(status);"
    )


def downgrade() -> None:
    """Drop doctors table and its indexes."""
    op.execute("DROP INDEX IF EXISTS idx_doctors_status;")
    op.execute("DROP INDEX IF EXISTS idx_doctors_email;")
    op.execute("DROP INDEX IF EXISTS idx_doctors_tenant;")
    op.execute("DROP TABLE IF EXISTS doctors;")
