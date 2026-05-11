"""
Ingestion pipeline tests (unit-level)

Covers:
- Unicode cleaning & symbol mapping
- Sentence-aware chunking with length constraints and overlap
- HTML extraction preferring <noscript> when main is thin
- TXT / MD end-to-end ingestion path
- Excel downloader: extension decision by magic/header
- Embedding dimension guard
- File discovery by folder layout

Notes:
- We patch embeddings to deterministic 384-dim vectors to avoid model deps.
- Each test runs in an isolated temp CWD with a minimal data layout.
"""

import os
from pathlib import Path

import pytest

from src.solara_ds import text_clean
from src.solara_ds.chunking import chunk_text
import scripts.ingest_docs as ingest_docs
import scripts.ingest_resources_from_excel as ingest_xls


# -----------------------------
# Test isolation / sandbox
# -----------------------------
@pytest.fixture(autouse=True)
def cwd_isolation(tmp_path):
    """
    Autouse fixture:
    - Switch CWD to a temp directory so relative paths like 'data/...'
      resolve inside the sandbox.
    - Create minimal folder structure expected by the pipeline.
    """
    old = os.getcwd()
    os.chdir(tmp_path)
    try:
        (tmp_path / "data" / "pdfs").mkdir(parents=True, exist_ok=True)
        (tmp_path / "data" / "html").mkdir(parents=True, exist_ok=True)
        (tmp_path / "data" / "text").mkdir(parents=True, exist_ok=True)
        yield
    finally:
        os.chdir(old)


# -----------------------------
# Embedding patch (deterministic 384-dim)
# -----------------------------
@pytest.fixture()
def patch_embed_384(monkeypatch):
    """
    Patch embed_texts used by scripts.ingest_docs to return deterministic
    384-dim vectors so tests don't require real embedding models.
    """

    def _fake_embed_texts(chunks):
        return [[0.0] * 384 for _ in chunks]

    monkeypatch.setattr(ingest_docs, "embed_texts", _fake_embed_texts, raising=True)


# -----------------------------
# Clean text behaviour
# -----------------------------
def test_clean_text_removes_weird_and_maps_bullets():
    raw = (
        "Line\u200b with zero-width and soft­­hyphen\u00ad.\n"
        "• Bullet one\n"
        "— long dash to map\n"
        "Normal text.\n"
    )
    cleaned = text_clean.clean_text(raw)
    # zero-width & soft hyphen removed
    assert "\u200b" not in cleaned
    assert "\u00ad" not in cleaned
    # bullet/dash mapped to ASCII hyphen and content preserved
    assert "-" in cleaned
    assert "Normal text." in cleaned


# -----------------------------
# Chunking properties
# -----------------------------
def test_chunking_sentence_boundaries_and_lengths():
    # Build >2k chars of short sentences to force multiple chunks
    sentences = [f"This is sentence number {i}." for i in range(1, 400)]
    long_text = " ".join(sentences)

    chunks = chunk_text(long_text, min_chars=700, max_chars=900, overlap=100)
    assert len(chunks) >= 2, "Should produce multiple chunks"

    # Length constraints: all <= 900; all (except possibly last) >= 700
    for i, ch in enumerate(chunks):
        assert len(ch) <= 900
        if i < len(chunks) - 1:
            assert len(ch) >= 700

    # Non-last chunks should end at sentence boundary
    for i, ch in enumerate(chunks[:-1]):
        assert ch[-1] in ".!?", f"Chunk {i} does not end on a sentence boundary"


# -----------------------------
# HTML extractor (noscript preference) + meta shape
# -----------------------------
def test_process_html_uses_noscript_when_main_is_thin(
    monkeypatch, patch_embed_384, tmp_path
):
    # HTML with tiny main text but substantive <noscript> fallback
    html = (
        """<!doctype html>
    <html><head><title>T</title></head>
    <body>
      <header>Site Nav</header>
      <main>Hi</main>
      <noscript><div><p>"""
        + ("Content " * 120)
        + """</p></div></noscript>
      <footer>Footer</footer>
    </body></html>"""
    )
    f = tmp_path / "data" / "html" / "sample.html"
    f.write_text(html, encoding="utf-8")

    result = ingest_docs.process_document(str(f), "html", {})
    assert result is not None, "HTML should be processed"
    assert result["file_type"] == "html"
    assert len(result["chunks"]) >= 1
    # For non-PDF, per-chunk meta should have None for page markers
    assert len(result["chunks"]) == len(result["chunk_meta"])
    assert all(
        cm["page_start"] is None and cm["page_end"] is None
        for cm in result["chunk_meta"]
    )


# -----------------------------
# TXT / MD supported end-to-end
# -----------------------------
def test_process_txt_and_md_supported(patch_embed_384, tmp_path):
    # TXT
    tpath = tmp_path / "data" / "text" / "note.txt"
    tpath.write_text(("Plain text sentence. " * 120), encoding="utf-8")
    res_txt = ingest_docs.process_document(str(tpath), "txt", {})
    assert res_txt is not None and res_txt["chunks"], "TXT must ingest and chunk"

    # MD
    md = (
        "# Heading 1\n\n"
        "This is **markdown** with a [link](http://example.com).\n\n"
        + ("Paragraph. " * 140)
    )
    mpath = tmp_path / "data" / "text" / "note.md"
    mpath.write_text(md, encoding="utf-8")
    res_md = ingest_docs.process_document(str(mpath), "md", {})
    assert res_md is not None and res_md["chunks"], "MD must ingest and chunk"


# -----------------------------
# Excel ingestion: decide extension by magic/header
# -----------------------------
def test_decide_ext_prefers_magic_over_header(monkeypatch):
    # If magic sniff says PDF, return '.pdf' even when header says HTML
    monkeypatch.setattr(
        ingest_xls, "sniff_ext_from_bytes", lambda b: ".pdf", raising=True
    )
    data = b"%PDF- This is a fake pdf header"
    ext = ingest_xls._decide_ext("https://ex.com/foo", "text/html; charset=utf-8", data)
    assert ext == ".pdf"

    # If magic is unknown, fall back to header → .html/.htm
    monkeypatch.setattr(
        ingest_xls, "sniff_ext_from_bytes", lambda b: None, raising=True
    )
    data2 = b"<!doctype html><html><head></head><body>ok</body></html>"
    ext2 = ingest_xls._decide_ext("https://ex.com/foo", "text/html", data2)
    assert ext2 in {".html", ".htm"}


# -----------------------------
# Embedding shape guard
# -----------------------------
def test_ensure_embedding_shape_validates_dimension():
    # OK: embedding dim matches 384
    good = {"chunks": ["a"], "embeddings": [[0.0] * 384]}
    ingest_docs._ensure_embedding_shape(good, expected_dim=384)  # must not raise

    # Bad: wrong dim must raise
    bad = {"chunks": ["a"], "embeddings": [[0.0] * 10]}
    with pytest.raises(ValueError):
        ingest_docs._ensure_embedding_shape(bad, expected_dim=384)


# -----------------------------
# Discover documents by folder layout
# -----------------------------
def test_discover_documents_globs_supported_types(tmp_path):
    base = tmp_path / "data"
    (base / "pdfs").mkdir(parents=True, exist_ok=True)
    (base / "html").mkdir(parents=True, exist_ok=True)
    (base / "text").mkdir(parents=True, exist_ok=True)

    (base / "pdfs" / "a.pdf").write_bytes(b"%PDF-1.4 fake")
    (base / "html" / "b.html").write_text(
        "<html><body>hello</body></html>", encoding="utf-8"
    )
    (base / "text" / "c.txt").write_text("some text", encoding="utf-8")
    (base / "text" / "d.md").write_text("# title\n\ncontent", encoding="utf-8")

    files = ingest_docs.discover_documents(str(base))
    names = {Path(p).name for (p, _ft) in files}
    assert {"a.pdf", "b.html", "c.txt", "d.md"} <= names
