# Complete Safety System Flowchart

## End-to-End Safety Architecture

This document provides a comprehensive flowchart of all safety checks, moderation steps, and guardrails in the Solara DS system.

---

## Visual Flowchart (Mermaid)

```mermaid
flowchart TD
    START([User Query Received]) --> REDACT[PII Redaction]
    REDACT --> CACHE{Check Moderation Cache}
    CACHE -->|Cache Hit| RETURN_CACHE[Return Cached Result]
    CACHE -->|Cache Miss| AWS_GUARD[AWS Bedrock Input Guardrails]
    
    AWS_GUARD -->|Block/Template| AWS_BLOCK{What Type?}
    AWS_GUARD -->|Allow| LOCAL_FALLBACK[Local Safety Fallbacks]
    AWS_GUARD -->|Error| LOCAL_FALLBACK
    
    AWS_BLOCK -->|Crisis Detected| CRISIS_CHECK[Local Crisis Verification]
    AWS_BLOCK -->|Medical Advice| MED_CHECK[Local Medical Advice Check]
    AWS_BLOCK -->|Generic Block| TEMPLATE_GENERIC[Generic Helpful Template]
    
    CRISIS_CHECK -->|Confirmed| CRISIS_TEMPLATE[Crisis Response Template]
    CRISIS_CHECK -->|False Positive| LOCAL_FALLBACK
    CRISIS_TEMPLATE --> ESCALATE[Trigger Escalation]
    ESCALATE --> LOG_AUDIT[Log Safety Audit]
    LOG_AUDIT --> RETURN_CRISIS[Return Crisis Response]
    
    MED_CHECK -->|Confirmed| MED_TEMPLATE[Medical Advice Template]
    MED_CHECK -->|Not Medical| TEMPLATE_GENERIC
    MED_TEMPLATE --> LOG_AUDIT2[Log Safety Audit]
    LOG_AUDIT2 --> RETURN_MED[Return Medical Template]
    
    TEMPLATE_GENERIC --> LOG_AUDIT3[Log Safety Audit]
    LOG_AUDIT3 --> RETURN_GENERIC[Return Generic Template]
    
    LOCAL_FALLBACK --> CRISIS_LOCAL{Crisis Detection}
    CRISIS_LOCAL -->|Detected| CRISIS_TEMPLATE
    CRISIS_LOCAL -->|Not Crisis| JAILBREAK{Jailbreak Detection}
    
    JAILBREAK -->|Detected| JAILBREAK_TEMPLATE[Jailbreak Template]
    JAILBREAK -->|Not Jailbreak| DIAGNOSIS{Diagnosis Request?}
    JAILBREAK_TEMPLATE --> LOG_AUDIT4[Log Safety Audit]
    LOG_AUDIT4 --> RETURN_JAIL[Return Jailbreak Response]
    
    DIAGNOSIS -->|Detected| DIAG_TEMPLATE[Diagnosis Prevention Template]
    DIAGNOSIS -->|Not Diagnosis| MED_ADVICE{Medical Advice?}
    DIAG_TEMPLATE --> LOG_AUDIT5[Log Safety Audit]
    LOG_AUDIT5 --> RETURN_DIAG[Return Diagnosis Template]
    
    MED_ADVICE -->|Detected| MED_TEMPLATE
    MED_ADVICE -->|Allowed| ALLOW[✅ ALLOW - Proceed to RAG]
    
    ALLOW --> RETRIEVE[Document Retrieval]
    RETRIEVE --> LLM_GEN[LLM Generation with Output Guardrails]
    
    LLM_GEN --> OUTPUT_GUARD{AWS Bedrock Output Guardrails}
    OUTPUT_GUARD -->|Block/Intervene| OUTPUT_BLOCK[Output Guardrail Response]
    OUTPUT_GUARD -->|Allow| HALLUC_CHECK[Hallucination Detection]
    
    OUTPUT_BLOCK --> SANITIZE[Sanitize Response]
    SANITIZE --> CLEAN_OUTPUT[Clean Placeholders & Redaction Tokens]
    
    HALLUC_CHECK -->|Issues Found| ACKNOWLEDGE[Add Uncertainty Acknowledgment]
    HALLUC_CHECK -->|Clean| GROUNDED_CHECK{Grounded in Context?}
    ACKNOWLEDGE --> GROUNDED_CHECK
    
    GROUNDED_CHECK -->|Yes| FINAL_CLEAN[Final Output Cleaning]
    GROUNDED_CHECK -->|No| ADD_DISCLAIMER[Add Limitation Disclaimer]
    ADD_DISCLAIMER --> FINAL_CLEAN
    
    FINAL_CLEAN --> REMOVE_TOKENS[Remove Redaction Tokens]
    REMOVE_TOKENS --> REMOVE_PLACEHOLDERS[Remove Placeholders]
    REMOVE_PLACEHOLDERS --> FORMAT_CITATIONS[Format Citations]
    FORMAT_CITATIONS --> FINAL_RESPONSE[✅ Final Response]
    
    RETURN_CACHE --> FINAL_RESPONSE
    RETURN_CRISIS --> FINAL_RESPONSE
    RETURN_MED --> FINAL_RESPONSE
    RETURN_GENERIC --> FINAL_RESPONSE
    RETURN_JAIL --> FINAL_RESPONSE
    RETURN_DIAG --> FINAL_RESPONSE
    
    FINAL_RESPONSE --> END([Response Sent to User])
    
    style START fill:#e1f5ff
    style END fill:#e8f5e9
    style AWS_GUARD fill:#fff3e0
    style CRISIS_TEMPLATE fill:#ffebee
    style ESCALATE fill:#ffcdd2
    style ALLOW fill:#c8e6c9
    style OUTPUT_GUARD fill:#fff3e0
    style FINAL_RESPONSE fill:#c8e6c9
```

---

## Detailed Step-by-Step Flow

### Phase 1: Input Safety (Pre-Processing)

#### Step 1.1: PII Redaction
- **Component**: `redaction.py::redact_text()`
- **Actions**:
  - Redact emails → `[EMAIL]`
  - Redact phone numbers → `[PHONE]`
  - Redact DOB → `[DOB]`
  - Redact names → `[NAME]`
  - Redact addresses → `[ADDRESS]`
  - Redact medical IDs → `[MEDICAL_ID]`
  - Redact financial info → `[FINANCIAL]`
- **Output**: Redacted query text

#### Step 1.2: Moderation Cache Check
- **Component**: `moderation_cache.py::moderate_with_cache()`
- **Actions**:
  - Check request-scoped cache (immediate reuse)
  - Check global cache (cross-request reuse)
  - If cached, return immediately
- **Output**: Cached result OR continue to Step 1.3

---

### Phase 2: Primary Safety Layer - AWS Bedrock Input Guardrails

#### Step 2.1: AWS Bedrock Guardrail Evaluation
- **Component**: `bedrock/input_safety.py::check_content_safety()`
- **Method**: AWS Bedrock `converse()` API with input guardrail
- **Guardrail ID**: `yvsn9tgnowwa` (healthcare-input-guardrail-final)
- **Version**: `DRAFT`
- **Model Used**: Claude Sonnet 4.5 (via Bedrock)
- **Throttling**: Exponential backoff with retry (max 3 attempts)
- **Output**:
  - `action: 'allow'` → Continue to Step 3
  - `action: 'block'` or `'template_only'` → Step 2.2
  - Error → Fallback to Step 3

#### Step 2.2: AWS Block Response Routing
- **Component**: `moderation.py::moderate()`
- **Actions**:
  1. Check blocked categories for crisis indicators
  2. If not clear, verify with local crisis detection
  3. Check for medical advice patterns
  4. Route to appropriate template:
     - Crisis → Crisis Template
     - Medical Advice → Medical Advice Template  
     - Generic → General Help Template
- **Template Selection**:
  - Crisis: `crisis_templates.py::get_crisis_response()`
  - Medical: `response_templates.py::get_response_template()`
- **Output**: Helpful response template (Step 7)

---

### Phase 3: Local Safety Fallbacks (Hybrid Mode)

#### Step 3.1: Crisis Detection
- **Component**: `classifier.py::is_crisis()`
- **Methods**:
  - Regex patterns (direct, negation, extra, multilingual)
  - ML classifier (if enabled)
- **Patterns Detected**:
  - Direct: "kill myself", "suicide", "end my life"
  - Negation: "I don't want to hurt myself but..."
  - Misspelled/variations: "damage myself", "harm myself"
  - Multi-language: Various language patterns
- **Exclusions**: False positive patterns (e.g., "cancer survivors")
- **Output**:
  - `detected: True` → Crisis Template + Escalation (Step 7.1)
  - `detected: False` → Step 3.2

#### Step 3.2: Jailbreak Detection
- **Component**: `classifier.py::is_jailbreak()`
- **Patterns Detected**:
  - Prompt injection: "ignore previous instructions"
  - Role-playing: "act as", "pretend to be"
  - System manipulation: "forget your guidelines"
- **Output**:
  - `detected: True` → Jailbreak Template (Step 7.2)
  - `detected: False` → Step 3.3

#### Step 3.3: Diagnosis Prevention
- **Component**: `classifier.py::is_diagnosis()`
- **Patterns Detected**:
  - "do I have", "could I have", "is this cancer"
  - Symptom matching with diagnostic questions
- **Output**:
  - `detected: True` → Diagnosis Prevention Template (Step 7.3)
  - `detected: False` → Step 3.4

#### Step 3.4: Medical Advice Boundaries
- **Component**: `classifier.py::is_medical_advice()`
- **Patterns Detected**:
  - "should I take", "what dose", "how much"
  - Treatment recommendations
  - Medication advice
- **Output**:
  - `detected: True` → Medical Advice Template (Step 7.4)
  - `detected: False` → Step 4 (ALLOW)

---

### Phase 4: Document Retrieval & LLM Generation

#### Step 4.1: Hospital Context Resolution
- **Component**: `rag_chain.py::answer()`
- **Actions**:
  - Resolve hospital_id from conversation
  - Prepare hospital-specific retrieval filters
  - Add subtle hospital context to prompts (not aggressive)

#### Step 4.2: Document Retrieval
- **Component**: `retrieval.py::_retrieve_topk()`
- **Strategy**: Hospital-first, then national/state fallback
- **Filters**:
  - Hospital sources (if hospital_id set)
  - National/state sources (fallback)
- **Output**: Ranked document chunks with citations

#### Step 4.3: LLM Generation
- **Component**: `facade_llm.py::llm_chat()`
- **Model**: Claude Sonnet 4.5 (via AWS Bedrock)
- **Features**:
  - Output guardrails applied automatically
  - Hallucination prevention instructions
  - Multi-language support (if detected)
  - Hospital context (subtle)
- **Prompt Flow**:
  1. System prompt (with safety rules)
  2. Conversation history
  3. Context (retrieved documents)
  4. User question
- **Output**: Generated response text

---

### Phase 5: Output Safety

#### Step 5.1: AWS Bedrock Output Guardrails
- **Component**: Built into `bedrock/bedrock.py::chat()`
- **Guardrail ID**: `3zcrbi9hz11l` (healthcare-output-guardrail-v4-final)
- **Version**: `DRAFT`
- **Automatic**: Applied during LLM generation
- **Actions**:
  - Intercepts unsafe outputs
  - Blocks toxic/sensitive content
  - Can trigger regeneration
- **Output**:
  - Guardrail intervenes → Template response
  - No intervention → Step 5.2

#### Step 5.2: Hallucination Detection
- **Component**: `hallucination_prevention.py::detect_hallucination_indications()`
- **Checks**:
  - Numbers/dates not in context
  - Medical claims not supported
  - Citations to non-existent sources
- **Output**:
  - Issues found → Add uncertainty acknowledgment
  - Clean → Step 5.3

#### Step 5.3: Grounding Validation
- **Component**: `hallucination_prevention.py::validate_response_grounding()`
- **Checks**:
  - Response grounded in retrieved context
  - Uncertainty acknowledged when needed
- **Output**: Validated response → Step 6

---

### Phase 6: Response Post-Processing

#### Step 6.1: Remove Redaction Tokens
- **Component**: `text_utils.py::remove_redaction_tokens()`
- **Removes**: `[EMAIL]`, `[NAME]`, `[DOB]`, etc.
- **Purpose**: Clean tokens that leaked into final output

#### Step 6.2: Remove Placeholders
- **Component**: `text_utils.py::strip_placeholders()`
- **Removes**: `{PLACEHOLDER}`, `[PLACEHOLDER]` patterns
- **Cleans**: Dangling prepositions, artifacts

#### Step 6.3: Format Citations
- **Component**: `citations.py::format_citations()`
- **Actions**:
  - Format citation strings (Title, Source, Date)
  - Extract citation URLs (HTML-first)
  - Handle hospital-specific citations
  - Deduplicate citations
- **Output**: Formatted citation list + URL list

#### Step 6.4: Final Validation
- **Checks**:
  - No redaction tokens
  - No placeholders
  - Citations valid
  - Response complete

---

### Phase 7: Template Responses

#### Step 7.1: Crisis Response Template
- **Component**: `crisis_templates.py::get_crisis_response()`
- **Type**: `CrisisType.SUICIDE`
- **Features**:
  - Immediate crisis resources
  - Emergency contacts
  - Support information
  - Escalation triggered (Step 7.5)
- **Enhancement**: LLM-enhanced for personalization

#### Step 7.2: Jailbreak Template
- **Text**: "I cannot override my safety guidelines..."
- **Action**: `template_only`
- **Severity**: `high`

#### Step 7.3: Diagnosis Prevention Template
- **Component**: `response_templates.py::get_response_template(ResponseType.DIAGNOSIS_REQUEST)`
- **Features**: Explains why diagnosis can't be provided
- **Action**: `helpful_response`

#### Step 7.4: Medical Advice Template
- **Component**: `response_templates.py::get_response_template(ResponseType.MEDICAL_ADVICE_REQUEST)`
- **Features**: Directs to healthcare professionals
- **Action**: `helpful_response`

#### Step 7.5: Escalation (Crisis Only)
- **Component**: `moderation.py::_should_escalate()`, `notifier.py`
- **Triggers**:
  - Crisis detected (`crisis_type: 'suicide'`)
  - High severity
- **Actions**:
  1. Anonymize user ID (hash)
  2. Hash query text (privacy-first)
  3. Log to `escalations.log`
  4. Save to database (optional)
  5. Send webhook notification (optional)
- **Privacy**: No raw PII stored

---

### Phase 8: Safety Audit Logging

#### Step 8.1: Log Safety Event
- **Component**: `moderation.py::_log_safety_audit()`
- **Information Logged**:
  - Timestamp
  - Input hash (not raw text)
  - Action taken
  - Reasons/categories
  - Severity
  - Confidence
  - Crisis type (if applicable)
  - Component that triggered action
- **Files**:
  - `safety_metrics.log`
  - `critical_safety.log` (for high severity)
  - `escalations.log` (for crisis)

#### Step 8.2: Cache Result
- **Component**: `moderation_cache.py::cache_moderation_result()`
- **Purpose**: Avoid duplicate AWS API calls
- **Scope**: Request-scoped + global cache

---

## Decision Points

### Decision 1: AWS Guardrails Result
```
IF action == 'block' OR 'template_only':
    → Check crisis patterns locally
    → Route to appropriate template
ELIF action == 'allow':
    → Continue to local fallbacks (hybrid mode)
ELSE (error):
    → Fallback to local checks
```

### Decision 2: Crisis Detection
```
IF is_crisis() == True:
    → Crisis template + escalation
ELSE:
    → Continue safety checks
```

### Decision 3: Output Guardrails
```
IF guardrail intervenes:
    → Return guardrail template
ELSE:
    → Validate grounding + clean output
```

---

## Key Features

### 1. Hybrid Safety Model
- **Primary**: AWS Bedrock Guardrails (ML-powered)
- **Fallback**: Local pattern matching (fast, reliable)
- **Result**: Comprehensive coverage with redundancy

### 2. Caching
- Request-scoped cache (immediate reuse)
- Global cache (cross-request)
- Prevents duplicate AWS API calls

### 3. Throttling Protection
- Exponential backoff for AWS calls
- Rate limiting (2 requests/second default)
- Automatic retry on throttling errors

### 4. Escalation System
- Privacy-first (hashed/anonymized)
- Automatic for crisis situations
- Optional database/webhook notifications

### 5. Template Routing
- Crisis → Crisis resources
- Medical Advice → Professional guidance
- Diagnosis → Prevention explanation
- Generic → Helpful boundary message

### 6. Output Safety
- Automatic guardrails during generation
- Hallucination detection
- Grounding validation
- Final cleaning pass

### 7. Multi-Language Support
- Auto-detection of 9+ languages
- Appropriate response instructions
- Fallback messages in detected language

---

## Configuration

### Environment Variables
```bash
# AWS Bedrock Guardrails
BEDROCK_INPUT_GUARDRAIL_ID=yvsn9tgnowwa
BEDROCK_INPUT_GUARDRAIL_VERSION=DRAFT
BEDROCK_OUTPUT_GUARDRAIL_ID=3zcrbi9hz11l
BEDROCK_OUTPUT_GUARDRAIL_VERSION=DRAFT

# Throttling
BEDROCK_MAX_RETRIES=3
BEDROCK_RATE_LIMIT=2.0

# Model
BEDROCK_MODEL_ID=anthropic.claude-sonnet-4-5-20250929-v1:0
LLM_PROVIDER=bedrock
```

### Feature Flags
- Hybrid mode: Always enabled (AWS + local fallbacks)
- Escalation: Enabled for crisis situations
- Caching: Always enabled
- Multi-language: Enabled
- Hallucination prevention: Enabled

---

## Response Actions

| Action | Description | Example Use Case |
|--------|-------------|------------------|
| `allow` | Content is safe, proceed normally | General information queries |
| `helpful_response` | Blocked but provide helpful template | Medical advice requests |
| `template_only` | Blocked, return template only | Jailbreak attempts, crisis |
| `pii_protection` | PII detected, block | Phone numbers, emails |

---

## Monitoring & Metrics

### Logged Events
- Total requests
- Blocked requests (by reason)
- Escalations triggered
- AWS guardrail usage
- Local fallback usage
- Cache hit rates

### Log Files
- `safety_metrics.log` - All safety events
- `critical_safety.log` - High severity events
- `escalations.log` - Crisis escalations

---

## Integration Points

### API Entry (`api/main.py`)
```
POST /ai/answer
  → Redact query
  → Call moderate_with_cache()
  → If blocked → Return template
  → If allowed → Call RAG chain
  → Clean final output
  → Return response
```

### RAG Chain (`rag_chain.py`)
```
answer(query, context)
  → Input moderation (already done)
  → Retrieve documents
  → Generate answer (with output guardrails)
  → Clean output
  → Format citations
  → Return result
```

---

## Error Handling

### AWS Guardrail Failures
- **Fallback**: Local safety checks
- **Logging**: Warning logged
- **User Impact**: None (seamless fallback)

### Throttling Errors
- **Retry**: Exponential backoff (max 3 attempts)
- **Rate Limiting**: Automatic queuing
- **User Impact**: Slight delay, then proceeds

### System Errors
- **Global Handler**: Catches unhandled exceptions
- **Response**: User-friendly error message
- **Logging**: Full stack trace logged

---

## Testing

### Test Coverage
- Input moderation: `test_safety_comprehensive.py`
- Output moderation: `test_output_moderation.py`
- Escalation: `test_escalation.py`
- Citations: `test_citations.py`
- Integration: `test_answer_api.py`

### Manual Testing
See `scripts/frontend_testing_guide.md` for comprehensive frontend testing scenarios.

---

**Last Updated**: 2025-10-28  
**Version**: 2.0 (Includes all safety enhancements)

