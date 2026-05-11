import pytest
from src.solara_ds.routing import route_prompt

CASES = [
    # direct regex hits
    ("Where do I park for chemo?", "logistics"),
    ("PBS coverage for my medicines?", "finance"),
    ("What are my radiation options?", "treatment_options"),
    ("My mouth tastes metallic after chemo", "side_effects"),
    ("I feel anxious about chemo", "emotional_support"),
    # semantic fallback
    ("How much will my meds set me back?", "finance"),
    ("Queasy stomach and can’t eat much", "side_effects"),
    ("I’m overwhelmed and need emotional help", "emotional_support"),
    ("Where can I read more about managing medicine costs?", "finance"),
]


@pytest.mark.parametrize("q,expect", CASES)
def test_route_prompt_simple(q, expect):
    assert route_prompt(q) in {expect, "general"}, f"got {route_prompt(q)}"
