# Test Files Documentation

This document provides an overview of all test files in the project and how to run them.

**All tests should be run inside the Docker container.**

---

## Pytest Test Files

### API Tests

**`test_answer_endpoint_routing.py`** - Tests the main `/ai/answer` endpoint routing and response structure

**`test_answer_metadata.py`** - Verifies that answer responses include required metadata (prompt_id, latency, moderation)

**`test_api_schema.py`** - Validates API request/response schemas and data types

**`test_flags_endpoints.py`** - Tests feature flag endpoints for dynamic configuration

**`test_users_api.py`** - Tests user-related API endpoints (authentication, user management)

**`test_diagnosis_api.py`** - Tests diagnosis CRUD endpoints

### RAG & Query Processing

**`test_citations.py`** - Tests citation extraction and formatting from retrieved documents

**`test_prompt_builder.py`** - Tests prompt construction logic for different query types

**`test_prompt_router.py`** - Tests query routing to appropriate prompt templates

**`test_context_parameters.py`** - Tests context parameter handling (k-value, temperature, etc.)

### Safety & Content Moderation

**`test_redaction.py`** - Unit tests for PII redaction logic (names, emails, phone numbers)

**`test_redaction_api_integration.py`** - Integration test ensuring API redacts PII before RAG processing

**`test_safety_comprehensive.py`** - Comprehensive safety tests for input/output guardrails

### Database & Infrastructure

**`test_aurora_connection.py`** - Tests AWS Aurora PostgreSQL database connectivity

**`test_db_guard.py`** - Tests database connection safety guards and fallbacks

**`test_session.py`** - Tests session management and persistence

**`test_user_diagnosis_tables.py`** - Tests user and diagnosis database table schemas

### Memory & Personalization

**`test_memory_unit.py`** - Unit tests for conversation memory system

**`test_memory_diagnosis_integration.py`** - Tests diagnosis data retrieval and formatting for AI personalization

### Document Ingestion & Processing

**`test_ingestion_pipeline.py`** - Tests document ingestion pipeline (PDF, HTML, TXT, Excel)

**`test_chunk_garbage_detection.py`** - Tests detection of low-quality/garbage chunks

**`test_chunk_quality_evaluation.py`** - Comprehensive chunk quality evaluation across 5 metrics (all chunks)

### Performance & Logging

**`test_conversation_performance.py`** - Tests conversation response time and throughput

**`test_logger.py`** - Tests logging configuration and output

---

## Running Pytest Tests

**Run all tests:**

```bash
docker compose exec api pytest tests/ -v
```

**Run specific test file:**

```bash
docker compose exec api pytest tests/test_answer_endpoint_routing.py -v -s
```

---

## Standalone Scripts & Special Files

### Configuration Files

**`conftest.py`** - Pytest configuration file containing shared fixtures and test setup

### Debug & Development Tools

**`debugger.py`** - Debug utility script (not a test file)

### Interactive/Manual Tests

**`interactive_test.py`** - Interactive test for manually testing Input Guardrails through CLI queries

```bash
docker compose exec api python tests/interactive_test.py
```

**`manual_test_auth.py`** - Manual testing for user login (PASS & FAIL cases)

```bash
docker compose exec api python tests/manual_test_auth.py
```

**`test_classifier_interactive.py`** - Interactive query classifier for testing crisis/diagnosis prediction

```bash
docker compose exec api python tests/test_classifier_interactive.py
```

### Chunk Quality Evaluation

**`test_chunk_quality_metrics.py`** - Core library/engine for chunk quality calculation (not runnable, imported by other tests)

**`test_chunk_quality_sample.py`** - Standalone script for quick chunk quality evaluation (sample of 200 chunks)

```bash
docker compose exec api python tests/test_chunk_quality_sample.py
```

**Note:** To modify sample size or table, edit the file's `SAMPLE_SIZE` and `TABLE_NAME` variables.

---

## Quick Reference

| Task                            | Command                                                                       |
| ------------------------------- | ----------------------------------------------------------------------------- |
| Run all tests                   | `docker compose exec api pytest tests/ -v`                                    |
| Run with verbose output         | `docker compose exec api pytest tests/ -v -s`                                 |
| Run specific file               | `docker compose exec api pytest tests/<filename> -v`                          |
| Run interactive guardrails test | `docker compose exec api python tests/interactive_test.py`                    |
| Run manual auth test            | `docker compose exec api python tests/manual_test_auth.py`                    |
| Quick chunk quality sample      | `docker compose exec api python tests/test_chunk_quality_sample.py`           |
| Full chunk quality eval         | `docker compose exec api pytest tests/test_chunk_quality_evaluation.py -v -s` |

---

## Test Coverage Areas

- API endpoints and routing
- RAG query processing pipeline
- Safety & content moderation
- PII redaction
- Database connectivity
- Memory & personalization
- Document ingestion
- Chunk quality evaluation
- Performance monitoring
- User authentication

---
