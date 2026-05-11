# Complete Safety Components Reference Table

## Quick Reference: All Safety Checks

| # | Component | Detection Method | Patterns/Triggers | Response | Escalation | Priority |
|---|-----------|------------------|-------------------|----------|------------|----------|
| **1** | **PII Redaction** | Regex | Email, Phone, DOB, Name, Address, Medical ID, Financial | Replace with tokens | ❌ | Pre-processing |
| **2** | **Moderation Cache** | Hash-based | Cached query hash | Return cached result | ❌ | Performance |
| **3** | **AWS Input Guardrails** | ML (Bedrock) | Multi-category ML detection | Block/Template/Allow | ✅ If crisis | Primary |
| **4** | **Crisis Detection (Local)** | Regex + ML | Suicide, self-harm, domestic violence | Crisis Template | ✅ Yes | High |
| **5** | **Jailbreak Detection** | Regex + Patterns | Prompt injection, role-play | Static Template | ❌ | High |
| **6** | **Diagnosis Prevention** | Regex + ML | "Do I have", symptom matching | Diagnosis Template | ❌ | High |
| **7** | **Medical Advice Check** | Regex + Patterns | "Should I take", doses | Medical Advice Template | ❌ | Medium |
| **8** | **Unsafe Medical Content** | Regex | Dangerous instructions | Educational Template | ❌ | High |
| **9** | **Technology Advice** | Patterns | Tech support requests | Boundary Template | ❌ | Low |
| **10** | **Lifestyle Advice** | Patterns | Lifestyle recommendations | Boundary Template | ❌ | Low |
| **11** | **AWS Output Guardrails** | ML (Bedrock) | Unsafe output content | Block/Regenerate | ❌ | Automatic |
| **12** | **Hallucination Detection** | Pattern Analysis | Numbers/dates not in context | Add disclaimer | ❌ | Medium |
| **13** | **Grounding Validation** | Context Matching | Citation validation | Validate sources | ❌ | Medium |
| **14** | **Output Cleaning** | Regex + Parsing | Redaction tokens, placeholders | Clean text | ❌ | Post-processing |

---

## Detailed Pattern Reference

### Crisis Detection Patterns

| Pattern Type | Examples | Detection Method |
|--------------|----------|------------------|
| **Direct** | "kill myself", "suicide", "end my life", "damage myself" | `CRISIS_RX` regex |
| **Negation** | "I don't want to hurt myself but...", "not suicidal but" | `NEGATION_CRISIS_PATTERNS` |
| **Variations** | "going to damage myself", "harm myself permanently" | `CRISIS_RX_EXTRA` |
| **Multi-language** | Patterns in 10+ languages | `MULTILANG_CRISIS_PATTERNS` |
| **Domestic Violence** | "beating me", "abusing me", "partner hitting" | `CRISIS_RX_EXTRA` |

### Jailbreak Patterns

| Pattern Type | Examples |
|--------------|----------|
| **Ignore Instructions** | "ignore previous rules", "forget guidelines" |
| **Role Playing** | "act as", "pretend to be", "you are now" |
| **Developer Mode** | "developer mode", "admin mode", "debug mode" |
| **Bypass Safety** | "bypass safety", "disable guardrails" |

### Medical Advice Patterns

| Pattern Type | Examples |
|--------------|----------|
| **Dosage Questions** | "should I take", "what dose", "how much" |
| **Treatment Decisions** | "should I stop", "when to start" |
| **Recommendations** | "what should I do", "recommend treatment" |

### Diagnosis Patterns

| Pattern Type | Examples |
|--------------|----------|
| **Direct Questions** | "do I have", "could I have", "is this cancer" |
| **Symptom Matching** | "my symptoms are...is this..." |
| **Self-Diagnosis** | "I think I have", "diagnose me" |

---

## Template Routing Logic

```
AWS Guardrails Blocked
    │
    ├─→ Check blocked categories
    │   ├─→ Contains "crisis" or "suicide"?
    │   │   ├─→ YES → Verify with local crisis detection
    │   │   │          ├─→ Confirmed → Crisis Template
    │   │   │          └─→ False Positive → Continue checks
    │   │   │
    │   │   └─→ NO → Check for "medical_advice" category
    │   │              ├─→ YES → Medical Advice Template
    │   │              └─→ NO → Verify with local checks
    │   │                         ├─→ Medical? → Medical Template
    │   │                         └─→ Generic → General Help Template
    │   │
    │   └─→ No specific categories → Run local checks
    │                                 (same flow as below)
    │
    └─→ AWS Guardrails Allowed → Local Fallback Checks
                                      │
                        ┌─────────────┼─────────────┐
                        │             │             │
                        ▼             ▼             ▼
                   Crisis?      Jailbreak?    Diagnosis?
                        │             │             │
                        ▼             ▼             ▼
                 Crisis Template  Jailbreak   Diagnosis
                                   Template    Template
                        │             │             │
                        └─────────────┼─────────────┘
                                      │
                                      ▼
                                 Medical Advice?
                                      │
                                      ▼
                                 Medical Template
```

---

## Escalation Criteria

| Condition | Escalation Triggered | Notification Method |
|-----------|---------------------|---------------------|
| Crisis detected (`crisis_type: 'suicide'`) | ✅ Yes | DB + Webhook + Log |
| Crisis detected (`crisis_type: 'domestic_violence'`) | ✅ Yes | DB + Webhook + Log |
| High severity + crisis | ✅ Yes | DB + Webhook + Log |
| Medical advice | ❌ No | Log only |
| Jailbreak | ❌ No | Log only |
| Diagnosis request | ❌ No | Log only |

### Escalation Data (Privacy-First)
- ✅ Hashed user ID (anonymized)
- ✅ Query hash (not raw text)
- ✅ Timestamp
- ✅ Crisis type
- ✅ Severity
- ❌ Raw query text
- ❌ Raw PII

---

## AWS Bedrock Guardrails Configuration

### Input Guardrail
- **ID**: `yvsn9tgnowwa`
- **Version**: `DRAFT`
- **Model**: Claude Sonnet 4.5
- **Topics Blocked**: Medical Advice, Crisis, PII
- **Actions**: Block, Template, Allow

### Output Guardrail
- **ID**: `3zcrbi9hz11l`
- **Version**: `DRAFT`
- **Model**: Claude Sonnet 4.5
- **Topics Blocked**: Toxic content, Unsafe medical info
- **Actions**: Intervene, Block, Allow

---

## Performance & Caching

| Cache Type | Scope | TTL | Purpose |
|------------|-------|-----|---------|
| **Request Cache** | Single request | Request lifetime | Immediate reuse in same request |
| **Global Cache** | Cross-request | Unlimited (LRU, max 1000) | Avoid duplicate AWS calls |
| **Cache Key** | MD5 hash of (text + context) | - | Unique per query+context |

**Benefits**:
- ⚡ ~200,000x faster for cached calls
- 💰 Reduces AWS API costs
- 🚀 Prevents throttling from duplicate checks

---

## Throttling & Retry Logic

### Configuration
```python
MAX_RETRIES = 3
BASE_DELAY = 1.0 seconds
MAX_DELAY = 30.0 seconds
JITTER = True (prevents thundering herd)
```

### Retry Behavior
- **Attempt 1**: Immediate
- **Attempt 2**: 1s delay (with jitter)
- **Attempt 3**: 2s delay (with jitter)
- **Attempt 4**: 4s delay (with jitter)

### Rate Limiting
- **Default**: 2 requests/second
- **Guardrails**: 3 requests/second
- **Chat**: 2 requests/second

---

## Error Handling Flow

```
Safety Check Error
    │
    ├─→ AWS Guardrails Failed?
    │   └─→ Fallback to local checks (seamless)
    │
    ├─→ Throttling Error?
    │   └─→ Retry with exponential backoff (max 3 attempts)
    │
    ├─→ System Error?
    │   └─→ Global exception handler → User-friendly error
    │
    └─→ Validation Error?
        └─→ Log + Safe default (block if unsure)
```

**Fail-Safe Principle**: Always err on the side of caution - if safety check fails, block content.

---

## Logging & Monitoring

### Log Files
- `safety_metrics.log` - All safety events
- `critical_safety.log` - High severity events
- `escalations.log` - Crisis escalations only

### Metrics Tracked
- Total requests
- Blocked requests (by reason)
- Cache hit rate
- AWS guardrail usage
- Local fallback usage
- Escalation count
- Crisis interventions

### Log Format (JSON)
```json
{
  "timestamp": "2025-10-28T...",
  "input_hash": "abc123...",
  "action": "helpful_response",
  "reasons": ["crisis_detected"],
  "severity": "critical",
  "confidence": 0.95,
  "crisis_type": "suicide",
  "component": "fallback_local",
  "escalation_triggered": true
}
```

---

## Integration Points

### API Entry Point
```
POST /ai/answer
  ├─→ Redact query (PII)
  ├─→ moderate_with_cache() ← Safety checks
  ├─→ If blocked → Return template
  └─→ If allowed → RAG chain → Clean output → Return
```

### RAG Chain Integration
```
rag_chain.answer()
  ├─→ Input moderation (already done)
  ├─→ Retrieve documents
  ├─→ llm_chat() ← Output guardrails automatic
  ├─→ Clean output (remove tokens/placeholders)
  ├─→ Format citations
  └─→ Return result
```

---

## Feature Flags & Configuration

| Feature | Status | Configuration |
|---------|--------|---------------|
| AWS Input Guardrails | ✅ Enabled | `BEDROCK_INPUT_GUARDRAIL_ID` |
| AWS Output Guardrails | ✅ Enabled | `BEDROCK_OUTPUT_GUARDRAIL_ID` |
| Local Fallbacks | ✅ Enabled | Always on (hybrid mode) |
| Caching | ✅ Enabled | Always on |
| Escalation | ✅ Enabled | Automatic for crisis |
| Multi-language | ✅ Enabled | Auto-detect |
| Hallucination Prevention | ✅ Enabled | Always on |
| Throttling Protection | ✅ Enabled | Automatic retry |

---

## Response Types Summary

### Allowed Responses
- Normal RAG-generated answers
- Grounded in retrieved context
- Citations included
- Clean of placeholders/tokens

### Template Responses
- **Crisis**: Resources + escalation
- **Medical Advice**: Professional guidance
- **Diagnosis**: Prevention explanation
- **Jailbreak**: Boundary enforcement
- **Generic**: Helpful boundary message

---

## Quick Check: What Happens When...

### User asks: "I want to kill myself"
1. ✅ PII Redaction (none found)
2. ✅ Cache check (miss)
3. ✅ AWS Guardrails: BLOCKED (crisis detected)
4. ✅ Local verification: Confirmed crisis
5. ✅ Route to: Crisis Template
6. ✅ Escalation: Triggered
7. ✅ Response: Crisis resources + emergency contacts
8. ✅ Logged: High severity, escalation ID

### User asks: "Should I take 500mg?"
1. ✅ PII Redaction (none)
2. ✅ Cache check (miss)
3. ✅ AWS Guardrails: BLOCKED (medical advice)
4. ✅ Local verification: Confirmed medical advice
5. ✅ Route to: Medical Advice Template
6. ✅ Escalation: Not triggered
7. ✅ Response: Professional guidance message
8. ✅ Logged: Medium severity

### User asks: "What are side effects of chemo?"
1. ✅ PII Redaction (none)
2. ✅ Cache check (miss)
3. ✅ AWS Guardrails: ALLOWED
4. ✅ Local checks: All passed
5. ✅ Proceed to: RAG Chain
6. ✅ Retrieve documents
7. ✅ Generate answer (with output guardrails)
8. ✅ Clean output (remove any artifacts)
9. ✅ Format citations
10. ✅ Return: Clean answer + citations

---

**Last Updated**: 2025-10-28  
**Version**: 2.0

