from __future__ import annotations
import os
import uuid
import re
from datetime import datetime, timedelta
from typing import List, Dict, Optional, Any, Tuple
from .redaction import redact_text
from .db_guard import connect_direct

# Cache for user diagnosis data to avoid repeated DB queries
_diagnosis_cache: Dict[str, Tuple[List[Dict[str, Any]], datetime]] = {}
_DIAGNOSIS_CACHE_TTL = timedelta(minutes=30)  # Cache for 30 minutes

# Add database connection helper functions
DEFAULT_DB_URL = "postgresql://raguser:ragpass@db:5432/rag"


def _get_db_connection():
    """Centralised DB connection with schema bootstrap and fallback support."""
    return connect_direct()


# Count the number of tokens in the text
def _count_tokens_approx(text: str) -> int:
    if not text:
        return 0

    # 英文单词数
    words = len(re.findall(r"\b\w+\b", text))

    return words


# -------------------------
# USER DIAGNOSIS CONTEXT (DS325/DS326 Integration)
# -------------------------

def get_user_diagnosis_data(user_id: str) -> List[Dict[str, Any]]:
    """
    Fetch user's diagnosis records from the database.
    Uses caching to avoid repeated queries (30-minute TTL).

    Args:
        user_id: UUID string of the user

    Returns:
        List of diagnosis dictionaries with all fields
    """
    if not user_id:
        return []

    # Check cache first
    now = datetime.now()
    if user_id in _diagnosis_cache:
        cached_data, cached_time = _diagnosis_cache[user_id]
        if now - cached_time < _DIAGNOSIS_CACHE_TTL:
            return cached_data

    # Fetch from database
    try:
        with _get_db_connection() as conn, conn.cursor() as cur:
            cur.execute(
                """
                SELECT diagnosis_id, user_id, diagnosis_text, symptoms,
                       prescribed_treatment, notes, created_by,
                       created_at, updated_at
                FROM diagnosis
                WHERE user_id = %s
                ORDER BY created_at DESC
                """,
                (user_id,)
            )

            rows = cur.fetchall()
            diagnoses = []
            for row in rows:
                diagnoses.append({
                    "diagnosis_id": str(row[0]),
                    "user_id": str(row[1]),
                    "diagnosis_text": row[2],
                    "symptoms": row[3],
                    "prescribed_treatment": row[4],
                    "notes": row[5],
                    "created_by": row[6],
                    "created_at": row[7],
                    "updated_at": row[8],
                })

            # Update cache
            _diagnosis_cache[user_id] = (diagnoses, now)
            return diagnoses

    except Exception as e:
        # Log error but don't break the conversation
        print(f"Warning: Failed to fetch user diagnosis data: {e}")
        return []


def format_diagnosis_context(diagnoses: List[Dict[str, Any]]) -> str:
    """
    Format diagnosis data into a structured context string for LLM consumption.

    Args:
        diagnoses: List of diagnosis dictionaries

    Returns:
        Formatted medical history string
    """
    if not diagnoses:
        return ""

    context_parts = ["=== Patient Medical History ===\n"]

    for i, diag in enumerate(diagnoses, 1):
        context_parts.append(f"\n[Condition {i}]")
        context_parts.append(f"Diagnosis: {diag['diagnosis_text']}")

        if diag.get('symptoms'):
            context_parts.append(f"Symptoms: {diag['symptoms']}")

        if diag.get('prescribed_treatment'):
            context_parts.append(f"Treatment: {diag['prescribed_treatment']}")

        if diag.get('notes'):
            context_parts.append(f"Clinical Notes: {diag['notes']}")

        if diag.get('created_by'):
            context_parts.append(f"Healthcare Provider: {diag['created_by']}")

    context_parts.append("\n=== End Medical History ===")
    context_parts.append("\nIMPORTANT: Use this medical history to provide personalized responses relevant to the patient's conditions and treatments. Always consider the patient's current medications and treatment plan when providing information.")

    return "\n".join(context_parts)


def get_user_diagnosis_context(user_id: Optional[str]) -> Optional[str]:
    """
    High-level function to get formatted diagnosis context for a user.
    This is the main function to use in the RAG chain.

    Args:
        user_id: User ID (optional)

    Returns:
        Formatted medical context string, or None if no diagnosis data
    """
    if not user_id:
        return None

    diagnoses = get_user_diagnosis_data(user_id)
    if not diagnoses:
        return None

    return format_diagnosis_context(diagnoses)


def clear_diagnosis_cache(user_id: Optional[str] = None):
    """
    Clear diagnosis cache for a specific user or all users.
    Useful when diagnosis data is updated.

    Args:
        user_id: Specific user to clear, or None to clear all
    """
    if user_id and user_id in _diagnosis_cache:
        del _diagnosis_cache[user_id]
    elif user_id is None:
        _diagnosis_cache.clear()


# -------------------------
# NEW: ConversationStore (schema: conversations/messages)
# -------------------------


class ConversationStore:
    def __init__(self, conn=None):
        self._external_conn = conn

    def _conn(self):
        return self._external_conn or _get_db_connection()

    def get_or_create_by_user(self, user_id: str) -> str:
        with self._conn() as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT conversation_id FROM conversations WHERE user_id=%s "
                "ORDER BY last_activity DESC LIMIT 1",
                (user_id,),
            )
            row = cur.fetchone()
            if row and row[0]:
                return str(row[0])

            cid = str(uuid.uuid4())
            cur.execute(
                "INSERT INTO conversations (conversation_id, user_id, status, created_at, last_activity) "
                "VALUES (%s,%s,'active', now(), now())",
                (cid, user_id),
            )
            conn.commit()
            return cid

    def validate_owner(self, conversation_id: str, user_id: Optional[str]) -> bool:
        if not user_id:
            return True
        with self._conn() as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT 1 FROM conversations WHERE conversation_id=%s AND user_id=%s",
                (conversation_id, user_id),
            )
            return cur.fetchone() is not None

    def add_message(self, conversation_id: str, role: str, content: str) -> str:
        pid = str(uuid.uuid4())
        with self._conn() as conn, conn.cursor() as cur:
            cur.execute(
                "INSERT INTO messages (prompt_id, conversation_id, role, content, created_at) "
                "VALUES (%s,%s,%s,%s, now())",
                (pid, conversation_id, role, redact_text(content)),
            )
            cur.execute(
                "UPDATE conversations SET last_activity=now() WHERE conversation_id=%s",
                (conversation_id,),
            )
            conn.commit()
        return pid

    def get_recent_history(self, conversation_id: str, limit: int = 12, include_diagnosis: bool = True) -> List[Dict]:
        """
        Get recent conversation history with optional diagnosis context.

        Args:
            conversation_id: UUID of the conversation
            limit: Maximum number of messages to retrieve
            include_diagnosis: Whether to prepend diagnosis context (default: True)

        Returns:
            List of message dictionaries with role and content
        """
        with self._conn() as conn, conn.cursor() as cur:
            # Get conversation messages
            cur.execute(
                "SELECT role, content FROM messages "
                "WHERE conversation_id=%s ORDER BY created_at DESC LIMIT %s",
                (conversation_id, limit),
            )
            rows = cur.fetchall()

        rows.reverse()
        messages = [{"role": r[0], "content": r[1]} for r in rows]

        # Add diagnosis context if requested and user_id available
        if include_diagnosis:
            try:
                with self._conn() as conn, conn.cursor() as cur:
                    # Get user_id for this conversation
                    cur.execute(
                        "SELECT user_id FROM conversations WHERE conversation_id=%s",
                        (conversation_id,)
                    )
                    row = cur.fetchone()
                    if row and row[0]:
                        user_id = str(row[0])
                        diagnosis_context = get_user_diagnosis_context(user_id)
                        if diagnosis_context:
                            # Prepend diagnosis as system message
                            messages.insert(0, {
                                "role": "system",
                                "content": diagnosis_context
                            })
            except Exception as e:
                # Don't break the conversation if diagnosis fetch fails
                print(f"Warning: Failed to add diagnosis context: {e}")

        return messages


# Session Management Category:
# Handles storage and retrieval for multi-turn conversations
class ConversationSession:

    def __init__(self, session_id: Optional[str] = None, user_id: Optional[str] = None):
        """
        Initialize session
        @session_id: If provided, load the existing session; otherwise, create a new session.
        @user_id: User ID (optional)
        """

        self.session_id = session_id or str(uuid.uuid4())
        self.user_id = user_id
        self.messages: List[Dict] = []

        # If a session_id is provided, load existing messages from the database.
        if session_id:
            self._load_from_db()
        else:
            # New Session: Create Database Record
            self._create_session_in_db()

    def add_message(self, role: str, content: str):
        """
        Add a message to the conversation
        @role: Message Role ('user', 'assistant', 'system')
        @content: Message content (PII will be automatically redacted)
        """

        if role not in {"user", "assistant", "system"}:
            raise ValueError(
                f"Invalid role: {role}. Must be 'user', 'assistant', or 'system'"
            )

        # Perform PII redaction on the content
        redacted_content = redact_text(content)

        message = {
            "role": role,
            "content": redacted_content,
            "timestamp": datetime.now(),
        }
        self.messages.append(message)

        # Persist to the database
        self._persist_message_to_db(role, redacted_content)

    def get_context_window(
        self, max_tokens: int = 2000, strategy: str = "recent"
    ) -> List[Dict]:
        """
        Get Recent Messages
        @max_tokens: Maximum token count limit
        @strategy: Retrieval Strategy - "recent"(Recently Priority), "important"(High Priority), "balanced"

        Returns: Formatted message list suitable for LLM use
        """

        if not self.messages:
            return []

        if strategy == "recent":
            return self._get_recent_context(max_tokens)
        elif strategy == "important":
            return self._get_important_context(max_tokens)
        elif strategy == "balanced":
            return self._get_balanced_context(max_tokens)
        else:
            return self._get_recent_context(max_tokens)  # Default Policy

    def _get_recent_context_messages(self, max_tokens: int) -> List[Dict]:
        """
        Recent Priority Strategy: Prioritize retaining the most recent conversations
        Return: the complete message object, including the timestamp
        """

        selected_messages = []
        current_tokens = 0

        # Start traversing from the latest news
        for message in reversed(self.messages):
            message_tokens = (
                _count_tokens_approx(message["content"]) + 10
            )  # 10 tokens are used for character tags, etc.

            if current_tokens + message_tokens <= max_tokens:
                selected_messages.insert(
                    0, message
                )  # Insert at the beginning to maintain order
                current_tokens += message_tokens
            else:
                # If adding this message exceeds the limit, check if it can be partially truncated.
                if not selected_messages:
                    # If no messages have been selected yet, at least one must be included.
                    truncated_content = self._truncate_message(
                        message["content"], max_tokens - 20
                    )
                    selected_messages.insert(
                        0,
                        {
                            "role": message["role"],
                            "content": truncated_content,
                            "timestamp": message["timestamp"],
                        },
                    )
                    break
                else:
                    break

        return selected_messages

    def _get_recent_context(self, max_tokens: int) -> List[Dict]:
        """
        Recent Priority Strategy: Prioritize retaining the most recent conversations
        Return: formatted messages
        """

        messages = self._get_recent_context_messages(max_tokens)
        return self._format_messages(messages)

    def _get_important_context_messages(self, max_tokens: int) -> List[Dict]:
        """
        Retrieve important messages (return complete message objects)
        """

        if len(self.messages) <= 5:
            return self._get_recent_context_messages(max_tokens)

        important_indices = self._identify_important_messages()

        selected_messages = []
        current_tokens = 0

        for idx in important_indices:
            if idx < len(self.messages):
                message = self.messages[idx]
                message_tokens = _count_tokens_approx(message["content"]) + 10

                if current_tokens + message_tokens <= max_tokens:
                    selected_messages.append(message)
                    current_tokens += message_tokens

        return selected_messages

    def _get_important_context(self, max_tokens: int) -> List[Dict]:
        """
        Important Priority Strategy: Identify and retain important dialogue segments
        """

        # Use the most recent strategy when messages are scarce.
        if len(self.messages) <= 5:
            return self._get_recent_context(max_tokens)

        # Simple heuristic rules for identifying important messages
        important_indices = self._identify_important_messages()

        selected_messages = []
        current_tokens = 0

        # First, add important messages.
        for idx in important_indices:
            if idx < len(self.messages):
                message = self.messages[idx]
                message_tokens = _count_tokens_approx(message["content"]) + 10

                if current_tokens + message_tokens <= max_tokens:
                    selected_messages.append(message)
                    current_tokens += message_tokens

        # Then populate the latest messages (ensuring contextual continuity).
        remaining_tokens = max_tokens - current_tokens

        if remaining_tokens > 100:
            recent_context_messages = self._get_recent_context_messages(
                remaining_tokens
            )

            # Merge and deduplicate
            all_messages = self._merge_message_lists(
                selected_messages, recent_context_messages
            )

            # Resort by time
            all_messages.sort(key=lambda x: x["timestamp"])
            selected_messages = all_messages

        return self._format_messages(selected_messages)

    def _get_balanced_context(self, max_tokens: int) -> List[Dict]:
        """
        Balanced Strategy: Combining Recent and Significant News
        """

        # Allocate token budget: 70% for recent messages, 30% for important messages
        recent_tokens = int(max_tokens * 0.7)
        important_tokens = max_tokens - recent_tokens

        recent_messages = self._get_recent_context_messages(recent_tokens)
        important_messages = self._get_important_context_messages(important_tokens)

        # Merge Message List
        merged = self._merge_message_lists(recent_messages, important_messages)

        # Sort by time and ensure it does not exceed the token limit.
        merged.sort(key=lambda x: x["timestamp"])
        return self._format_messages(self._trim_to_token_limit(merged, max_tokens))

    def _identify_important_messages(self) -> List[int]:
        """
        Heuristic Methods for Identifying Important Messages
        """

        important_indices = []

        for i, message in enumerate(self.messages):
            content = message["content"].lower()

            # Rules for Identifying Important Messages
            importance_score = 0

            # 1. User questions are often important.
            if message["role"] == "user":
                importance_score += 2
                # Questions containing interrogative words are more important.
                if any(
                    word in content
                    for word in ["what", "how", "why", "when", "where", "which"]
                ):
                    importance_score += 1
                if "?" in content:
                    importance_score += 1

            # 2. Messages containing key information are more important.
            key_phrases = ["important", "summary", "conclusion"]
            if any(phrase in content for phrase in key_phrases):
                importance_score += 2

            # 3. Longer messages may contain more information.
            if len(content) > 100:
                importance_score += 1

            # 4. The first and last few messages are usually important.
            if i == 0 or i >= len(self.messages) - 3:
                importance_score += 1

            if importance_score >= 2:  # threshold
                important_indices.append(i)

        return important_indices

    def _truncate_message(self, content: str, max_tokens: int) -> str:
        """
        Trim message content to fit token limits
        """

        current_tokens = _count_tokens_approx(content)

        if current_tokens <= max_tokens:
            return content

        # Simply extract the first N characters
        chars_per_token = 3
        max_chars = max_tokens * chars_per_token

        if len(content) <= max_chars:
            return content
        else:
            return content[:max_chars] + "..."

    def _format_messages(self, messages: List[Dict]) -> List[Dict]:
        """
        Format message output to match the format expected by the LLM
        """

        return [{"role": msg["role"], "content": msg["content"]} for msg in messages]

    def _merge_message_lists(self, list1: List[Dict], list2: List[Dict]) -> List[Dict]:
        """
        Merge two message lists and remove duplicates
        """

        seen = set()
        merged = []

        for msg in list1 + list2:
            # Generate unique identifiers based on content and timestamps
            msg_id = f"{msg['role']}_{msg['content'][:50]}_{msg.get('timestamp', '')}"
            if msg_id not in seen:
                seen.add(msg_id)
                merged.append(msg)

        return merged

    def _trim_to_token_limit(self, messages: List[Dict], max_tokens: int) -> List[Dict]:
        """
        Ensure the message list does not exceed the token limit.
        """

        current_tokens = 0
        result = []

        for message in messages:
            message_tokens = _count_tokens_approx(message["content"]) + 10

            if current_tokens + message_tokens <= max_tokens:
                result.append(message)
                current_tokens += message_tokens
            else:
                break

        return result

    def get_conversation_summary(self) -> Dict[str, Any]:
        """
        Retrieve session summary information
        """

        if not self.messages:
            return {
                "session_id": self.session_id,
                "total_messages": 0,
                "user_messages": 0,
                "assistant_messages": 0,
                "estimated_tokens": 0,
                "duration": "N/A",
                "first_message_time": "N/A",
                "last_message_time": "N/A",
                "message": "Empty session",
            }

        total_messages = len(self.messages)
        user_messages = len([m for m in self.messages if m["role"] == "user"])
        assistant_messages = len([m for m in self.messages if m["role"] == "assistant"])

        # Estimated total token count
        total_tokens = sum(_count_tokens_approx(m["content"]) for m in self.messages)

        # Conversation duration
        if len(self.messages) >= 2:
            duration = self.messages[-1]["timestamp"] - self.messages[0]["timestamp"]
            duration_str = str(duration)
        else:
            duration_str = "N/A"

        return {
            "session_id": self.session_id,
            "total_messages": total_messages,
            "user_messages": user_messages,
            "assistant_messages": assistant_messages,
            "estimated_tokens": total_tokens,
            "duration": duration_str,
            "first_message_time": (
                self.messages[0]["timestamp"].isoformat() if self.messages else "N/A"
            ),
            "last_message_time": (
                self.messages[-1]["timestamp"].isoformat() if self.messages else "N/A"
            ),
        }

    def _create_session_in_db(self):
        """Create a new conversation in the database (schema 0004)"""
        try:
            with _get_db_connection() as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        INSERT INTO conversations (conversation_id, user_id, status, created_at, last_activity, expires_at)
                        VALUES (%s, %s, 'active', now(), now(), %s)
                        """,
                        (
                            self.session_id,
                            self.user_id,
                            datetime.now() + timedelta(days=30),
                        ),
                    )
                    conn.commit()
        except Exception as e:
            print(f"Warning: Failed to create conversation in DB: {e}")

    def _load_from_db(self):
        """Load conversation messages from the database (schema 0004)"""
        try:
            with _get_db_connection() as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        "SELECT conversation_id FROM conversations WHERE conversation_id = %s",
                        (self.session_id,),
                    )
                    if not cur.fetchone():
                        raise ValueError(f"Session {self.session_id} not found")

                    cur.execute(
                        """
                        SELECT role, content, created_at
                        FROM messages
                        WHERE conversation_id = %s
                        ORDER BY created_at ASC
                        """,
                        (self.session_id,),
                    )

                    for role, content, created_at in cur.fetchall():
                        self.messages.append(
                            {"role": role, "content": content, "timestamp": created_at}
                        )
        except Exception as e:
            print(f"Warning: Failed to load conversation from DB: {e}")
            self.messages = []

    def _persist_message_to_db(self, role: str, content: str):
        """Persist message into messages (schema 0004)"""
        try:
            with _get_db_connection() as conn:
                with conn.cursor() as cur:
                    import uuid as _uuid

                    pid = str(_uuid.uuid4())
                    cur.execute(
                        """
                        INSERT INTO messages (prompt_id, conversation_id, role, content, created_at)
                        VALUES (%s, %s, %s, %s, now())
                        """,
                        (pid, self.session_id, role, content),
                    )
                    cur.execute(
                        "UPDATE conversations SET last_activity = now() WHERE conversation_id = %s",
                        (self.session_id,),
                    )
                    conn.commit()
        except Exception as e:
            print(f"Warning: Failed to persist message to DB: {e}")

    def close(self):
        """Close conversation (schema 0004)"""
        try:
            with _get_db_connection() as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        "UPDATE conversations SET status = 'closed' WHERE conversation_id = %s",
                        (self.session_id,),
                    )
                    conn.commit()
        except Exception as e:
            print(f"Warning: Failed to close conversation: {e}")


_ALLOWED = {"user", "assistant"}


def _coerce(turns: List[Dict]) -> List[Dict]:
    out: List[Dict] = []
    for h in turns or []:
        role = (h.get("role") or "").strip().lower()
        if role not in _ALLOWED:
            continue
        content = str(h.get("content") or "").strip()
        if not content:
            continue
        # redact here so nothing downstream sees raw content
        out.append({"role": role, "content": redact_text(content)})
    return out


def load_history(
    context: Dict, n: int, strategy: str = "recent", max_tokens: int = 2000
) -> List[Dict]:
    """
    The modified load_history function now supports session IDs.

    Args:
    @context: Context Dictionary
    @n: Message count limit in legacy mode (backward compatible)
    @strategy: Context retrieval strategy - "recent", "important", "balanced"
    @max_tokens: Maximum token count limit

    Currently supported:
    - Traditional method: context = {'history': [...]}
    - Session method: context = {'session_id': 'uuid', ...}
    """
    # Check if the session_id exists.
    session_id = context.get("session_id")

    if session_id:
        # Using session mode
        try:
            session = ConversationSession(session_id=session_id)
            return session.get_context_window(max_tokens=max_tokens, strategy=strategy)

        except Exception as e:
            print(f"Warning: Failed to load session history: {e}")
            # Fall back to the traditional method in case of failure
            return _load_history_fallback(context, n)
    else:
        # using traditional methods
        return _load_history_fallback(context, n)


def _load_history_fallback(context: Dict, n: int) -> List[Dict]:
    """
    Traditional history loading method (retaining original logic)
    Stateless last-N loader.

    Accepts both shapes:
      - context = {"history": [...]}
      - context = {"context": {"history": [...]}}

    Returns oldest → newest of the last n, already redacted.
    """
    if not isinstance(context, dict):
        return []
    raw = context.get("history")
    if raw is None and isinstance(context.get("context"), dict):
        raw = context["context"].get("history")
    turns = _coerce(raw or [])
    if n is None or n <= 0:
        n = int(os.getenv("LAST_N_TURNS", "4"))
    return turns[-n:]
