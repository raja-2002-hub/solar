import warnings

# Silence Click 9 deprecation warnings bubbling from spaCy / weasel
warnings.filterwarnings(
    "ignore",
    message=r"Importing 'parser\.split_arg_string' is deprecated.*",
    category=DeprecationWarning,
    module=r"spacy\.cli\._util",
)
warnings.filterwarnings(
    "ignore",
    message=r"Importing 'parser\.split_arg_string' is deprecated.*",
    category=DeprecationWarning,
    module=r"weasel\.util\.config",
)

import os
import pytest
from fastapi.testclient import TestClient


@pytest.fixture()
def _allow_http_for_model_loading(request):
    """
    Fixture to explicitly allow HTTP for tests that need to load ML models.
    Use with @pytest.mark.usefixtures("_allow_http_for_model_loading")
    """
    # This fixture does nothing - it just prevents the autouse fixture from being applied
    # The autouse fixture will check if this fixture is requested and skip HTTP blocking
    pass


@pytest.fixture(autouse=True)
def _stub_heavy_dependencies(monkeypatch, request):
    """
    Autouse for ALL tests:
    - Stub sentence embeddings so no model download / torch init happens
    - Force offline to avoid accidental network calls (HF/transformers)
    - Block requests.get/session.get as a safety net (raise if hit)

    EXCEPT for tests marked with @pytest.mark.usefixtures("_allow_http_for_model_loading")
    """
    # Skip HTTP blocking if test explicitly requests HTTP access
    if "_allow_http_for_model_loading" in request.fixturenames:
        return
    # 1) Stub embeddings
    from src.solara_ds import embeddings

    def _fake_embed_texts(texts, model_name=None):
        # Return deterministic 384-dim zero vectors (pgvector default)
        return [[0.0] * 384 for _ in texts]

    monkeypatch.setattr(embeddings, "embed_texts", _fake_embed_texts, raising=False)

    # 2) Force offline env for HF/transformers (no network/model fetch)
    monkeypatch.setenv("HF_HUB_OFFLINE", "1")
    monkeypatch.setenv("TRANSFORMERS_OFFLINE", "1")
    # Ensure caches resolve locally if anything tries to read
    monkeypatch.setenv("HF_HOME", os.getenv("HF_HOME", "/app/.cache/huggingface"))
    monkeypatch.setenv(
        "HF_HUB_CACHE", os.getenv("HF_HUB_CACHE", "/app/.cache/huggingface/hub")
    )
    monkeypatch.setenv(
        "SENTENCE_TRANSFORMERS_HOME",
        os.getenv("SENTENCE_TRANSFORMERS_HOME", "/app/.cache/huggingface"),
    )

    # 3) Block HTTP during tests (if something still tries to call out)
    import requests

    def _no_http(*args, **kwargs):
        raise RuntimeError("HTTP disabled in tests")

    monkeypatch.setattr(requests.Session, "get", _no_http, raising=False)
    monkeypatch.setattr(requests, "get", _no_http, raising=False)


@pytest.fixture()  # function scope (default) so it can use monkeypatch
def client(monkeypatch):
    """Create a TestClient with deterministic RAG + LLM stubs (no real DB/LLM)."""
    # Import the FastAPI app
    from api.main import app

    # Make retrieval deterministic so tests don't need a DB
    import src.solara_ds.rag_chain as rc

    def fake_retrieve_topk(query, k, filters):
        doc = {
            "id": "doc1",
            "source_name": "Cancer Australia",
            "source_month": 2,
            "source_year": "2025",
            "url": "https://example.org/nausea",
        }
        chunk = {
            "id": "chunk1",
            "text": "For nausea during chemotherapy, eat small frequent meals and take antiemetics as prescribed.",
        }
        return [(doc, chunk)]

    # Pretend the DB retriever exists and point it to our fake
    monkeypatch.setattr(rc, "_HAS_DB", True, raising=False)
    monkeypatch.setattr(rc, "_db_retrieve_topk", fake_retrieve_topk, raising=False)

    # Stub llm_chat to avoid any external calls in tests
    from src.solara_ds import facade_llm as F

    def fake_llm_chat(messages, max_tokens=300, temperature=0.2):
        return {
            "text": "Common nausea self-care includes small, frequent meals and prescribed antiemetics.",
            "latency_ms": 12,
            "model_id": "test/stub",
        }

    monkeypatch.setattr(F, "llm_chat", fake_llm_chat, raising=False)

    return TestClient(app)
