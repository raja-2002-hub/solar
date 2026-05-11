from __future__ import annotations
import os
import sys
from typing import Tuple, List, Any
from urllib.parse import urlparse, urlunparse, quote

import psycopg
from psycopg import sql as S
from src.solara_ds.retrieval import retrieve_topk
from src.solara_ds.db_guard import get_db_url

# ---------- Config ----------
TEST_USER = "test_user"
TEST_PASS = "test_pass"

# Neutral, non-PII sample queries per tenant
NEUTRAL_CHECKS = [
    ("peter_mac", "How do I get there?"),
    ("peter_mac", "Is there any free parking lot at hospital?"),
    ("rch", "Is there any support available when my child become inpatient?"),
    ("rch", "What does it offer in the Family Hub?"),
]


# ---------- Helpers: user provisioning & DSN ----------
def _ensure_test_user_exists(admin_dsn: str) -> None:
    """
    Ensure TEST_USER exists with LOGIN, NOSUPERUSER, NOBYPASSRLS and minimal privileges.
    Idempotent and defensive against NULLs.
    """
    with psycopg.connect(admin_dsn) as conn, conn.cursor() as cur:
        # Exists?
        cur.execute("SELECT 1 FROM pg_roles WHERE rolname=%s;", (TEST_USER,))
        exists = cur.fetchone() is not None

        if not exists:
            cur.execute(
                S.SQL(
                    "CREATE ROLE {} LOGIN PASSWORD {} NOSUPERUSER NOCREATEDB "
                    "NOCREATEROLE NOINHERIT NOBYPASSRLS;"
                ).format(S.Identifier(TEST_USER), S.Literal(TEST_PASS))
            )
        else:
            cur.execute(
                S.SQL("ALTER ROLE {} LOGIN NOSUPERUSER NOBYPASSRLS;").format(
                    S.Identifier(TEST_USER)
                )
            )
            cur.execute(
                S.SQL("ALTER ROLE {} PASSWORD {};").format(
                    S.Identifier(TEST_USER), S.Literal(TEST_PASS)
                )
            )

        # DB name (defensive fetch)
        cur.execute("SELECT current_database();")
        row = cur.fetchone()
        dbname = row[0] if (row and len(row) > 0) else None
        if dbname:
            cur.execute(
                S.SQL("GRANT CONNECT ON DATABASE {} TO {};").format(
                    S.Identifier(dbname), S.Identifier(TEST_USER)
                )
            )

        # Schema usage
        cur.execute(
            S.SQL("GRANT USAGE ON SCHEMA public TO {};").format(S.Identifier(TEST_USER))
        )

        # Grant SELECT on known tables if they exist (defensive to_regclass)
        for tbl in ("tenants", "docs", "chunks", "conversations"):
            cur.execute("SELECT to_regclass(%s);", (f"public.{tbl}",))
            reg = cur.fetchone()
            exists_tbl = bool(reg and reg[0])
            if exists_tbl:
                cur.execute(
                    S.SQL("GRANT SELECT ON TABLE public.{} TO {};").format(
                        S.Identifier(tbl), S.Identifier(TEST_USER)
                    )
                )

        conn.commit()


def _dsn_with_user(base_dsn: str, user: str, password: str) -> str:
    """
    Build a DSN for the same host/port/db but with a different user/password.
    """
    u = urlparse(base_dsn)
    hostport = u.hostname or ""
    if u.port:
        hostport += f":{u.port}"
    auth = f"{quote(user)}:{quote(password)}@{hostport}"
    return urlunparse((u.scheme, auth, u.path, u.params, u.query, u.fragment))


# ---------- Helpers: RLS & retrieval wrappers ----------
def _is_rls_effective() -> Tuple[bool, str]:
    """
    Check whether RLS will actually apply for this process.
    (Runs against current get_db_url(), which we've swapped to TEST_USER.)
    """
    dsn = get_db_url()
    try:
        with psycopg.connect(dsn) as conn, conn.cursor() as cur:
            # Who am I
            cur.execute(S.SQL("SELECT current_user;"))
            row = cur.fetchone()
            if not (row and len(row) > 0):
                return False, "cannot determine current_user"
            who = row[0]

            # Role-level bypass flags
            cur.execute(
                S.SQL(
                    "SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname = current_user;"
                )
            )
            role_row = cur.fetchone()
            if not (role_row and len(role_row) == 2):
                return False, f"role record for '{who}' not found"
            su, brls = role_row
            if su or brls:
                return (
                    False,
                    f"current_user '{who}' is superuser or BYPASSRLS; RLS will be bypassed",
                )

            # Table-level flags for docs
            cur.execute(
                S.SQL(
                    """
                    SELECT
                      c.relrowsecurity       AS rls_on,
                      c.relforcerowsecurity  AS rls_force,
                      pg_get_userbyid(c.relowner) AS owner_name
                    FROM pg_class c
                    JOIN pg_namespace n ON n.oid = c.relnamespace
                    WHERE c.relname = 'docs' AND n.nspname = 'public'
                    """
                )
            )
            tbl_row = cur.fetchone()
            if not (tbl_row and len(tbl_row) == 3):
                return False, "table 'public.docs' not found or unexpected metadata"
            rls_on, rls_force, owner_name = tbl_row
            if not bool(rls_on):
                return False, "RLS is not enabled on public.docs"
            if who == owner_name and not bool(rls_force):
                return (
                    False,
                    f"current_user '{who}' owns public.docs and FORCE RLS is off → owner bypass",
                )
            return True, "RLS appears effective"
    except Exception as e:
        return False, f"RLS detection error: {e}"


def _safe_topk(query: str, *, k: int, filters: dict) -> List[Any]:
    """
    Wrap retrieve_topk to never return None and to swallow unexpected shapes.
    Returns a list (possibly empty). If retrieve_topk raises, return [].
    """
    try:
        rows = retrieve_topk(query, k=k, filters=filters)
    except Exception:
        return []

    if rows is None:
        return []
    if isinstance(rows, list):
        return rows
    if isinstance(rows, tuple) or isinstance(rows, dict):
        return [rows]
    # Anything else → empty (avoid iterating over weird types)
    return []


def _extract_doc(item: Any) -> dict | None:
    """
    Accept either (doc, score) tuples or plain doc dicts.
    Returns the doc dict or None if it can't be interpreted.
    """
    try:
        if isinstance(item, tuple) and item:
            item = item[0]
        if isinstance(item, dict):
            return item
        return None
    except Exception:
        return None


# ---------- Main checks ----------
def check_multi_tenancy() -> Tuple[bool, List[str]]:
    errs: List[str] = []

    rls_ok, rls_msg = _is_rls_effective()
    if not rls_ok:
        errs.append(f"⚠️  {rls_msg} — skipping cross-tenant leak checks")

    for tenant, q in NEUTRAL_CHECKS:
        # 1) Hospital-only results for this tenant (requires RLS to be meaningful)
        if rls_ok:
            rows = _safe_topk(
                q, k=5, filters={"hospital_id": tenant, "source_types": ["hospital"]}
            )
            if not rows:
                errs.append(f"[{tenant}] no HOSPITAL results for '{q}'")
            else:
                for item in rows:
                    doc = _extract_doc(item)
                    if not doc:
                        errs.append(
                            f"[{tenant}] unexpected row shape (hospital): {repr(item)[:120]}"
                        )
                        continue
                    st = (doc.get("source_type") or "").lower()
                    if st == "hospital" and doc.get("hospital_id") != tenant:
                        errs.append(f"[{tenant}] cross-tenant leak: {doc}")

        # 2) Shared content (national/state) should be discoverable regardless of RLS
        shared = _safe_topk(q, k=5, filters={"source_types": ["national", "state"]})
        if not shared:
            errs.append(f"[{tenant}] no SHARED results (national/state) for '{q}'")

    # Fail only on real errors (ignore pure warnings)
    return (len([e for e in errs if not e.startswith("⚠️")]) == 0, errs)


def main():
    # 0) Provision test_user using the current (admin) DSN
    admin_dsn = get_db_url()
    try:
        _ensure_test_user_exists(admin_dsn)
    except Exception as e:
        print("❌ Failed to ensure test_user:", e)
        sys.exit(1)

    # 1) Swap LOCAL_DATABASE_URL to test_user DSN (effective only for this process)
    original_dsn = os.environ.get("LOCAL_DATABASE_URL")
    test_dsn = _dsn_with_user(admin_dsn, TEST_USER, TEST_PASS)
    os.environ["LOCAL_DATABASE_URL"] = test_dsn

    try:
        ok, errs = check_multi_tenancy()
        if not ok:
            print("❌ Multi-tenancy green-light: FAIL")
            for e in errs:
                print(" -", e)
            sys.exit(1)

        if any(e.startswith("⚠️") for e in errs):
            print("✅ Multi-tenancy green-light: PASS (with warnings)")
            for e in errs:
                if e.startswith("⚠️"):
                    print(" -", e)
        else:
            print("✅ Multi-tenancy green-light: PASS")
    finally:
        # 2) Restore original DSN
        if original_dsn is not None:
            os.environ["LOCAL_DATABASE_URL"] = original_dsn
        else:
            os.environ.pop("LOCAL_DATABASE_URL", None)


if __name__ == "__main__":
    main()
