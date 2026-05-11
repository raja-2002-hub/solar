"""add_diagnosis_table

Revision ID: 0014
Revises: 0013
Create Date: 2025-10-21 11:32:44.703034+11:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '0014'
down_revision: Union[str, Sequence[str], None] = '0013'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Create diagnosis table for pre-populated patient diagnosis and symptom data."""
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS diagnosis (
            diagnosis_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            user_id uuid NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
            diagnosis_text TEXT NOT NULL,
            symptoms TEXT,
            prescribed_treatment TEXT,
            notes TEXT,
            created_by TEXT,
            created_at timestamptz NOT NULL DEFAULT now(),
            updated_at timestamptz NOT NULL DEFAULT now()
        );
        """
    )

    # Create index on user_id for fast lookup of user's diagnosis history
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_diagnosis_user_id ON diagnosis(user_id);"
    )

    # Create index on created_at for chronological queries
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_diagnosis_created_at ON diagnosis(created_at DESC);"
    )


def downgrade() -> None:
    """Drop diagnosis table and its indexes."""
    op.execute("DROP INDEX IF EXISTS idx_diagnosis_created_at;")
    op.execute("DROP INDEX IF EXISTS idx_diagnosis_user_id;")
    op.execute("DROP TABLE IF EXISTS diagnosis;")
