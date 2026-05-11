def test_answer_includes_citation_urls(client):
    """Schema: response always includes `citation_urls` as a list."""
    print("\n🧪 TEST: API schema - citation_urls field validation")
    print("   Testing that /ai/answer response includes citation_urls as a valid list")
    resp = client.post(
        "/ai/answer",
        json={"query": "Where can I read more about managing medicine costs?", "k": 3},
    )
    assert resp.status_code == 200
    data = resp.json()

    assert "citation_urls" in data, "API must always return the field"
    urls = data["citation_urls"]
    print(f"   Received {len(urls)} citation URLs")
    assert isinstance(urls, list), "citation_urls must be a list"

    if urls:
        assert all(isinstance(u, str) for u in urls), "URLs must be strings"
        assert all(u.strip() == u for u in urls), "No leading/trailing spaces"
        assert all(u.startswith(("http://", "https://")) for u in urls), "Must be http(s) URLs"
        assert len(urls) == len(set(urls)), "Should not contain duplicates"
        print(f"   ✅ All URLs valid (no duplicates, proper format)")


def test_answer_citation_urls_present_even_when_empty(client):
    """
    Schema: even when retrieval yields no page URLs,
    API should still include citation_urls as an empty list.
    """
    print("\n🧪 TEST: API schema - citation_urls field when empty")
    print("   Testing that citation_urls field exists even with no matches")
    resp = client.post(
        "/ai/answer",
        json={"query": "zxqv rare token to avoid matches", "k": 3},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert "citation_urls" in data
    assert isinstance(data["citation_urls"], list)
    print(f"   ✅ citation_urls present as empty list: {data['citation_urls']}")