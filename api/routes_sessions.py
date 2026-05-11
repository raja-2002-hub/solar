from uuid import uuid4
from datetime import datetime, timedelta
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from typing import Optional, List

from src.solara_ds.memory import ConversationSession
from src.solara_ds.db_guard import get_db_url
import re, psycopg
from pgvector.psycopg import register_vector

router = APIRouter()


class SessionCreateRequest(BaseModel):
    user_id: Optional[str] = None
    initial_message: Optional[str] = None
    expires_in_days: int = Field(default=30, ge=1, le=365)


class SessionCreateResponse(BaseModel):
    session_id: str
    user_id: Optional[str] = None
    created_at: str
    expires_at: str


class SessionInfoResponse(BaseModel):
    session_id: str
    user_id: Optional[str] = None
    status: str
    message_count: int
    created_at: str
    last_activity: str
    expires_at: Optional[str] = None


class SessionMessage(BaseModel):
    role: str
    content: str
    timestamp: str


class SessionHistoryResponse(BaseModel):
    session_id: str
    messages: List[SessionMessage]
    total_messages: int


class SessionCloseResponse(BaseModel):
    session_id: str
    status: str
    closed_at: str


async def get_db_connection():
    """Open/close DB connection per request.
    Test-friendly: if hostname 'db' cannot be resolved (outside Docker),
    transparently retry with 'localhost'. Also honours DATABASE_URL if set.
    """
    db_url = get_db_url()
    try:
        conn = psycopg.connect(db_url)
    except Exception as e:
        # common on pytest outside docker: host 'db' not known
        if isinstance(e, psycopg.OperationalError) and "@db:" in db_url:
            alt = re.sub(r"@db:(?=\d)", "@localhost:", db_url)
            conn = psycopg.connect(alt)
        else:
            raise
    register_vector(conn)
    try:
        yield conn
    finally:
        conn.close()


@router.post("/sessions", response_model=SessionCreateResponse)
async def create_session(
    request: SessionCreateRequest, conn=Depends(get_db_connection)
):
    try:
        session_id = str(uuid4())
        expires_at = datetime.now() + timedelta(days=request.expires_in_days)

        # NEW schema: conversations
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO conversations (conversation_id, user_id, status, created_at, last_activity, expires_at)
                VALUES (%s, %s, 'active', now(), now(), %s)
                """,
                (session_id, request.user_id, expires_at),
            )
            conn.commit()

        if request.initial_message:
            session = ConversationSession(session_id=session_id)
            session.add_message("user", request.initial_message)

        return SessionCreateResponse(
            session_id=session_id,
            user_id=request.user_id,
            created_at=datetime.now().isoformat(),
            expires_at=expires_at.isoformat(),
        )
    except Exception as e:
        conn.rollback()
        raise HTTPException(
            status_code=500, detail=f"Failed to create session: {str(e)}"
        )


@router.get("/sessions/{session_id}", response_model=SessionInfoResponse)
async def get_session_info(session_id: str, conn=Depends(get_db_connection)):
    try:
        with conn.cursor() as cur:
            # NEW schema join: conversations + messages
            cur.execute(
                """
                SELECT c.conversation_id, c.user_id, c.status, c.created_at, c.last_activity, c.expires_at,
                       COUNT(m.prompt_id) AS message_count
                FROM conversations c
                LEFT JOIN messages m ON c.conversation_id = m.conversation_id
                WHERE c.conversation_id = %s
                GROUP BY c.conversation_id, c.user_id, c.status, c.created_at, c.last_activity, c.expires_at
                """,
                (session_id,),
            )
            result = cur.fetchone()

            if not result:
                raise HTTPException(status_code=404, detail="Session not found")

            (
                session_id_from_db,
                user_id,
                status,
                created_at,
                last_activity,
                expires_at,
                message_count,
            ) = result
            session_id_str = (
                str(session_id_from_db) if session_id_from_db else session_id
            )

            return SessionInfoResponse(
                session_id=session_id_str,
                user_id=user_id,
                status=status,
                message_count=message_count,
                created_at=created_at.isoformat(),
                last_activity=last_activity.isoformat(),
                expires_at=expires_at.isoformat() if expires_at else None,
            )
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(
            status_code=500, detail=f"Failed to get session info: {str(e)}"
        )


@router.get("/sessions/{session_id}/history", response_model=SessionHistoryResponse)
async def get_session_history(
    session_id: str, limit: int = 100, offset: int = 0, conn=Depends(get_db_connection)
):
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT conversation_id FROM conversations WHERE conversation_id = %s",
                (session_id,),
            )
            if not cur.fetchone():
                raise HTTPException(status_code=404, detail="Session not found")

        session = ConversationSession(session_id=session_id)

        all_messages = session.messages
        paginated_messages = all_messages[offset : offset + limit]

        formatted_messages = [
            SessionMessage(
                role=msg["role"],
                content=msg["content"],
                timestamp=msg["timestamp"].isoformat(),
            )
            for msg in paginated_messages
        ]

        return SessionHistoryResponse(
            session_id=session_id,
            messages=formatted_messages,
            total_messages=len(all_messages),
        )
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(
            status_code=500, detail=f"Failed to get session history: {str(e)}"
        )


@router.post("/sessions/{session_id}/close", response_model=SessionCloseResponse)
async def close_session(session_id: str, conn=Depends(get_db_connection)):
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT status FROM conversations WHERE conversation_id = %s",
                (session_id,),
            )
            result = cur.fetchone()

            if not result:
                raise HTTPException(status_code=404, detail="Session not found")

            current_status = result[0]
            if current_status == "closed":
                raise HTTPException(status_code=400, detail="Session already closed")

            cur.execute(
                "UPDATE conversations SET status = 'closed' WHERE conversation_id = %s",
                (session_id,),
            )
            conn.commit()

            return SessionCloseResponse(
                session_id=session_id,
                status="closed",
                closed_at=datetime.now().isoformat(),
            )
    except HTTPException:
        raise
    except Exception as e:
        conn.rollback()
        raise HTTPException(
            status_code=500, detail=f"Failed to close session: {str(e)}"
        )


@router.get("/sessions")
async def list_sessions(
    user_id: Optional[str] = None,
    status: Optional[str] = None,
    limit: int = 50,
    offset: int = 0,
    conn=Depends(get_db_connection),
):
    try:
        with conn.cursor() as cur:
            query = """
                SELECT c.conversation_id, c.user_id, c.status, c.created_at, c.last_activity, c.expires_at,
                       COUNT(m.prompt_id) AS message_count
                FROM conversations c
                LEFT JOIN messages m ON c.conversation_id = m.conversation_id
            """
            params = []
            conditions = []

            if user_id:
                conditions.append("c.user_id = %s")
                params.append(user_id)

            if status:
                conditions.append("c.status = %s")
                params.append(status)

            if conditions:
                query += " WHERE " + " AND ".join(conditions)

            query += " GROUP BY c.conversation_id, c.user_id, c.status, c.created_at, c.last_activity, c.expires_at"
            query += " ORDER BY c.last_activity DESC"
            query += " LIMIT %s OFFSET %s"

            params.extend([limit, offset])

            cur.execute(query, params)
            results = cur.fetchall()

            sessions = []
            for row in results:
                (sid, uid, st, created_at, last_activity, expires_at, message_count) = (
                    row
                )
                sessions.append(
                    {
                        "session_id": str(sid) if sid else None,
                        "user_id": uid,
                        "status": st,
                        "message_count": message_count,
                        "created_at": created_at.isoformat(),
                        "last_activity": last_activity.isoformat(),
                        "expires_at": expires_at.isoformat() if expires_at else None,
                    }
                )

            return {"sessions": sessions, "total": len(sessions)}
    except Exception as e:
        raise HTTPException(
            status_code=500, detail=f"Failed to list sessions: {str(e)}"
        )


@router.delete("/sessions/{session_id}")
async def delete_session_permanently(session_id: str, conn=Depends(get_db_connection)):
    """
    Permanently delete session and all its messages from database
    """
    try:
        with conn.cursor() as cur:
            # Check if the session exists
            cur.execute(
                "SELECT conversation_id FROM conversations WHERE conversation_id = %s",
                (session_id,)
            )
            result = cur.fetchone()
            
            if not result:
                raise HTTPException(status_code=404, detail="Session not found")
            
            # Get message count before deletion (for logging)
            cur.execute(
                "SELECT COUNT(*) FROM messages WHERE conversation_id = %s",
                (session_id,)
            )
            message_count_result = cur.fetchone()
            message_count = message_count_result[0] if message_count_result else 0
            
            # First delete all messages associated with the session
            cur.execute(
                "DELETE FROM messages WHERE conversation_id = %s",
                (session_id,)
            )
            
            # Then delete the session
            cur.execute(
                "DELETE FROM conversations WHERE conversation_id = %s",
                (session_id,)
            )
            
            if cur.rowcount == 0:
                raise HTTPException(status_code=404, detail="Session not found")
                
            conn.commit()
            
            return {
                "session_id": session_id,
                "status": "deleted",
                "deleted_at": datetime.now().isoformat(),
                "messages_deleted": message_count
            }
            
    except HTTPException:
        raise
    except Exception as e:
        conn.rollback()
        print(f"Error deleting session {session_id}: {e}")
        raise HTTPException(status_code=500, detail=f"Failed to delete session: {str(e)}")


@router.get("/sessions/expired")
async def get_expired_sessions(conn=Depends(get_db_connection)):
    """
    Get count of expired sessions
    """
    try:
        with conn.cursor() as cur:
            # 直接查询过期的会话，而不是使用视图
            cur.execute("""
                SELECT COUNT(*) FROM conversations 
                WHERE status = 'expired' OR (expires_at < NOW() AND status = 'active')
            """)
            count = cur.fetchone()[0]
        return {"count": count}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to get expired sessions: {str(e)}")

@router.post("/sessions/mark-expired")
async def mark_expired_sessions(request: dict, conn=Depends(get_db_connection)):
    """
    Mark sessions as expired
    """
    try:
        ttl_days = request.get('ttl_days', 30)

        with conn.cursor() as cur:
            # 更新过期的会话状态
            cur.execute("""
                UPDATE conversations 
                SET status = 'expired' 
                WHERE (last_activity < NOW() - INTERVAL '%s days') 
                AND status = 'active'
            """, (ttl_days,))
            
            marked_count = cur.rowcount
            conn.commit()
            
        return {"marked_count": marked_count}
    except Exception as e:
        conn.rollback()
        raise HTTPException(status_code=500, detail=f"Failed to mark expired sessions: {str(e)}")

@router.delete("/sessions/cleanup-expired") 
async def cleanup_expired_sessions(request: dict, conn=Depends(get_db_connection)):
    """
    Delete expired sessions permanently
    """
    try:
        grace_days = request.get('grace_days', 7)
        
        with conn.cursor() as cur:
            # 首先删除过期的消息
            cur.execute("""
                DELETE FROM messages 
                WHERE conversation_id IN (
                    SELECT conversation_id FROM conversations 
                    WHERE status = 'expired' 
                    AND last_activity < NOW() - INTERVAL '%s days'
                )
            """, (grace_days,))
            
            messages_deleted = cur.rowcount
            
            # 然后删除过期的会话
            cur.execute("""
                DELETE FROM conversations 
                WHERE status = 'expired' 
                AND last_activity < NOW() - INTERVAL '%s days'
            """, (grace_days,))
            
            sessions_deleted = cur.rowcount
            conn.commit()
            
        return {
            "sessions_deleted": sessions_deleted,
            "messages_deleted": messages_deleted
        }
    except Exception as e:
        conn.rollback()
        raise HTTPException(status_code=500, detail=f"Failed to cleanup expired sessions: {str(e)}")