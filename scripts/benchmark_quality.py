# scripts/benchmark_quality.py
'''

WAITING FOR THE DATA INGESTION TO TEST THE RETREIVAL + API/ANSWER RESPONSE LATENCIES

'''
import csv, os, requests, json, re
from typing import List, Dict, Any

API_URL = os.getenv("API_URL", "http://localhost:8000/ai/answer")
TIMEOUT = int(os.getenv("BENCH_TIMEOUT", "60"))
CSV_PATH = os.getenv("GOLD_CSV", "data/eval/gold_v1.csv")

def _split_list(s: str) -> List[str]:
    return [x.strip() for x in (s or "").split(",") if x.strip()]

def _contains_any(text: str, needles: List[str]) -> bool:
    t = text.lower()
    return any(n.lower() in t for n in needles)

def _cit_urls(resp: Dict[str, Any]) -> List[str]:
    urls = []
    for c in resp.get("citations", []):
        if isinstance(c, dict):
            u = c.get("url") or c.get("source_url") or c.get("href")
            if u: urls.append(u)
    return urls

def _top_text(resp: Dict[str, Any]) -> str:
    # concatenate contents from top chunks if present
    buf = []
    for c in resp.get("top_chunks", []) or resp.get("chunks", []):
        if isinstance(c, dict):
            ct = c.get("content") or ""
        else:
            ct = str(c)
        if ct: buf.append(ct)
    return " \n".join(buf)

def evaluate_k(k: int, limit: int = 0) -> Dict[str, Any]:
    rows, kw_hits, url_hits, both_hits = 0, 0, 0, 0
    samples = []  # keep a few examples to paste into Confluence
    with open(CSV_PATH, newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            q = (row.get("prompt") or "").strip()
            if not q: continue
            rows += 1
            exp_kw = _split_list(row.get("expected_keywords", ""))
            exp_urls = _split_list(row.get("expected_source_urls", ""))

            payload = {"query": q, "k": k, "no_llm": True}
            r = requests.post(API_URL, json=payload, timeout=TIMEOUT)
            if not r.ok:
                continue
            resp = r.json()
            text = _top_text(resp)
            urls = _cit_urls(resp)

            kw_ok = bool(exp_kw) and _contains_any(text, exp_kw)
            url_ok = bool(exp_urls) and any(any(uexp in (u or "") for uexp in exp_urls) for u in urls)

            if kw_ok: kw_hits += 1
            if url_ok: url_hits += 1
            if kw_ok and url_ok: both_hits += 1

            if len(samples) < 5:
                samples.append({
                    "prompt": q[:120],
                    "k": k,
                    "kw_hit": kw_ok,
                    "url_hit": url_ok,
                    "found_urls": urls[:3],
                    "matched_keywords": [kw for kw in exp_kw if kw.lower() in text.lower()]
                })

            if limit and rows >= limit:
                break

    return {
        "k": k,
        "rows": rows,
        "kw_hit_rate": (kw_hits / rows) if rows else 0.0,
        "url_hit_rate": (url_hits / rows) if rows else 0.0,
        "both_hit_rate": (both_hits / rows) if rows else 0.0,
        "samples": samples
    }

if __name__ == "__main__":
    import pprint
    out = []
    for k in (3,5,8):
        out.append(evaluate_k(k))
    pprint.pp(out, width=120)
