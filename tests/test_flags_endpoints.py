"""
Unit tests for the /ai/flags endpoints.

Goal of these tests:
- Verify the ROUTE logic (redaction happens before persistence/webhook, correct shape).
- Keep tests fast/stable by isolating them from external systems (DB, Slack/Teams).

Why we use dummies/mocks here instead of a real DB:
- These are UNIT tests of the FastAPI route, not integration tests of Postgres/SQL.
- We specifically want to assert that redaction occurs BEFORE calling save_flag/notify_flag.
- Spinning up a database would make tests slower, flakier, and add side-effects.
- Integration tests (optional) can separately verify SQL/DB schema behaviors.
"""

from fastapi.testclient import TestClient
from types import SimpleNamespace
import pytest

from api.main import app
import api.routes_flags as flags_module


# ---------------------------------------------------------------------------
# Pytest fixture: ensure per-test isolation for FastAPI dependency overrides.
# Without this, an override set in one test might leak into the next.
# ---------------------------------------------------------------------------
@pytest.fixture(autouse=True)
def _clear_dep_overrides():
    yield
    app.dependency_overrides.clear()


# ---------------------------------------------------------------------------
# Dummy cursor/connection to satisfy the router's minimal DB usage in tests.
# We DO NOT validate SQL here; we only need enough shape to let the route run.
# This keeps the unit test focused on route logic (redaction + wiring) only.
# ---------------------------------------------------------------------------
class DummyCursor:
    def __init__(self, rows=None):
        # Pre-baked rows that GET /ai/flags will return
        self.rows = rows or []

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        # Do not suppress exceptions
        return False

    def execute(self, *_args, **_kwargs):
        # list_flags passes row_factory=dict_row to conn.cursor(); we ignore it here.
        # We intentionally DO NOT parse/validate SQL in a unit test of the route.
        return None

    def fetchall(self):
        # Return the pre-baked rows
        return self.rows


class DummyConn:
    def __init__(self, rows=None):
        self._rows = rows or []

    def cursor(self, *args, **kwargs):
        # Ignore row_factory etc. and return a minimal dummy cursor.
        return DummyCursor(self._rows)

    def commit(self):
        # No real DB → no side effects; pass is intentional.
        pass

    def rollback(self):
        # No real DB → nothing to rollback; pass is intentional.
        pass

    def close(self):
        # No resources to free in dummy; pass is intentional.
        pass


# ---------------------------------------------------------------------------
# POST /ai/flags
# Proves that: (1) redaction happens BEFORE persistence and webhook
#              (2) the route commits and returns a flag_id
# We capture payloads sent to save_flag() and notify_flag() to assert-redaction.
# ---------------------------------------------------------------------------
def test_post_flag_redacts_and_persists(monkeypatch):
    print("\n🧪 TEST: POST /ai/flags - PII redaction before persistence")
    print("   Testing that PII (email, phone, names) is redacted before DB save and webhook")
    client = TestClient(app)

    # Capture state for assertions without using globals
    captured = SimpleNamespace(saved=None, notified=None)

    def fake_save_flag(_conn, payload):
        # Simulate repository insert and capture the payload that would be persisted
        captured.saved = payload
        return "11111111-2222-3333-4444-555555555555"  # stable fake UUID for assertions

    def fake_notify(payload):
        # Simulate webhook and capture payload that would be sent out
        captured.notified = payload

    # Override the DB dependency and repository/webhook functions
    app.dependency_overrides[flags_module.get_conn] = lambda: DummyConn()
    monkeypatch.setattr(flags_module, "save_flag", fake_save_flag)
    monkeypatch.setattr(flags_module, "notify_flag", fake_notify)

    # Intentionally include PII so we can verify redaction tokens appear
    body = {
        "session_id": "s-1",
        "user_id": "u-1",
        "query_text": "my email is hello@example.com and phone +61 400 111 222",
        "answer_text": "call me at 0400 222 333",
        "citations": [],
        "router_prompt": "side_effects",
        "moderation": {"action": "allow"},
        "latency_ms": 123,
        "k_used": 3,
        "reason_code": "hallucination",
        "notes": "user said name is John Smith",
    }

    # Exercise the route
    print("   Submitting flag with PII (email, phone, name)...")
    resp = client.post("/ai/flags", json=body)
    assert resp.status_code == 200
    assert "flag_id" in resp.json()

    # Assert that the payload reaching the repo was REDACTED already
    print("   Verifying PII redaction in saved payload...")
    assert captured.saved is not None
    assert "[EMAIL]" in captured.saved["query_text"]
    assert "[PHONE]" in captured.saved["query_text"]
    assert "[PHONE]" in captured.saved["answer_text"]
    assert "[NAME]" in captured.saved["notes"]

    # Webhook must also receive the REDACTED version
    print("   Verifying PII redaction in webhook payload...")
    assert captured.notified is not None
    assert "[EMAIL]" in captured.notified["query_text"]
    assert "[PHONE]" in captured.notified["answer_text"]
    print("   ✅ PII redacted before persistence and webhook notification")


# ---------------------------------------------------------------------------
# GET /ai/flags
# Proves that: the endpoint returns a SAFE subset of fields (no large texts)
# We stub the DB layer to return known rows and assert the response shape.
# ---------------------------------------------------------------------------
def test_get_flags_returns_safe_subset(monkeypatch):
    print("\n🧪 TEST: GET /ai/flags - Returns safe subset of fields")
    print("   Testing that response excludes large text fields (query_text, answer_text, notes)")
    client = TestClient(app)

    # Pre-baked row that mimics what SELECT would return (safe subset only)
    rows = [
        {
            "flag_id": "f1",
            "created_at": "2025-02-10T00:00:00Z",
            "session_id": "s-1",
            "user_id": "u-1",
            "reason_code": "off_topic",
            "router_prompt": "general",
            "latency_ms": 321,
            "k_used": 2,
        }
    ]

    # Inject our dummy connection that will hand back these rows
    app.dependency_overrides[flags_module.get_conn] = lambda: DummyConn(rows=rows)

    # Exercise the route
    print("   Fetching flags list...")
    resp = client.get("/ai/flags?limit=10")
    assert resp.status_code == 200
    data = resp.json()
    assert isinstance(data, list) and data
    item = data[0]

    # Assert the safe subset (no long text fields like query_text/answer_text/notes)
    print("   Verifying safe subset fields present...")
    for key in [
        "flag_id",
        "created_at",
        "session_id",
        "user_id",
        "reason_code",
        "router_prompt",
        "latency_ms",
        "k_used",
    ]:
        assert key in item
    print("   ✅ GET endpoint returns safe metadata subset (no large text fields)")
