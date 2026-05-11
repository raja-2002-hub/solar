"""0002_title_column_schema_py.py

Revision ID: 0002
Revises: 0001
Create Date: 2025-09-24 05:30 PM AEST

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0002"
down_revision: Union[str, Sequence[str], None] = "0001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade():
    # Add a nullable 'title' column to 'docs' (idempotent)
    op.execute(
        """
    DO $$
    BEGIN
      IF NOT EXISTS (
        SELECT 1
        FROM information_schema.columns
        WHERE table_name = 'docs' AND column_name = 'title'
      ) THEN
        ALTER TABLE docs ADD COLUMN title TEXT;
      END IF;
    END$$;
    """
    )


def downgrade():
    # Remove the 'title' column (idempotent)
    op.execute(
        """
    DO $$
    BEGIN
      IF EXISTS (
        SELECT 1
        FROM information_schema.columns
        WHERE table_name = 'docs' AND column_name = 'title'
      ) THEN
        ALTER TABLE docs DROP COLUMN title;
      END IF;
    END$$;
    """
    )
