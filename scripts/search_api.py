"""
CLI client for the RAG API (standard path):
- Reads a query (CLI or prompt)
- Calls http://localhost:8000/ai/answer
- Prints answer + citations

Usage:
  docker compose exec api python -m scripts.search_api --q "treatment guidelines"
  docker compose exec api python -m scripts.search_api --q "..." --k 5 --hospital "svha" --no-llm

Env:
  API_BASE (default: http://localhost:8000)
"""

from __future__ import annotations
import os, sys, argparse, requests
from typing import Any, Dict

DEFAULT_API_BASE = os.getenv("API_BASE", "http://localhost:8000").rstrip("/")
TIMEOUT_SECS = 30


# Compact formatter: normalize citation (str or dict) into a single human-readable line.
def _fmt_citation(c: Any) -> str:
    # Accept both plain strings and dict-shaped citations
    if isinstance(c, str):
        return c
    if isinstance(c, dict):
        # Try a few common fields; fall back to compact repr
        src = c.get("source_name") or c.get("source") or c.get("doc_id") or "source"

        # prefer raw string date; else format year-month if precision says "month"
        date = c.get("date") or c.get("source_date_raw")
        if not date:
            y = c.get("source_year")
            m = c.get("source_month")
            prec = (c.get("source_date_precision") or "").lower()
            if y:
                if prec == "month" and m:
                    date = f"{int(y):04d}-{int(m):02d}"
                else:
                    date = f"{int(y):04d}"

        title = c.get("title") or c.get("topic")

        parts = []
        if src:
            parts.append(str(src))
        if date:
            parts.append(str(date))
        if title:
            parts.append(str(title))
        return " — ".join(parts) if parts else str(c)
    return str(c)


# Add near _fmt_citation
def _norm_textish(x: Any) -> str:
    """
    Normalize possibly-structured fields (str/dict/list) into a compact string.
    Useful for 'safety', 'moderation', 'disclaimer', or 'answer' fields that may
    come as dicts in some deployments.
    """
    if x is None:
        return ""
    if isinstance(x, str):
        return x.strip()
    if isinstance(x, dict):
        parts = []
        for k in ("class", "label", "decision", "status", "category", "action"):
            v = x.get(k)
            if isinstance(v, str) and v.strip():
                parts.append(v.strip())
        for k in ("reason", "reasons"):
            v = x.get(k)
            if isinstance(v, list):
                parts.extend(str(i).strip() for i in v if i)
            elif isinstance(v, str) and v.strip():
                parts.append(v.strip())
        # Optional extra fields
        for k in ("match", "score"):
            v = x.get(k)
            if v is not None:
                parts.append(str(v).strip())
        return " | ".join(parts).strip()
    if isinstance(x, list):
        return " | ".join(_norm_textish(i) for i in x if i)
    return str(x).strip()


# CLI entrypoint: parse args, call /ai/answer, handle errors, and print results.
def main():
    ap = argparse.ArgumentParser(description="Standard CLI: call /ai/answer")
    ap.add_argument("--q", "--query", dest="query", type=str, help="Query string")
    ap.add_argument("--k", type=int, default=3, help="Top-k (default: 3)")
    ap.add_argument("--hospital", type=str, default=None, help="Hospital ID (optional)")
    ap.add_argument(
        "--no-llm", action="store_true", help="Retrieve-only (no generation)"
    )
    ap.add_argument(
        "--api",
        type=str,
        default=DEFAULT_API_BASE,
        help="Base API BASE (default from API_BASE env)",
    )
    args = ap.parse_args()

    if args.k <= 0:
        raise SystemExit("k must be > 0")

    query = args.query or input("Enter your query: ").strip()
    if not query:
        raise SystemExit("Empty query.")

    base = (args.api or DEFAULT_API_BASE).rstrip("/")
    url = f"{base}/ai/answer"
    payload: Dict[str, Any] = {"query": query, "k": args.k}
    if args.hospital:
        payload["hospital_id"] = args.hospital
    if args.no_llm:
        payload["no_llm"] = True

    print(f"\n🔎 Query: {query}")
    print(f"🌐 URL:   {url}")

    try:
        r = requests.post(url, json=payload, timeout=TIMEOUT_SECS)
        r.raise_for_status()
        data = r.json()
    except requests.HTTPError as e:
        body = (e.response.text or "").strip() if e.response is not None else ""
        code = e.response.status_code if e.response is not None else "?"
        print(f"\n❌ HTTP {code} error\n{body}")
        sys.exit(1)
    except Exception as e:
        print(f"\n❌ Request failed: {e}\nPayload: {payload}")
        sys.exit(1)

    answer = _norm_textish(data.get("answer"))
    citations = data.get("citations") or []
    safety_raw = data.get("safety") or data.get("moderation")
    disclaimer = _norm_textish(data.get("disclaimer"))

    print("\n🟩 Answer")
    print(answer or "(empty)")

    if citations:
        print("\n🔗 Citations")
        for i, c in enumerate(citations, 1):
            print(f"[{i}] {_fmt_citation(c)}")

    if safety_raw:
        # Enhanced safety output with component information and blocking reasons
        safety_str = _norm_textish(safety_raw)
        if isinstance(safety_raw, dict):
            component = safety_raw.get('component')
            reasons = safety_raw.get('reasons', [])
            
            # Format component description
            if component == "input_guardrails":
                component_desc = "AWS Input Guardrails"
            elif component == "fallback_local":
                component_desc = "Local Fallback Patterns"
            elif component == "output_guardrails":
                component_desc = "AWS Output Guardrails"
            elif component is None or component == "":
                component_desc = "Not blocked"
            else:
                component_desc = component or "Unknown"
            
            # Display safety info with component (reason is already in safety_str)
            if component_desc == "Not blocked":
                print(f"\n🛡️  Safety/Moderation: {safety_str}")
            else:
                print(f"\n🛡️  Safety/Moderation: {safety_str} | Blocked by: {component_desc}")
        else:
            print(f"\n🛡️  Safety/Moderation: {safety_str}")

    # Avoid printing the disclaimer twice if it's already appended in the answer
    if disclaimer and disclaimer not in answer:
        print(f"\nℹ️  Disclaimer: {disclaimer}")

    print()


if __name__ == "__main__":
    main()
