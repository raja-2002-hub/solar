from fastapi.testclient import TestClient
from api.main import app
import src.solara_ds.rag_chain as rag_chain


def test_answer_includes_metadata_and_disclaimer(monkeypatch):
    # Disable DB-backed retriever to avoid model download / DB connect during tests
    monkeypatch.setattr(rag_chain, "_HAS_DB", False, raising=False)

    client = TestClient(app)
    resp = client.post("/ai/answer", json={"query": "Where do I park?", "k": 3})
    assert resp.status_code == 200
    body = resp.json()

    # Core fields
    assert isinstance(body.get("answer", ""), str)
    assert isinstance(body.get("citations", []), list)
    assert isinstance(body.get("disclaimer", ""), str)

    # Metadata required by the card
    assert "prompt_id" in body
    assert "latency_ms" in body
    assert "k_used" in body
    assert "moderation" in body
