"""create_doctor_patient_table

Revision ID: 0016
Revises: 0015
Create Date: 2025-10-23 00:00:01.000000+11:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '0016'
down_revision: Union[str, Sequence[str], None] = '0015'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Create doctor_patient relationship table (many-to-many)."""
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS doctor_patient (
            doctor_patient_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            doctor_id uuid NOT NULL REFERENCES doctors(doctor_id) ON DELETE CASCADE,
            patient_id uuid NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
            tenant_id TEXT NOT NULL REFERENCES tenants(tenant_id) ON DELETE CASCADE,
            relationship_type TEXT NOT NULL DEFAULT 'primary'
                CHECK (relationship_type IN ('primary', 'consulting', 'transferred', 'historical')),
            start_date timestamptz NOT NULL DEFAULT now(),
            end_date timestamptz NULL,
            status TEXT NOT NULL DEFAULT 'active'
                CHECK (status IN ('active', 'inactive')),
            notes TEXT,
            created_at timestamptz NOT NULL DEFAULT now(),
            UNIQUE (doctor_id, patient_id, tenant_id, relationship_type)
        );
        """
    )

    # Create indexes for efficient queries
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_doctor_patient_doctor ON doctor_patient(doctor_id);"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_doctor_patient_patient ON doctor_patient(patient_id);"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_doctor_patient_tenant ON doctor_patient(tenant_id);"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_doctor_patient_status ON doctor_patient(status);"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_doctor_patient_dates ON doctor_patient(start_date, end_date);"
    )


def downgrade() -> None:
    """Drop doctor_patient table and its indexes."""
    op.execute("DROP INDEX IF EXISTS idx_doctor_patient_dates;")
    op.execute("DROP INDEX IF EXISTS idx_doctor_patient_status;")
    op.execute("DROP INDEX IF EXISTS idx_doctor_patient_tenant;")
    op.execute("DROP INDEX IF EXISTS idx_doctor_patient_patient;")
    op.execute("DROP INDEX IF EXISTS idx_doctor_patient_doctor;")
    op.execute("DROP TABLE IF EXISTS doctor_patient;")
