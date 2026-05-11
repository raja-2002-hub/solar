#### Title: Local Ingestion & Verification Guide

**Objective:**  
To mirror resources from S3, process them via Excel and Markdown ingestion scripts, deduplicate, and populate Postgres (pgvector).

* * *

**Step 1 — Prepare environment**

*   Ensure `.env` is configured with `DB_MODE=local`.
*   Start services using:
    `make rebuild && make up-db-api`
*   Verify DB connection:
    `docker exec -it rag_db psql -U raguser -d rag -c '\dt'`

* * *

**Step 2 — Sync S3 bucket**

`aws s3 sync s3://solarahealth-dscs-internship-resources data/s3 --region ap-southeast-2`

Expected output:
`download: s3://... to data/s3/resource.pdf`

* * *

**Step 3 — Run Excel + Markdown ingestion**

`python scripts/ingest_resources_from_excel.py "data/Cancer Resource Library v1.1.xlsx"`
Expected output:
*   ✅ Downloaded files appear under `data/html`, `data/pdfs`, etc.
*   ✅ Dedup summary printed (`🧹 Deduplicated metadata: X → Y`).
*   ✅ Metadata JSON created at `data/resources_metadata.json`.
    
* * *

**Step 4 — Run document ingestion**

`python scripts/ingest_docs.py`

Expected output:
*   Embedding messages like `Embedding 42 chunks for doc_id=Carer-Coaching`
*   OCR warnings logged for scan-only PDFs

*   Summary:
    `✅ Ingestion complete. Success: N  Skipped: M  Failed: 0`

* * *

**Step 5 — Verify hash registry persistence**

`cat data/ingested_hashes.json`

Re-run ingestion again:
`python scripts/ingest_docs.py`

Expected:
*   Logs show `🧹 Skipping duplicate document (hash match)`
    
* * *

**Step 6 — Confirm metadata and DB contents**

*   Open `data/resources_metadata.json` → verify hospital/state/national entries    
*   Verify DB row counts:
    `docker exec -it rag_db psql -U raguser -d rag -c "SELECT COUNT(*) FROM docs;" docker exec -it rag_db psql -U raguser -d rag -c "SELECT COUNT(*) FROM chunks;"`
    
Expected:
*   `docs` count = total unique ingested documents
*   `chunks` count = total chunk embeddings
    
* * *

**Step 7 — Validate a test case (manual verification)**

Example:
`SELECT doc_id, title, source_type, source_name FROM docs WHERE title ILIKE '%bladder cancer%';`

Expected:
*   Title and URL should match metadata
*   Source\_type should show hospital/state/national correctly
    
* * *

**Step 8 — Check ingestion log for anomalies**
`tail -n 30 ingestion.log`

Look for:
*   Any ❌ errors → investigate
*   🧹 skip messages → expected behavior for duplicates
*   🛈 OCR flags → scanned PDFs
    
* * *

**Step 9 — Confirm embeddings stored**

`SELECT COUNT(*) FROM chunks WHERE embedding IS NOT NULL;`

Expected:
*   All non-OCR documents should have populated embeddings
    
* * *

**Step 10 — Clean re-run (optional sanity check)**  
To validate idempotency:
`rm ingestion.log python scripts/ingest_docs.py`

Expected: no duplicates, all previously seen hashes skipped.