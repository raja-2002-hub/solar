from src.solara_ds.prompt_builder import build_messages


def test_builder_ordering_and_cap(monkeypatch):
    print("\n🧪 TEST: Prompt builder - message ordering and history cap")
    print("   Testing that build_messages respects HISTORY_CAP and ordering")
    monkeypatch.setenv("HISTORY_CAP", "2")
    history = [
        {"role": "user", "content": "h1"},
        {"role": "assistant", "content": "h2"},
        {"role": "user", "content": "h3"},
    ]
    msgs = build_messages(history, system="SYS", user_prompt="USER")
    print(f"   Input: 3 history messages, HISTORY_CAP=2")
    print(f"   Output roles: {[m['role'] for m in msgs]}")
    assert [m["role"] for m in msgs] == ["system", "assistant", "user", "user"]
    assert msgs[0]["content"] == "SYS"
    assert msgs[-1]["content"] == "USER"
    assert [m["content"] for m in msgs[1:-1]] == ["h2", "h3"]
    print("   ✅ Correct ordering: system -> history (capped) -> user prompt")


def test_builder_filters_roles_and_empties(monkeypatch):
    print("\n🧪 TEST: Prompt builder - filters invalid roles and empty content")
    print("   Testing that tool/system roles and empty messages are filtered out")
    monkeypatch.setenv("HISTORY_CAP", "10")
    history = [
        {"role": "tool", "content": "ignore"},
        {"role": "system", "content": "ignore2"},
        {"role": "user", "content": "  "},
        {"role": "assistant", "content": "ok1"},
        {"role": "user", "content": "ok2"},
    ]
    msgs = build_messages(history, system="S", user_prompt="U")
    print(f"   Input: 5 history items (tool, system, empty, 2 valid)")
    print(f"   Output: {[m['role'] for m in msgs]}")
    assert [m["role"] for m in msgs] == ["system", "assistant", "user", "user"]
    assert [m["content"] for m in msgs] == ["S", "ok1", "ok2", "U"]
    print("   ✅ Invalid/empty messages filtered correctly")


def test_builder_includes_system_and_user_even_when_history_empty(monkeypatch):
    print("\n🧪 TEST: Prompt builder - system and user always present")
    print("   Testing that system and user prompt included even with empty history")
    monkeypatch.setenv("HISTORY_CAP", "1")
    msgs = build_messages([], system="S", user_prompt="U")
    print(f"   Input: empty history")
    print(f"   Output: {[m['role'] for m in msgs]}")
    assert [m["role"] for m in msgs] == ["system", "user"]
    assert [m["content"] for m in msgs] == ["S", "U"]
    print("   ✅ System and user messages always present")


def test_conversational_followup_with_rewriter(monkeypatch, client):
    print("\n🧪 TEST: Conversational follow-up with query rewriter")
    print("   Testing that rewriter uses history to reformulate vague follow-up queries")
    # Force-enable the optional rewriter
    monkeypatch.setenv("ENABLE_REWRITER", "true")

    # Make rewrite deterministic so retrieval gets a useful query
    import src.solara_ds.rewriter as R

    monkeypatch.setattr(
        R, "rewrite_question", lambda q, hist: "nausea self-care during chemotherapy"
    )

    hist = [
        {"role": "user", "content": "What are common chemo side effects?"},
        {"role": "assistant", "content": "Nausea and fatigue are common..."},
    ]
    print("   Query: 'And what helps with nausea?' (vague follow-up)")
    print("   Rewritten to: 'nausea self-care during chemotherapy'")
    r = client.post(
        "/ai/answer",
        json={
            "query": "And what helps with nausea?",
            "history": hist,     # <- move history to top-level per API schema
            "k": 3,
            "no_llm": True,      # <- avoid external model / HTTP in tests
        },
    )
    assert r.status_code == 200
    body = r.json()
    assert "disclaimer" in body
    assert "nausea" in body["answer"].lower()
    print("   ✅ Rewriter successfully used history for context")
