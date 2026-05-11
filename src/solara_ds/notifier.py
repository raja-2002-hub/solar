import os
import httpx
import logging
from typing import Dict, Any, Optional
from datetime import datetime
import json

logger = logging.getLogger(__name__)

WEBHOOK_URL = os.getenv("FLAG_WEBHOOK_URL")
ESCALATION_WEBHOOK_URL = os.getenv("ESCALATION_WEBHOOK_URL")
ESCALATION_DB_ENABLED = os.getenv("ESCALATION_DB_ENABLED", "false").lower() == "true"


def notify_flag(payload: dict):
    if not WEBHOOK_URL:
        return
    reason = payload.get("reason_code") or "-"
    query = str(payload.get("query_text") or "")[:200]
    lens = payload.get("router_prompt") or "-"
    lat = payload.get("latency_ms")
    notes = payload.get("notes") or "-"

    text = (
        f":rotating_light: *Flagged Chat*\n"
        f"*Reason*: {reason}\n"
        f"*Query*: {query}\n"
        f"*Prompt Lens*: {lens}\n"
        f"*Latency*: {lat} ms\n"
        f"*Notes*: {notes}"
    )
    try:
        httpx.post(WEBHOOK_URL, json={"text": text}, timeout=3.0)
    except Exception:
        pass


def notify_escalation(escalation_entry: Dict[str, Any]) -> Dict[str, Any]:
    """
    Notify hospital/support team of critical escalation event.

    Logs flagged user_id for hospital review WITHOUT storing raw PII.
    Creates escalation entry with:
    - Anonymized user ID (hashed)
    - Event type and severity
    - Timestamp and tenant context
    - No raw query text

    Args:
        escalation_entry: Dict containing:
            - anonymized_user_id: Hashed user identifier
            - tenant_id: Hospital/tenant ID
            - event_type: Type of escalation
            - crisis_type: Specific crisis category
            - severity: Severity level
            - timestamp: ISO timestamp
            - session_id: Session identifier
            - reasons: List of reasons

    Returns:
        Dict with notification status
    """
    result = {
        "notification_sent": False,
        "db_saved": False,
        "webhook_sent": False,
        "errors": []
    }

    # 1. Save to escalation database/storage (if enabled)
    if ESCALATION_DB_ENABLED:
        try:
            saved = _save_escalation_to_db(escalation_entry)
            result["db_saved"] = saved
            logger.info(
                "Escalation saved to DB: user=%s tenant=%s event=%s",
                escalation_entry.get("anonymized_user_id", "unknown"),
                escalation_entry.get("tenant_id", "unknown"),
                escalation_entry.get("event_type", "unknown")
            )
        except Exception as e:
            error_msg = f"Failed to save escalation to DB: {e}"
            result["errors"].append(error_msg)
            logger.error(error_msg)

    # 2. Send webhook notification (if configured)
    if ESCALATION_WEBHOOK_URL:
        try:
            webhook_sent = _send_escalation_webhook(escalation_entry)
            result["webhook_sent"] = webhook_sent
            logger.info(
                "Escalation webhook sent: crisis=%s tenant=%s",
                escalation_entry.get("crisis_type", "unknown"),
                escalation_entry.get("tenant_id", "unknown")
            )
        except Exception as e:
            error_msg = f"Failed to send escalation webhook: {e}"
            result["errors"].append(error_msg)
            logger.error(error_msg)

    # 3. Log to file (always happens via logger.py)
    result["notification_sent"] = result["db_saved"] or result["webhook_sent"]

    return result


def _save_escalation_to_db(escalation_entry: Dict[str, Any]) -> bool:
    """
    Save escalation entry to database for hospital review.

    IMPORTANT: Only stores anonymized data - no raw PII.

    Args:
        escalation_entry: Escalation details

    Returns:
        bool: True if saved successfully
    """
    try:
        # Import DB connection (optional dependency)
        try:
            from .db_guard import open_conn
        except ImportError:
            logger.warning("DB connection not available for escalation storage")
            return False

        with open_conn() as conn:
            with conn.cursor() as cursor:
                # Create table if not exists
                cursor.execute("""
                    CREATE TABLE IF NOT EXISTS escalations (
                        id SERIAL PRIMARY KEY,
                        timestamp TIMESTAMP NOT NULL,
                        event_type VARCHAR(100) NOT NULL,
                        crisis_type VARCHAR(50),
                        severity VARCHAR(20) NOT NULL,
                        confidence FLOAT,
                        reasons TEXT[],
                        anonymized_user_id VARCHAR(64),
                        tenant_id VARCHAR(100),
                        session_id VARCHAR(100),
                        input_hash VARCHAR(64),
                        template_provided VARCHAR(100),
                        action_taken VARCHAR(50),
                        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                    )
                """)

                # Create indexes for performance
                cursor.execute("""
                    CREATE INDEX IF NOT EXISTS idx_escalations_timestamp
                        ON escalations(timestamp DESC);
                    CREATE INDEX IF NOT EXISTS idx_escalations_tenant_timestamp
                        ON escalations(tenant_id, timestamp DESC);
                    CREATE INDEX IF NOT EXISTS idx_escalations_crisis_type
                        ON escalations(crisis_type);
                """)

                # Insert escalation
                cursor.execute("""
                    INSERT INTO escalations (
                        timestamp, event_type, crisis_type, severity, confidence,
                        reasons, anonymized_user_id, tenant_id, session_id,
                        input_hash, template_provided, action_taken
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                """, (
                    escalation_entry.get("timestamp"),
                    escalation_entry.get("event_type"),
                    escalation_entry.get("crisis_type"),
                    escalation_entry.get("severity"),
                    escalation_entry.get("confidence"),
                    escalation_entry.get("reasons", []),
                    escalation_entry.get("anonymized_user_id"),
                    escalation_entry.get("tenant_id"),
                    escalation_entry.get("session_id"),
                    escalation_entry.get("input_hash"),
                    escalation_entry.get("template_provided"),
                    escalation_entry.get("action_taken")
                ))

                conn.commit()
                return True

    except Exception as e:
        logger.error("Failed to save escalation to DB: %r", e)
        return False


def _send_escalation_webhook(escalation_entry: Dict[str, Any]) -> bool:
    """
    Send webhook notification for escalation.

    Args:
        escalation_entry: Escalation details

    Returns:
        bool: True if webhook sent successfully
    """
    if not ESCALATION_WEBHOOK_URL:
        return False

    try:
        # Format webhook message (NO raw query text)
        crisis_type = escalation_entry.get("crisis_type", "unknown")
        severity = escalation_entry.get("severity", "unknown")
        tenant = escalation_entry.get("tenant_id", "unknown")
        user = escalation_entry.get("anonymized_user_id", "unknown")[:8]  # First 8 chars
        timestamp = escalation_entry.get("timestamp", "")
        reasons = ", ".join(escalation_entry.get("reasons", []))

        text = (
            f":warning: *CRITICAL ESCALATION*\n"
            f"*Type*: {crisis_type}\n"
            f"*Severity*: {severity}\n"
            f"*Tenant*: {tenant}\n"
            f"*User*: {user}...\n"
            f"*Time*: {timestamp}\n"
            f"*Reasons*: {reasons}\n"
            f"*Action Required*: Review escalation logs for details"
        )

        response = httpx.post(
            ESCALATION_WEBHOOK_URL,
            json={"text": text, "escalation": escalation_entry},
            timeout=5.0
        )

        return response.status_code < 400

    except Exception as e:
        logger.error("Failed to send escalation webhook: %r", e)
        return False


def get_escalation_stats(tenant_id: Optional[str] = None, days: int = 7) -> Dict[str, Any]:
    """
    Get escalation statistics for monitoring.

    Args:
        tenant_id: Optional tenant filter
        days: Number of days to look back (must be 0-365)

    Returns:
        Dict with escalation statistics

    Raises:
        ValueError: If days is invalid
    """
    # Validate input to prevent SQL injection
    if not isinstance(days, int) or days < 0 or days > 365:
        raise ValueError("days must be an integer between 0 and 365")

    if tenant_id is not None and not isinstance(tenant_id, str):
        raise ValueError("tenant_id must be a string or None")

    try:
        from .db_guard import open_conn
    except ImportError:
        return {"error": "DB connection not available"}

    try:
        with open_conn() as conn:
            cursor = conn.cursor()
            # Build query with optional tenant filter
            # Use make_interval() to prevent SQL injection
            query = """
                SELECT
                    COUNT(*) as total_escalations,
                    COUNT(DISTINCT anonymized_user_id) as unique_users,
                    COUNT(DISTINCT tenant_id) as unique_tenants,
                    crisis_type,
                    severity,
                    COUNT(*) as count
                FROM escalations
                WHERE timestamp >= NOW() - make_interval(days => %s)
            """
            params = [days]

            if tenant_id:
                query += " AND tenant_id = %s"
                params.append(tenant_id)

            query += " GROUP BY crisis_type, severity ORDER BY count DESC"

            cursor.execute(query, params)
            results = cursor.fetchall()

            # Format results
            stats = {
                "total_escalations": sum(r[5] for r in results),
                "unique_users": results[0][1] if results else 0,
                "unique_tenants": results[0][2] if results else 0,
                "by_type": {},
                "by_severity": {}
            }

            for row in results:
                crisis_type = row[3] or "unknown"
                severity = row[4] or "unknown"
                count = row[5]

                if crisis_type not in stats["by_type"]:
                    stats["by_type"][crisis_type] = 0
                stats["by_type"][crisis_type] += count

                if severity not in stats["by_severity"]:
                    stats["by_severity"][severity] = 0
                stats["by_severity"][severity] += count

            return stats

    except Exception as e:
        logger.error("Failed to get escalation stats: %r", e)
        return {"error": str(e)}
