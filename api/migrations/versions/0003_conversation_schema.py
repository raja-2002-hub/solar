"""0003_conversation_schema.py

Revision ID: 0003
Revises: 0002
Create Date: 2025-09-24 05:36 PM AEST

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = '0003'
down_revision: Union[str, Sequence[str], None] = '0002'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

def upgrade():
    # Ensure pgcrypto (for gen_random_uuid) exists (idempotent)
    op.execute("CREATE EXTENSION IF NOT EXISTS pgcrypto;")

    # 1) conversation_sessions
    op.execute("""
        CREATE TABLE IF NOT EXISTS conversation_sessions (
          session_id     uuid PRIMARY KEY DEFAULT gen_random_uuid(),
          user_id        text NULL,
          status         text NOT NULL DEFAULT 'active' CHECK (status IN ('active','expired','closed')),
          created_at     timestamptz NOT NULL DEFAULT now(),
          last_activity  timestamptz NOT NULL DEFAULT now(),
          expires_at     timestamptz NULL
        );
    """)

    op.execute("""
        CREATE INDEX IF NOT EXISTS idx_sessions_user_created_at
          ON conversation_sessions (user_id, created_at DESC);
    """)
    op.execute("""
        CREATE INDEX IF NOT EXISTS idx_sessions_last_activity
          ON conversation_sessions (last_activity DESC);
    """)
    op.execute("""
        CREATE INDEX IF NOT EXISTS idx_sessions_expires_at
          ON conversation_sessions (expires_at);
    """)

    # 2) conversation_messages
    op.execute("""
        CREATE TABLE IF NOT EXISTS conversation_messages (
          message_id       uuid PRIMARY KEY DEFAULT gen_random_uuid(),
          session_id       uuid NOT NULL REFERENCES conversation_sessions(session_id) ON DELETE CASCADE,
          role             text NOT NULL CHECK (role IN ('user', 'assistant', 'system')),
          content          text NOT NULL,
          token_estimated  integer NULL,
          created_at       timestamptz NOT NULL DEFAULT now()
        );
    """)
    op.execute("""
        CREATE INDEX IF NOT EXISTS idx_messages_session_created_asc
          ON conversation_messages (session_id, created_at ASC);
    """)
    op.execute("""
        CREATE INDEX IF NOT EXISTS idx_messages_session_created_desc
          ON conversation_messages (session_id, created_at DESC);
    """)

    # 3) Trigger function + trigger to bump last_activity
    op.execute("""
        CREATE OR REPLACE FUNCTION trg_bump_session_last_activity()
        RETURNS trigger LANGUAGE plpgsql AS $$
        DECLARE
          v_new_ts timestamptz := COALESCE(NEW.created_at, now());
        BEGIN
          UPDATE conversation_sessions s
             SET last_activity = v_new_ts
           WHERE s.session_id = NEW.session_id
             AND COALESCE(s.last_activity, '-infinity'::timestamptz) < v_new_ts;
          RETURN NEW;
        END;
        $$;
    """)
    op.execute("""
        DROP TRIGGER IF EXISTS t_messages_touch_session ON conversation_messages;
    """)
    op.execute("""
        CREATE TRIGGER t_messages_touch_session
        AFTER INSERT ON conversation_messages
        FOR EACH ROW EXECUTE FUNCTION trg_bump_session_last_activity();
    """)

    # 4) View + maintenance functions
    op.execute("""
        CREATE OR REPLACE VIEW conversation_sessions_expired AS
        SELECT *
          FROM conversation_sessions
         WHERE (expires_at IS NOT NULL AND expires_at < now())
            OR (expires_at IS NULL AND last_activity < now() - interval '30 days');
    """)

    op.execute("""
        CREATE OR REPLACE FUNCTION mark_sessions_expired(ttl_interval interval)
        RETURNS integer
        LANGUAGE sql AS $$
          WITH upd AS (
            UPDATE conversation_sessions
               SET status = 'expired'
             WHERE status = 'active'
               AND ( (expires_at IS NOT NULL AND expires_at < now())
                     OR (expires_at IS NULL AND last_activity < now() - ttl_interval) )
             RETURNING 1
          )
          SELECT COUNT(*) FROM upd;
        $$;
    """)

    op.execute("""
        CREATE OR REPLACE FUNCTION delete_expired_sessions(grace_interval interval)
        RETURNS integer
        LANGUAGE sql AS $$
          WITH del AS (
            DELETE FROM conversation_sessions s
             WHERE s.status = 'expired'
               AND COALESCE(s.expires_at, s.last_activity) < now() - grace_interval
             RETURNING 1
          )
          SELECT COUNT(*) FROM del;
        $$;
    """)


def downgrade():
    # Drop dependent objects in reverse order of dependency

    # 4) Maintenance functions + view
    op.execute("DROP FUNCTION IF EXISTS delete_expired_sessions(interval);")
    op.execute("DROP FUNCTION IF EXISTS mark_sessions_expired(interval);")
    op.execute("DROP VIEW IF EXISTS conversation_sessions_expired;")

    # 3) Trigger + trigger function
    op.execute("DROP TRIGGER IF EXISTS t_messages_touch_session ON conversation_messages;")
    op.execute("DROP FUNCTION IF EXISTS trg_bump_session_last_activity();")

    # 2) messages table (drops its indexes automatically)
    op.execute("DROP TABLE IF EXISTS conversation_messages;")

    # 1) sessions table (drops its indexes automatically)
    op.execute("DROP TABLE IF EXISTS conversation_sessions;")

    # Note: we do NOT drop the pgcrypto extension on downgrade,
    # because other parts of the app may rely on it.
