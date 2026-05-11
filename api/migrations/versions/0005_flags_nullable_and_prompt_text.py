"""
Make flags.session_id nullable, ensure flags.prompt_id is TEXT, and safe backfill.

Revision ID: 0005
Revises: 0004
Create Date: 2025-09-25 06:24:12.971696+10:00
"""

from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = "0005"
down_revision: Union[str, Sequence[str], None] = "0004"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade():
    # 1) flags.session_id -> DROP NOT NULL (idempotent)
    op.execute(
        """
        DO $$
        BEGIN
          IF EXISTS (
            SELECT 1
              FROM information_schema.columns
             WHERE table_name = 'flags'
               AND column_name = 'session_id'
               AND is_nullable = 'NO'
          ) THEN
            ALTER TABLE flags ALTER COLUMN session_id DROP NOT NULL;
          END IF;
        END$$;
        """
    )

    # 2) flags.prompt_id -> ensure TEXT; drop/recreate index if needed (idempotent)
    op.execute(
        """
        DO $$
        BEGIN
          IF EXISTS (
            SELECT 1
              FROM information_schema.columns
             WHERE table_name = 'flags'
               AND column_name = 'prompt_id'
          ) THEN
            -- change type only when not text
            IF EXISTS (
              SELECT 1
                FROM information_schema.columns
               WHERE table_name = 'flags'
                 AND column_name = 'prompt_id'
                 AND data_type <> 'text'
            ) THEN
              IF EXISTS (
                SELECT 1 FROM pg_indexes
                 WHERE tablename='flags' AND indexname='idx_flags_prompt'
              ) THEN
                EXECUTE 'DROP INDEX IF EXISTS idx_flags_prompt';
              END IF;

              ALTER TABLE flags
                ALTER COLUMN prompt_id TYPE text USING prompt_id::text;

              CREATE INDEX IF NOT EXISTS idx_flags_prompt ON flags(prompt_id);
            END IF;
          ELSE
            ALTER TABLE flags ADD COLUMN prompt_id text NULL;
            CREATE INDEX IF NOT EXISTS idx_flags_prompt ON flags(prompt_id);
          END IF;
        END$$;
        """
    )

    # 3) Safe backfill flags.conversation_id <- flags.session_id (only if looks like UUID)
    op.execute(
        r"""
        UPDATE flags f
           SET conversation_id = c.conversation_id
          FROM conversations c
         WHERE f.conversation_id IS NULL
           AND f.session_id IS NOT NULL
           AND f.session_id ~* '^[0-9A-Fa-f]{8}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{12}$'
           AND f.session_id::uuid = c.conversation_id;
        """
    )


def downgrade():
    # Best-effort: set NOT NULL back only if no NULLs (avoid data loss)
    op.execute(
        """
        DO $$
        BEGIN
          IF EXISTS (
            SELECT 1
              FROM information_schema.columns
             WHERE table_name = 'flags'
               AND column_name = 'session_id'
          ) THEN
            IF NOT EXISTS (SELECT 1 FROM flags WHERE session_id IS NULL) THEN
              ALTER TABLE flags ALTER COLUMN session_id SET NOT NULL;
            END IF;
          END IF;
        END$$;
        """
    )
    # We intentionally do not force prompt_id back to UUID to avoid data loss.
