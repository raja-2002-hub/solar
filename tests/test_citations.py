import re
import json
from datetime import date
from src.solara_ds.citations import (
    format_date,
    format_citation,
    format_citations,
    CitationValidator
)


# -------------------------
# format_date tests
# -------------------------

def test_format_date_month_year():
    print("\n🧪 TEST: Date formatting with month and year precision")
    print("   Testing format_date(2025, 2, 'month') => 'Feb 2025'")
    result = format_date(2025, 2, "month")
    assert result == "Feb 2025"
    print(f"   ✅ Result: {result}")

def test_format_date_year_only():
    print("\n🧪 TEST: Date formatting with year-only precision")
    print("   Testing format_date(2023, None, 'year') => '2023'")
    result = format_date(2023, None, "year")
    assert result == "2023"
    print(f"   ✅ Result: {result}")

def test_format_date_nd_missing():
    print("\n🧪 TEST: Date formatting when date is missing")
    print("   Testing format_date(None, None, 'month') => 'n.d.'")
    # missing both
    result = format_date(None, None, "month")
    assert result == "n.d."
    print(f"   ✅ Result: {result}")

def test_format_date_invalid_month_fallback():
    print("\n🧪 TEST: Date formatting with invalid month (fallback to year)")
    print("   Testing format_date(2024, 13, 'month') => '2024'")
    # invalid month should fall back safely
    result = format_date(2024, 13, "month")
    assert result == "2024"
    print(f"   ✅ Result: {result}")

# -------------------------
# format_citation tests
# -------------------------

def test_document_citation_month_year():
    print("\n🧪 TEST: Document citation formatting with month/year")
    print("   Testing citation includes: title, source_name, formatted date (Feb 2025), URL")
    doc = {
        "title": "Understanding Living with Advanced Cancer",
        "source_name": "Cancer Australia",
        "source_year": 2025,
        "source_month": 2,
        "source_date_precision": "month",
        "url": "https://example.com/doc"
    }
    chunk = {"content": "..."}
    out = format_citation(doc, chunk)
    print(f"   Generated: {out}")
    assert "Understanding Living with Advanced Cancer" in out
    assert "Cancer Australia" in out
    assert "Feb 2025" in out
    assert "https://example.com/doc" in out
    print("   ✅ All citation components present")

def test_document_citation_year_only():
    print("\n🧪 TEST: Document citation formatting with year-only precision")
    print("   Testing citation with year-only date (2023)")
    doc = {
        "title": "Cancer Pain Guide",
        "source_name": "Cancer Council",
        "source_year": 2023,
        "source_date_precision": "year",
        "url": "https://example.com/doc"
    }
    chunk = {"content": "..."}
    out = format_citation(doc, chunk)
    print(f"   Generated: {out}")
    assert "Cancer Pain Guide" in out
    assert "Cancer Council" in out
    assert "2023" in out
    assert "https://example.com/doc" in out
    print("   ✅ Year-only citation formatted correctly")

def test_document_citation_nd_fallback():
    print("\n🧪 TEST: Document citation with missing date (n.d. fallback)")
    print("   Testing citation when date is missing => 'n.d.' or 'accessed' date")
    doc = {
        "title": "Palliative Care",
        "source_name": "Peter Mac",
        "source_date_precision": "month",
        "url": "https://example.com/doc"
    }
    chunk = {"content": "..."}
    out = format_citation(doc, chunk)
    print(f"   Generated: {out}")
    assert "Palliative Care" in out
    assert "Peter Mac" in out
    # should show n.d. with accessed date
    assert "n.d." in out or "accessed" in out
    assert "https://example.com/doc" in out
    print("   ✅ Missing date handled with n.d./accessed date")

# -------------------------
# format_citations tests
# -------------------------

def test_format_citations_deduplicates():
    print("\n🧪 TEST: Citation deduplication")
    print("   Testing that multiple chunks from same document => single citation")
    doc = {
        "title": "Nutrition and Cancer",
        "source_name": "Cancer Australia",
        "source_year": 2025,
        "source_month": 2,
        "source_date_precision": "month",
        "url": "https://example.com/nutrition"
    }
    c1 = {"content": "A"}
    c2 = {"content": "B"}
    out = format_citations([(doc, c1), (doc, c2)])
    print(f"   Input: 2 chunks from same document")
    print(f"   Output: {len(out)} citation(s)")
    assert len(out) == 1
    assert "Nutrition and Cancer" in out[0]
    print("   ✅ Duplicate citations removed successfully")

# -------------------------
# CitationValidator tests (metadata-based)
# -------------------------

def test_validate_citation_matches_metadata(tmp_path):
    print("\n🧪 TEST: Citation validation against metadata (matching)")
    print("   Testing that correct citation matches document metadata")
    fake_meta = [{
        "doc_id": "d1",
        "title": "Advance care planning",
        "source_name": "Cancer Council",
        "source_year": 2025,
        "source_month": None,
        "source_date_precision": "year"
    }]
    meta_path = tmp_path / "resources_metadata.json"
    meta_path.write_text(json.dumps(fake_meta), encoding="utf-8")

    validator = CitationValidator(threshold=0.8, metadata_path=str(meta_path))
    citation = "Advance care planning (Cancer Council, 2025)"
    print(f"   Citation: {citation}")
    print(f"   Metadata: Advance care planning, Cancer Council, 2025")
    result = validator.validate_citation(citation, "d1")
    assert result is True
    print("   ✅ Citation validated successfully")


def test_validate_citation_fails_for_wrong_metadata(tmp_path, monkeypatch):
    print("\n🧪 TEST: Citation validation against metadata (mismatched)")
    print("   Testing that incorrect citation fails validation")
    fake_meta = [{
        "doc_id": "d1",
        "title": "Advance care planning",
        "source_name": "Cancer Council",
        "source_year": 2025,
        "source_month": None,
        "source_date_precision": "year"
    }]
    meta_path = tmp_path / "resources_metadata.json"
    meta_path.write_text(json.dumps(fake_meta), encoding="utf-8")

    monkeypatch.chdir(tmp_path)

    validator = CitationValidator(threshold=0.8)
    # Wrong citation should fail against metadata
    citation = "Palliative Care Guide (Peter Mac, 2024)"
    print(f"   Citation: {citation}")
    print(f"   Expected metadata: Advance care planning, Cancer Council, 2025")
    result = validator.validate_citation(citation, "d1")
    assert result is False
    print("   ✅ Mismatched citation rejected correctly")