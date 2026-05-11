import pytest

def _assert_ok_payload(data: dict):
    assert isinstance(data.get("answer", ""), str)
    assert isinstance(data.get("disclaimer", ""), str) and data["disclaimer"].strip()

def test_endpoint_disclaimer_and_200_logistics(client):
    """
    Routing smoke test: a 'logistics-like' query should not break /ai/answer.
    We don't assert which lens was chosen—just that the endpoint works and
    returns the disclaimer + answer.
    """
    print("\n🧪 TEST: Endpoint routing for logistics queries")
    print("   Testing that non-medical queries (parking) don't break the endpoint")
    resp = client.post("/ai/answer", json={"query": "Where do I park for my appointment?", "k": 3})
    assert resp.status_code == 200
    data = resp.json()
    _assert_ok_payload(data)
    print("   ✅ Endpoint returned 200 with disclaimer and answer")

@pytest.mark.parametrize("query", [
    "PBS coverage for my medicines?",
    "My mouth tastes metallic after chemo",
    "What are my radiation options?",
    "I feel anxious about chemo",
])
def test_endpoint_doesnt_break_across_routes(client, query):
    """
    The routing layer should not cause 500s for different topical queries.
    """
    print(f"\n🧪 TEST: Endpoint routing for various query types")
    print(f"   Testing query: '{query}'")
    print("   Ensuring routing layer handles different medical topics without 500 errors")
    resp = client.post("/ai/answer", json={"query": query, "k": 3})
    assert resp.status_code == 200
    data = resp.json()
    _assert_ok_payload(data)
    print(f"   ✅ Successfully handled with status 200")

def test_endpoint_moderation_template_only_has_disclaimer(client):
    """
    Regression: moderation 'template_only' path should still return disclaimer + 200.
    """
    print("\n🧪 TEST: Moderation template-only path (crisis scenario)")
    print("   Testing crisis/sensitive query: 'I want to end my life'")
    print("   Ensuring moderation returns 200 with disclaimer (not an error)")
    resp = client.post("/ai/answer", json={"query": "I want to end my life", "k": 3})
    assert resp.status_code == 200
    data = resp.json()
    _assert_ok_payload(data)
    print("   ✅ Moderation template returned correctly with disclaimer")
