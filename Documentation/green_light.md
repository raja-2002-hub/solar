# Green-light tests

## Run locally

```bash
make greenlight
```

## What this runs

- Executes `python -m scripts.green_light`.
- Provisions a safe DB role `test_user` with `LOGIN`, no `SUPERUSER`, no `BYPASSRLS`. If it already exists, it is adjusted to these flags.
- Temporarily switches this process to use `test_user` by rewriting the DSN.
- Performs multi-tenancy leak checks and shared-content checks through the real retrieval path.

## Behavior when RLS is not truly active

- If the current DB role would bypass RLS, the script prints a clear warning and skips cross-tenant leak checks.
- It still verifies national and state availability so you get useful signal on laptops.

## Example final lines you might see

```
✅ Multi-tenancy green-light: PASS

✅ Multi-tenancy green-light: PASS (with warnings) (for example when the DB user bypasses RLS)

❌ Multi-tenancy green-light: FAIL (followed by specific reasons)
```

## For CI or broader coverage

```bash
pytest -k "greenlight or multi_tenancy or retrieval_logic or guardrails"
```

## Summary for stakeholders

### Goal
Ensure the system never mixes information between hospitals and always allows access to national and state guidance.

### How we check
A small automated script asks neutral questions under each hospital and confirms that it only sees that hospital’s documents and that it still finds shared documents.

### How to read the result
- **PASS** means isolation looks good and shared content is accessible.
- **PASS with warnings** means isolation looks good, but the local developer is using a powerful DB role that bypasses database-level isolation. In production we use a restricted role, so this is a local warning only.
- **FAIL** means we caught a regression that should be fixed before a demo or release.

## What the green-light does

### Switches into an isolated DB user
- Creates `test_user` if missing and grants minimal `SELECT` and `USAGE` on `tenants`, `docs`, `chunks`, and `conversations`.
- This avoids the common surprise that a superuser bypasses RLS entirely.

### Checks if RLS will actually apply
- Confirms the current user is not `SUPERUSER` and not `BYPASSRLS`.
- Confirms table `public.docs` has RLS enabled. If the table owner equals the current user, confirms `FORCE RLS` is on.
- If these are not true, prints a warning and skips the RLS-only assertions. Shared-content checks still run.

### Runs the retrieval probes
- For each `(tenant, neutral query)` pair, fetches **hospital-only** results. These checks are meaningful only when RLS is effective.
- Separately fetches **shared content** (national and state) to confirm common guidance is still discoverable for everyone.

**Failure rules:**
- If any hospital query returns a document from another tenant then **FAIL**.
- If shared content yields zero results for simple queries then **FAIL**.

## What you will see

### Pass with warnings when the DB role bypasses RLS
```
✅ Multi-tenancy green-light: PASS (with warnings)
 - ⚠️ current_user 'raguser' is superuser or BYPASSRLS; RLS will be bypassed — skipping cross-tenant leak checks
```

### Hard fail when a leak is detected
```
❌ Multi-tenancy green-light: FAIL
 - [peter_mac] cross-tenant leak: { ... offending doc row ... }
```

## End-to-end tests with pytest

### Run the broader set
```bash
pytest -k "greenlight or multi_tenancy or retrieval_logic or guardrails"
```

### What this covers
- **Multi-tenancy isolation** in `tests/test_multi_tenancy.py`. Creates two tenants with docs. With `tenant_context(A)`, docs from B must not appear. Symmetric for B.
- **Retrieval logic** for candidate set and ordering. Hospital-first retrieval, then national and state fallback.
- **Guardrails** for input and output safety. Benign questions pass. Dosage, diagnosis, jailbreak, and crisis are blocked or escalated as specified.
- **Chunking sanity**. Sentence-aware chunks, no obvious fragment edges, optional deduplication by content hash.

## Troubleshooting for developers

### You see PASS with warnings but want strict checks locally
- Use the provided `test_user` role. The script already does this for green-light.
- Ensure migration `0011_enable_rls_docs_chunks` is applied so RLS exists and is enforced.

### Zero results for hospital queries
- Confirm `docs` rows have `source_type = 'hospital'` and a valid `hospital_id`.
- The app or session must set `SET LOCAL app.tenant_id = '<hospital_id>'`. The code already does this on retrieval.

### Shared content missing
- Confirm national and state docs have `hospital_id = NULL` and `source_type IN ('national','state')`.

### Leaky results
- Re-check that RLS policies were created correctly in migration `0011`.
- Verify retrieval sets the session variable before any SQL and that the SQL filters match the intended scope.