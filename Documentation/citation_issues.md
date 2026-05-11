**DS-235 — Audit of Citation Accuracy and Root Causes**

**Summary**

An audit of the existing citation system was conducted to establish a baseline accuracy, identify error categories, perform root cause analysis, and outline an improvement plan. The findings highlight significant gaps in source attribution, date handling, clickable link rendering, and metadata consistency. These issues directly impact user trust and system reliability, and they justify the subsequent work planned under DS-236, DS-237, and related tasks.

**Baseline Accuracy Measurement**

A 10-query evaluation set was executed using the scripts/audit_citations.py utility, targeting the /ai/answer endpoint in retrieval-only mode. The output was stored in data/eval/citation_audit.csv with the following fields: query, answer, citations, citation_urls, error.

**Pass criteria for baseline measurement:**

- Citation includes a valid source name (not “Unknown”).
- Citation includes a valid date (year or month/year) when available.
- At least one citation is exposed as a clickable URL.
- Duplicate links are not present.

**Result:**

- 0 of 10 responses satisfied the strict pass criteria.
- Accuracy baseline: **0%**.
- Observed behavior included missing URLs, placeholders such as “Unknown — n.d.”, and duplicate link rendering in some outputs.

**Error Categorization and Prioritization**

**Priority 1 (Critical):**

1. **Missing clickable URLs**: The citation_urls field was consistently empty, leaving no way to verify sources.
2. **Date loss (“n.d.”)**: Citations defaulted to “n.d.” even when update dates were available in source metadata.
3. **Unknown sources**: Several citations were attributed to “Unknown” due to metadata mismatches.
4. **Duplicate rendering**: URLs were shown both as raw text and as a formatted string, creating unnecessary duplication.

**Priority 2 (High):**

5\. **No citations for moderation responses**: Some queries triggered moderation answers with no citations or error flagging.  
6\. **Title missing (“Untitled”)**: Absence of a title column in the schema led to “Untitled” placeholders in formatted outputs.

**Priority 3 (Medium):**

7\. **Day-level precision errors**: Schema only supported month, year, and unknown, while ingestion attempted to insert day-level precision, causing transaction failures and missing documents.

**Root Cause Analysis**

- **Incomplete metadata capture**: Resource metadata (title, last updated date) was not extracted during ingestion, leading to missing year/month and fallback values (“n.d.”, “Untitled”).
- **Schema mismatch**: The database schema rejected day-level precision values, interrupting ingestion and leaving gaps in available sources.
- **Dual citation pipelines**: The system produced both human-readable strings and citation_urls, resulting in duplicate entries and inconsistent rendering.
- **Identifier mismatches**: File slugs and metadata keys were not consistently aligned, producing “Unknown” source names.
- **Rendering limitations**: Frontend displayed plain-text strings rather than hyperlinks, causing clickable links to be lost.

**Improvement Plan**

1. **Ingestion & Metadata**
    - Implement ingestion from the master Excel file (scripts/ingest_resources_from_excel.py) to extract titles, URLs, and “Last updated” dates.
    - Store metadata in data/resources_metadata.json with source_year, source_month, and source_date_precision.
    - Collapse parsed day-level dates to month precision to maintain schema compatibility.
2. **Schema Updates**
    - Extend docs schema (db/init/002-schema.sql) to include title TEXT.
    - Align source_date_precision with supported values (month, year, unknown).
3. **Citation Formatting & Rendering**
    - Update src/solara_ds/citations.py to consistently format citations as:  
        Title (Source, Month Year | Year | n.d.; accessed …).
    - Deduplicate citations in format_citations() to prevent repetition.
    - Ensure only citation_urls are exposed for clickable link rendering.
4. **Validation & Testing**
    - Align tests/test_citations.py with the new citation formatting rules.
    - Remove obsolete video citation test cases.
    - Add coverage for n.d. fallback, year-only, and month-year handling.
    - Ensure automated testing validates both formatting and accuracy improvements.
5. **Operational Safeguards**
    - Introduce logging for unmapped or failed metadata entries.
    - Gracefully skip ingestion rows that cannot be reconciled with schema expectations.

**Acceptance Criteria Mapping**

1. **Citation accuracy baseline measured** — Completed.
    - Baseline audit established
2. **Error types categorized and prioritized** — Completed.
    - P1, P2, and P3 categories defined with clear examples.
3. **Root cause analysis completed** — Completed.
    - Detailed causes identified across ingestion, schema, and rendering layers.
4. **Improvement plan documented** — Completed.
    - Clear roadmap defined and implemented in subsequent subtasks

**Conclusion**

The audit demonstrates that the pre-fix citation system did not meet the accuracy requirements and exposed significant risks in trust and verification. The classification of issues and root cause analysis provides a defensible foundation for subsequent corrective work. The improvement plan ensures that citations will become reliable, properly attributed, date-accurate, and consistently clickable, enabling the achievement of the overall DS-234 target of >98% accuracy.