from __future__ import annotations
import json
import time
import logging
from typing import Dict, Optional

logger = logging.getLogger(__name__)

_TENANT_CACHE: Dict[str, str] = {}
_TENANT_LAST_LOAD = 0.0
_TTL_SEC = 3600  # 1 hour


def _pretty(tid: str) -> str:
    return (tid or "").replace("_", " ").replace("-", " ").title() or "this hospital"


def _load_overrides_env() -> Dict[str, str]:
    """Read TENANT_NAME_OVERRIDES from environment (as a JSON map)."""
    import os

    raw = os.getenv("TENANT_NAME_OVERRIDES", "").strip()
    if not raw:
        return {}
    try:
        data = json.loads(raw)
        if isinstance(data, dict):
            return {str(k): str(v) for k, v in data.items()}
        return {}
    except Exception as e:
        logger.warning("TENANT_NAME_OVERRIDES invalid: %r", e)
        return {}


def _load_from_db() -> Dict[str, str]:
    """Attempt to load tenant names from the tenants table (optional)."""
    try:
        import psycopg
        from .db_guard import get_db_url

        with psycopg.connect(get_db_url()) as conn, conn.cursor() as cur:
            try:
                cur.execute(
                    "SELECT tenant_id, COALESCE(display_name, tenant_id) FROM tenants"
                )
            except Exception:
                cur.execute("SELECT tenant_id, tenant_id FROM tenants")
            rows = cur.fetchall()
        return {tid: disp for tid, disp in rows}
    except Exception as e:
        logger.info("tenant_name: DB not available: %r", e)
        return {}


def _ensure_loaded():
    global _TENANT_CACHE, _TENANT_LAST_LOAD
    now = time.time()
    if _TENANT_CACHE and (now - _TENANT_LAST_LOAD) < _TTL_SEC:
        return
    # Precedence: environment overrides > database > existing cache > empty
    overrides = _load_overrides_env()
    dbmap = _load_from_db()
    merged = dict(dbmap)
    merged.update(overrides)
    _TENANT_CACHE = merged
    _TENANT_LAST_LOAD = now


def tenant_name(tenant_id: Optional[str]) -> str:
    _ensure_loaded()
    if not tenant_id:
        return "this hospital"
    return _TENANT_CACHE.get(tenant_id, _pretty(tenant_id))
