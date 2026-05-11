"""refactor_conversations_messages

Revision ID: 0004
Revises: 0003
Create Date: 2025-09-24 22:32:11.935281+10:00

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "0004"
down_revision: Union[str, Sequence[str], None] = "0003"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade():
    # --- 1) rename tables ---
    op.execute("ALTER TABLE IF EXISTS conversation_sessions RENAME TO conversations;")
    op.execute("ALTER TABLE IF EXISTS conversation_messages RENAME TO messages;")

    # --- 2) rename columns ---
    # conversations.session_id -> conversation_id
    op.execute(
        """
    DO $$
    BEGIN
      IF EXISTS (SELECT 1 FROM information_schema.columns
                 WHERE table_name='conversations' AND column_name='session_id') THEN
        ALTER TABLE conversations RENAME COLUMN session_id TO conversation_id;
      END IF;
    END$$;
    """
    )

    # messages.message_id -> prompt_id
    op.execute(
        """
    DO $$
    BEGIN
      IF EXISTS (SELECT 1 FROM information_schema.columns
                 WHERE table_name='messages' AND column_name='message_id') THEN
        ALTER TABLE messages RENAME COLUMN message_id TO prompt_id;
      END IF;
    END$$;
    """
    )

    # messages.session_id -> conversation_id
    op.execute(
        """
    DO $$
    BEGIN
      IF EXISTS (SELECT 1 FROM information_schema.columns
                 WHERE table_name='messages' AND column_name='session_id') THEN
        ALTER TABLE messages RENAME COLUMN session_id TO conversation_id;
      END IF;
    END$$;
    """
    )

    # --- 3) FK + indexes for messages(conversation_id) ---
    op.execute(
        """
    DO $$
    BEGIN
      BEGIN
        ALTER TABLE messages
          ADD CONSTRAINT messages_conversation_id_fkey
          FOREIGN KEY (conversation_id)
          REFERENCES conversations(conversation_id)
          ON DELETE CASCADE;
      EXCEPTION WHEN duplicate_object THEN
        -- ignore
      END;
    END$$;
    """
    )
    op.execute(
        """
      CREATE INDEX IF NOT EXISTS idx_messages_conversation_created_asc
        ON messages (conversation_id, created_at ASC);
    """
    )
    op.execute(
        """
      CREATE INDEX IF NOT EXISTS idx_messages_conversation_created_desc
        ON messages (conversation_id, created_at DESC);
    """
    )

    # --- 4) replace trigger/function/view for conversation naming ---
    op.execute(
        """
    CREATE OR REPLACE FUNCTION trg_bump_conversation_last_activity()
    RETURNS trigger LANGUAGE plpgsql AS $$
    DECLARE
      v_new_ts timestamptz := COALESCE(NEW.created_at, now());
    BEGIN
      UPDATE conversations s
         SET last_activity = v_new_ts
       WHERE s.conversation_id = NEW.conversation_id
         AND COALESCE(s.last_activity, '-infinity'::timestamptz) < v_new_ts;
      RETURN NEW;
    END;
    $$;
    """
    )
    op.execute("DROP TRIGGER IF EXISTS t_messages_touch_session ON messages;")
    op.execute(
        """
    CREATE TRIGGER t_messages_touch_conversation
    AFTER INSERT ON messages
    FOR EACH ROW EXECUTE FUNCTION trg_bump_conversation_last_activity();
    """
    )

    op.execute("DROP VIEW IF EXISTS conversation_sessions_expired;")
    op.execute(
        """
    CREATE OR REPLACE VIEW conversations_expired AS
    SELECT *
      FROM conversations
     WHERE (expires_at IS NOT NULL AND expires_at < now())
        OR (expires_at IS NULL AND last_activity < now() - interval '30 days');
    """
    )

    op.execute("DROP FUNCTION IF EXISTS mark_sessions_expired(interval);")
    op.execute(
        """
    CREATE OR REPLACE FUNCTION mark_conversations_expired(ttl_interval interval)
    RETURNS integer
    LANGUAGE sql AS $$
      WITH upd AS (
        UPDATE conversations
           SET status = 'expired'
         WHERE status = 'active'
           AND ( (expires_at IS NOT NULL AND expires_at < now())
                 OR (expires_at IS NULL AND last_activity < now() - ttl_interval) )
         RETURNING 1
      )
      SELECT COUNT(*) FROM upd;
    $$;
    """
    )

    op.execute("DROP FUNCTION IF EXISTS delete_expired_sessions(interval);")
    op.execute(
        """
    CREATE OR REPLACE FUNCTION delete_expired_conversations(grace_interval interval)
    RETURNS integer
    LANGUAGE sql AS $$
      WITH del AS (
        DELETE FROM conversations s
         WHERE s.status = 'expired'
           AND COALESCE(s.expires_at, s.last_activity) < now() - grace_interval
         RETURNING 1
      )
      SELECT COUNT(*) FROM del;
    $$;
    """
    )

    # --- 5) sessions table for auth (short-lived) ---
    op.execute(
        """
    CREATE TABLE IF NOT EXISTS sessions (
      session_id  uuid PRIMARY KEY DEFAULT gen_random_uuid(),
      user_id     text NOT NULL,
      created_at  timestamptz NOT NULL DEFAULT now(),
      expires_at  timestamptz NOT NULL
    );
    """
    )
    op.execute(
        """
      CREATE INDEX IF NOT EXISTS idx_sessions_user_expires
        ON sessions(user_id, expires_at);
    """
    )

    # --- 6) flags migration: add columns + backfill ---
    op.execute("ALTER TABLE flags ADD COLUMN IF NOT EXISTS conversation_id uuid NULL;")
    op.execute("ALTER TABLE flags ADD COLUMN IF NOT EXISTS prompt_id uuid NULL;")

    op.execute(
        """
    UPDATE flags f
       SET conversation_id = c.conversation_id
      FROM conversations c
     WHERE f.conversation_id IS NULL
       AND f.session_id IS NOT NULL
       AND f.session_id::uuid = c.conversation_id;
    """
    )

    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_flags_conversation ON flags(conversation_id);"
    )
    op.execute("CREATE INDEX IF NOT EXISTS idx_flags_prompt ON flags(prompt_id);")


def downgrade():
    # indexes on flags
    op.execute("DROP INDEX IF EXISTS idx_flags_prompt;")
    op.execute("DROP INDEX IF EXISTS idx_flags_conversation;")
    # (ไม่ดรอปคอลัมน์ flags เพื่อกัน data loss)

    # sessions table
    op.execute("DROP TABLE IF EXISTS sessions;")

    # views/functions
    op.execute("DROP FUNCTION IF EXISTS delete_expired_conversations(interval);")
    op.execute("DROP FUNCTION IF EXISTS mark_conversations_expired(interval);")
    op.execute("DROP VIEW IF EXISTS conversations_expired;")

    # triggers
    op.execute("DROP TRIGGER IF EXISTS t_messages_touch_conversation ON messages;")
    op.execute("DROP FUNCTION IF EXISTS trg_bump_conversation_last_activity();")

    # rename columns back (best-effort)
    op.execute(
        """
    DO $$
    BEGIN
      IF EXISTS (SELECT 1 FROM information_schema.columns
                 WHERE table_name='messages' AND column_name='conversation_id') THEN
        ALTER TABLE messages RENAME COLUMN conversation_id TO session_id;
      END IF;
      IF EXISTS (SELECT 1 FROM information_schema.columns
                 WHERE table_name='messages' AND column_name='prompt_id') THEN
        ALTER TABLE messages RENAME COLUMN prompt_id TO message_id;
      END IF;
    END$$;
    """
    )
    op.execute(
        """
    DO $$
    BEGIN
      IF EXISTS (SELECT 1 FROM information_schema.columns
                 WHERE table_name='conversations' AND column_name='conversation_id') THEN
        ALTER TABLE conversations RENAME COLUMN conversation_id TO session_id;
      END IF;
    END$$;
    """
    )

    # rename tables back
    op.execute("ALTER TABLE IF EXISTS messages RENAME TO conversation_messages;")
    op.execute("ALTER TABLE IF EXISTS conversations RENAME TO conversation_sessions;")
