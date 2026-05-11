"""create_patient_tenant_table

Revision ID: 0017
Revises: 0016
Create Date: 2025-10-23 00:00:02.000000+11:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '0017'
down_revision: Union[str, Sequence[str], None] = '0016'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Create patient_tenant relationship table (many-to-many)."""
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS patient_tenant (
            patient_tenant_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            patient_id uuid NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
            tenant_id TEXT NOT NULL REFERENCES tenants(tenant_id) ON DELETE CASCADE,
            first_visit timestamptz NOT NULL DEFAULT now(),
            last_visit timestamptz NULL,
            visit_count INTEGER NOT NULL DEFAULT 1,
            status TEXT NOT NULL DEFAULT 'active'
                CHECK (status IN ('active', 'transferred', 'discharged')),
            medical_record_number TEXT,
            notes TEXT,
            created_at timestamptz NOT NULL DEFAULT now(),
            updated_at timestamptz NOT NULL DEFAULT now(),
            UNIQUE (patient_id, tenant_id)
        );
        """
    )

    # Create indexes for efficient queries
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_patient_tenant_patient ON patient_tenant(patient_id);"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_patient_tenant_tenant ON patient_tenant(tenant_id);"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_patient_tenant_status ON patient_tenant(status);"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_patient_tenant_last_visit ON patient_tenant(last_visit DESC);"
    )


def downgrade() -> None:
    """Drop patient_tenant table and its indexes."""
    op.execute("DROP INDEX IF EXISTS idx_patient_tenant_last_visit;")
    op.execute("DROP INDEX IF EXISTS idx_patient_tenant_status;")
    op.execute("DROP INDEX IF EXISTS idx_patient_tenant_tenant;")
    op.execute("DROP INDEX IF EXISTS idx_patient_tenant_patient;")
    op.execute("DROP TABLE IF EXISTS patient_tenant;")
