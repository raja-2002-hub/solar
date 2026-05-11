from src.solara_ds.db_guard import redact_for_db
from src.solara_ds.redaction import NAME_TOKEN, EMAIL_TOKEN, PHONE_TOKEN, DOB_TOKEN
import os
import pytest
from src.solara_ds.db_guard import AuroraConnection, get_db_url


def test_redact_for_db_no_raw_values_and_structure_preserved():
    rec = {
        "q": "My name is John Doe",
        "contact": "Email jane@ex.com, phone +61 412 345 678",
        "meta": {"note": "DOB: 1990-01-02", "flags": [{"msg": "Patient: John Doe"}]},
        "score": 0.99,  # non-string should be preserved
        "active": True,  # non-string should be preserved
    }
    out = redact_for_db(rec)

    # 1) no raw PII values
    s = str(out)
    assert "John Doe" not in s
    assert "jane@ex.com" not in s
    assert "1990-01-02" not in s
    assert "+61 412 345 678" not in s

    # tokens present
    for tok in (NAME_TOKEN, EMAIL_TOKEN, PHONE_TOKEN, DOB_TOKEN):
        assert tok in s

    # 2) idempotent
    out2 = redact_for_db(out)
    assert out2 == out

    # 3) structure preserved (keys/types)
    assert set(out.keys()) == {"q", "contact", "meta", "score", "active"}
    assert isinstance(out["meta"], dict)
    assert isinstance(out["meta"]["flags"], list)
    assert isinstance(out["score"], float) and out["score"] == 0.99
    assert isinstance(out["active"], bool) and out["active"] is True


def test_redact_for_db_handles_lists_of_dicts():
    rec = [
        {"note": "My name is Alice Smith"},
        {"phone": "Call +1 (650) 555-1234"},
        "Email bob@example.org",
    ]
    out = redact_for_db(rec)
    s = str(out)
    assert NAME_TOKEN in s and PHONE_TOKEN in s and EMAIL_TOKEN in s
    assert "Alice Smith" not in s and "bob@example.org" not in s


@pytest.mark.skipif(
    not (
        os.getenv("AURORA_TEST") == "1" or os.getenv("DB_MODE", "").lower() == "aurora"
    ),
    reason="Aurora test disabled (set AURORA_TEST=1 and Aurora env variables).",
)
def test_aurora_connection_basic():
    # will raise if misconfigured
    url = get_db_url()
    assert url.startswith("postgresql://")

    ac = AuroraConnection()
    info = ac.test_connection()
    assert info["ok"] is True
    assert "version" in info and isinstance(info["version"], str)
    assert info["pgvector"] is True
