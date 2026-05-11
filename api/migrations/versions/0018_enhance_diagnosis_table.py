"""enhance_diagnosis_table

Revision ID: 0018
Revises: 0017
Create Date: 2025-10-23 00:00:03.000000+11:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '0018'
down_revision: Union[str, Sequence[str], None] = '0017'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Add doctor_id, tenant_id, and diagnosis_date columns to diagnosis table."""
    # Add new columns
    op.execute(
        """
        ALTER TABLE diagnosis
        ADD COLUMN IF NOT EXISTS doctor_id uuid REFERENCES doctors(doctor_id) ON DELETE SET NULL,
        ADD COLUMN IF NOT EXISTS tenant_id TEXT REFERENCES tenants(tenant_id) ON DELETE SET NULL,
        ADD COLUMN IF NOT EXISTS diagnosis_date timestamptz NOT NULL DEFAULT now();
        """
    )

    # Create indexes for new columns
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_diagnosis_doctor ON diagnosis(doctor_id);"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_diagnosis_tenant ON diagnosis(tenant_id);"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_diagnosis_date ON diagnosis(diagnosis_date DESC);"
    )


def downgrade() -> None:
    """Remove enhanced columns and indexes from diagnosis table."""
    op.execute("DROP INDEX IF EXISTS idx_diagnosis_date;")
    op.execute("DROP INDEX IF EXISTS idx_diagnosis_tenant;")
    op.execute("DROP INDEX IF EXISTS idx_diagnosis_doctor;")
    op.execute(
        """
        ALTER TABLE diagnosis
        DROP COLUMN IF EXISTS diagnosis_date,
        DROP COLUMN IF EXISTS tenant_id,
        DROP COLUMN IF EXISTS doctor_id;
        """
    )
