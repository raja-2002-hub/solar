from __future__ import annotations
import os, sys, argparse
import psycopg


def build_dsn() -> str:
    url = os.getenv("AURORA_URL")
    if url:
        return url
    host = os.getenv("AURORA_HOST")
    db = os.getenv("AURORA_DB", "postgres")
    user = os.getenv("AURORA_USER", "postgres")
    pw = os.getenv("AURORA_PASSWORD", "")
    port = os.getenv("AURORA_PORT", "5432")
    ssl = os.getenv("AURORA_SSLMODE", "require")
    return f"postgresql://{user}:{pw}@{host}:{port}/{db}?sslmode={ssl}"


def main() -> int:
    ap = argparse.ArgumentParser(
        description="Check Aurora connection, server_version, and pgvector extension."
    )
    ap.add_argument(
        "--init-vector",
        action="store_true",
        help="CREATE EXTENSION IF NOT EXISTS vector (requires privileges)",
    )
    args = ap.parse_args()

    dsn = build_dsn()
    if not dsn or "@" not in dsn:
        print(
            "ERROR: Aurora DSN is not configured. Set AURORA_URL or AURORA_* envs.",
            file=sys.stderr,
        )
        return 1

    try:
        with psycopg.connect(dsn) as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT current_setting('server_version')")
                row = cur.fetchone()
                if not row:
                    print("ERROR: no server_version row returned", file=sys.stderr)
                    return 1
                ver = row[0]
                print(f"server_version: {ver}")

                if args.init_vector:
                    try:
                        cur.execute("CREATE EXTENSION IF NOT EXISTS vector;")
                        print(
                            "pgvector: ensured (CREATE EXTENSION IF NOT EXISTS vector)"
                        )
                    except Exception as e:
                        print(
                            f"WARNING: could not CREATE EXTENSION vector: {e}",
                            file=sys.stderr,
                        )

                cur.execute(
                    "SELECT extname, extversion FROM pg_extension WHERE extname='vector'"
                )
                row = cur.fetchone()
                if row is None:
                    print("pgvector: NOT INSTALLED", file=sys.stderr)
                    return 1
                print(f"pgvector: installed -> name={row[0]} version={row[1]}")
        return 0
    except Exception as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
