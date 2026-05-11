# Integration test: ensure the API redacts PII before handing the query to rag_chain.answer
from fastapi.testclient import TestClient
from api.main import app
from src.solara_ds import rag_chain
from src.solara_ds.redaction import NAME_TOKEN, EMAIL_TOKEN
import os

client = TestClient(app)
ANSWER_EP = os.getenv("ANSWER_EP", "/ai/answer")


def test_api_passes_redacted_query(monkeypatch):
    # Capture container for the redacted query passed into rag_chain.answer
    captured = {}

    # Stub rag_chain.answer to intercept the query without invoking real RAG
    def fake_answer(q, ctx):
        captured["q"] = q
        return {"answer": "ok", "citations": [], "disclaimer": "x"}

    # Replace the real answer function with our stub
    monkeypatch.setattr(rag_chain, "answer", fake_answer)

    # Send a request containing PII; the API layer should redact it first
    res = client.post(
        ANSWER_EP, json={"query": "My name is Jane Doe, email jane@ex.com"}
    )
    assert res.status_code == 200

    # Verify that the forwarded query contains redaction tokens (not raw PII)
    assert NAME_TOKEN in captured["q"]
    assert EMAIL_TOKEN in captured["q"]
