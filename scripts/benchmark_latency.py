import csv, time, statistics, os, requests

API_URL = os.getenv("API_URL", "http://localhost:8000/ai/answer")
TIMEOUT = int(os.getenv("BENCH_TIMEOUT", "60"))
RETR_KEYS = ("chunks", "top_chunks", "citations", "sources")

def has_retrieval(resp_json: dict) -> bool:
    for k in RETR_KEYS:
        v = resp_json.get(k)
        if isinstance(v, list) and len(v) > 0:
            return True
    return False

def run_once(k=3, use_llm=False, csv_path="data/eval/gold_v1.csv"):
    times = []
    total = used = skipped = 0
    with open(csv_path, newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for i, row in enumerate(reader, start=1):
            q = (row.get("prompt") or "").strip()
            hid = (row.get("hospital_id") or "").strip() or None
            if not q:
                continue
            payload = {"query": q, "k": int(k)}
            if hid:
                payload["hospital_id"] = hid
            if not use_llm:
                payload["no_llm"] = True
            total += 1
            t0 = time.perf_counter()
            try:
                r = requests.post(API_URL, json=payload, timeout=TIMEOUT)
                dt = time.perf_counter() - t0
                if r.ok and has_retrieval(r.json()):
                    times.append(dt); used += 1
                    print(f"[{i:02}] used  {dt:.2f}s  {q[:60]!r}")
                else:
                    skipped += 1
                    print(f"[{i:02}] skip  (no retrieval)  {q[:60]!r}")
            except Exception as e:
                skipped += 1
                print(f"[{i:02}] skip  (error: {e})  {q[:60]!r}")

    if not times:
        print(f"\nResults (k={k}, llm={use_llm}): used=0/{total}, skipped={skipped}")
        return None

    p50 = statistics.median(times)
    p95 = sorted(times)[max(int(len(times)*0.95)-1, 0)]
    print(f"\nResults (k={k}, llm={use_llm}): used={used}/{total}, skipped={skipped}, "
          f"P50={p50:.2f}s, P95={p95:.2f}s")

if __name__ == "__main__":
    for k in (3, 5, 8):
        print(f"\n=== Running benchmark with k={k} (no LLM) ===")
        run_once(k=k, use_llm=False)