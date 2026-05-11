"""add_hospital_id_to_conversations

Revision ID: 0006
Revises: 0005
Create Date: 2025-10-06 21:17:31.027064+11:00

"""
from typing import Sequence, Union

from alembic import op


# revision identifiers, used by Alembic.
revision: str = '0006'
down_revision: Union[str, Sequence[str], None] = '0005'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("""
    ALTER TABLE conversations
    ADD COLUMN IF NOT EXISTS hospital_id TEXT;
    """)
    op.execute(
    "CREATE INDEX IF NOT EXISTS idx_conversations_hospital ON conversations(hospital_id);"
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS idx_conversations_hospital;")
    # Keep the column for safety; only drop if you need a clean rollback
    # op.execute("ALTER TABLE conversations DROP COLUMN IF EXISTS hospital_id;")
