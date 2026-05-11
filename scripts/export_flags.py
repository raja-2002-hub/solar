# Purpose: export flagged rows to CSV with timestamps converted to Australia/Melbourne time (DST-aware).
# Note: The container must have tzdata installed so ZoneInfo can load the timezone database
#       (see Dockerfile: apt-get install -y --no-install-recommends tzdata).

import os, csv, psycopg
from datetime import datetime, timezone
from zoneinfo import ZoneInfo
from src.solara_ds.db_guard import get_db_url

# Target local timezone for reporting (handles daylight saving automatically)
MEL_TZ = ZoneInfo("Australia/Melbourne")


def _to_melbourne(ts) -> str:
    """
    Convert a DB timestamp (assumed UTC or timezone-aware) into Melbourne local time
    and format as ISO-like string. If the value is None, return empty string.

    - If the DB returns timezone-aware timestamps, we just astimezone(MEL_TZ).
    - If they are naive (no tzinfo), we treat them as UTC (common in server-side defaults).
    """
    if ts is None:
        return ""
    if isinstance(ts, str):
        # Defensive: some drivers can return text; try parsing
        try:
            ts = datetime.fromisoformat(ts.replace("Z", "+00:00"))
        except Exception:
            return ts  # fall back to raw text
    if ts.tzinfo is None:
        ts = ts.replace(tzinfo=timezone.utc)
    return ts.astimezone(MEL_TZ).strftime(
        "%Y-%m-%d %H:%M:%S%z"
    )  # e.g., 2025-03-12 09:15:23+1100


def main():
    # Output directory + filename include local Melbourne time for operator convenience
    out_dir = "data/eval"
    os.makedirs(out_dir, exist_ok=True)
    stamp = datetime.now(MEL_TZ).strftime("%Y%m%d_%H%M")  # filename uses local time
    out = f"{out_dir}/flags_{stamp}.csv"

    db_url = get_db_url()
    with psycopg.connect(db_url) as conn, conn.cursor() as cur:
        cur.execute(
            """
            SELECT created_at, session_id, user_id, reason_code, notes,
                   query_text, answer_text, router_prompt, latency_ms, k_used
            FROM flags
            ORDER BY created_at DESC
            """
        )
        rows = cur.fetchall()

    # Write CSV with created_at converted to Melbourne local time
    with open(out, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, quoting=csv.QUOTE_MINIMAL)
        w.writerow(
            [
                "created_at",  # explicit column name to avoid confusion with UTC
                "session_id",
                "user_id",
                "reason_code",
                "notes",
                "query_text",
                "answer_text",
                "router_prompt",
                "latency_ms",
                "k_used",
            ]
        )
        for row in rows:
            # Row shape matches SELECT above; index 0 is created_at
            created_at_local = _to_melbourne(row[0])
            w.writerow((created_at_local, *row[1:]))

    print(f"✅ Exported {len(rows)} to {out}")


if __name__ == "__main__":
    main()
