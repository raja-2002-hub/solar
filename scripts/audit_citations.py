import os
import csv
import requests

API_BASE = os.getenv("API_BASE", "http://localhost:8000")
ANSWER_EP = os.getenv("ANSWER_EP", "/ai/answer")

# 👇 Map queries to your available docs (1 per file ideally)
QUERIES = [
    "advance care planning",        # advance-care-planning.txt
    "uterine cancer",               # uterine-cancer.txt
    "cancer treatment",             # cancer-treatment.txt
    "emotions and cancer",          # emotions-and-cancer-booklet.pdf
    "chemotherapy safety",          # eviQ-PI-3095-Chemotherapy-safety-at-home.pdf
    "extravasation care",           # ID-3027-Care-at-home-after-an-extravasation.pdf
    "chemotherapy side effects",    # html/eviQ
    "mental health cancer",         # html/Carer Gateway
    "living well after cancer",     # html/Living Well
    "coping with emotional effects" # html/Cancer Australia
]

OUTFILE = "data/eval/citation_audit.csv"

def query_api(q: str, k: int = 2):
    url = f"{API_BASE}{ANSWER_EP}"
    payload = {"query": q, "k": k, "no_llm": True}  # force retrieval-only
    try:
        resp = requests.post(url, json=payload, timeout=30)
        resp.raise_for_status()
        return resp.json()
    except Exception as e:
        return {"error": str(e)}

def main():
    os.makedirs("data/eval", exist_ok=True)
    with open(OUTFILE, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["query", "answer", "citations", "citation_urls", "error"])
        for q in QUERIES:
            print(f"🔎 Querying: {q}")
            result = query_api(q)
            writer.writerow([
                q,
                result.get("answer", ""),
                "; ".join(result.get("citations", [])),
                "; ".join(result.get("citation_urls", [])),
                result.get("error", "")
            ])
    print(f"\n✅ Audit results saved to {OUTFILE}")

if __name__ == "__main__":
    main()
