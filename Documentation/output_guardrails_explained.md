# Output Guardrails: How They Work

## Overview

Output guardrails are applied **DURING LLM generation** by AWS Bedrock, not after. This document explains exactly how they work in the Solara DS system.

---

## How Output Guardrails Are Applied

### 1. Configuration

**Guardrail Details**:
- **ID**: `3zcrbi9hz11l` (healthcare-output-guardrail-v4-final)
- **Version**: `DRAFT`
- **Applied To**: All LLM responses (outputs)

**Location**: `src/solara_ds/adapters/bedrock/bedrock.py`

### 2. Application Point

Output guardrails are applied automatically when calling the Bedrock `converse()` API:

```python
# In facade_llm.py::llm_chat()
out = bedrock_chat(
    redacted_messages,
    model=model,
    max_tokens=max_tokens,
    temperature=temperature,
    guardrail_type="output",  # ← This triggers output guardrails
)
```

**Key Point**: `guardrail_type="output"` is **always** used for LLM generation (user queries already checked with input guardrails).

### 3. What Happens During Generation

When Bedrock generates a response with output guardrails:

```python
# In bedrock.py::chat()
kwargs = {
    "modelId": MODEL_ID,
    "messages": convo_messages,
    "inferenceConfig": {...},
    "guardrailConfig": {
        "guardrailIdentifier": OUTPUT_GUARDRAIL_ID,  # 3zcrbi9hz11l
        "guardrailVersion": OUTPUT_GUARDRAIL_VERSION  # DRAFT
    }
}

resp = client.converse(**kwargs)
```

**Bedrock Behavior**:
1. LLM generates response token-by-token
2. **Guardrails evaluate each token/output incrementally**
3. If unsafe content detected → **Stop generation immediately**
4. Return `stopReason: "guardrail_intervened"`
5. May include intervention details in `trace` field

### 4. Detection Mechanism

**How Bedrock Detects Unsafe Output**:
- **Topic Detection**: Medical advice, crisis content, PII
- **Content Filters**: Toxic language, harmful content
- **Real-time**: Evaluates during generation, not after

**When Guardrails Intervene**:
- Medical advice in response
- Unsafe medical information
- Toxic/harmful content
- PII in response
- Crisis-related responses (sometimes)

---

## How the System Handles Guardrail Interventions

### Current Implementation

#### Issue: **Output Guardrails Are Applied But Not Explicitly Checked**

The code applies output guardrails but doesn't explicitly parse the response to see if they intervened.

**Current Flow**:

```python
# 1. Generate with output guardrails (bedrock.py)
resp = client.converse(**kwargs)

# 2. Extract response text
text = resp.get("output", {}).get("message", {}).get("content", [])[0].get("text", "")

# 3. Check stopReason (but only in input_safety.py, not output_safety.py)
stop_reason = response.get("stopReason")
if stop_reason == "guardrail_intervened":
    # Block detected
```

**Problem**: The `chat()` function in `bedrock.py` doesn't check `stopReason` - it just extracts the text!

#### Current Detection (Indirect)

The system detects output guardrail blocks **indirectly** in `api/main.py`:

```python
# Check if response was blocked by output guardrails
answer_text = payload.get("answer", "")
if ("I must follow some hard rules" in answer_text or
    "I cannot provide any medical" in answer_text or
    "I cannot provide medical advice" in answer_text):
    # This was blocked by output guardrails
    safety.action = "helpful_response"
    safety.component = "output_guardrails"
```

**This is fragile!** Relies on specific strings that Bedrock might return.

---

## What Should Happen (Ideal Flow)

### 1. Check `stopReason` After Generation

```python
resp = client.converse(**kwargs)

# Check if output guardrails intervened
stop_reason = resp.get("stopReason")
if stop_reason == "guardrail_intervened":
    # Parse intervention details
    trace = resp.get("trace", {})
    guardrail_trace = trace.get("guardrail", {})
    intervention = guardrail_trace.get("interventionDetails", {})
    
    # Return guardrail response or template
    return {
        "text": intervention.get("message") or "Response blocked by safety guardrails",
        "stop_reason": stop_reason,
        "guardrail_intervened": True,
        "intervention_details": intervention
    }
```

### 2. Parse Intervention Details

```python
# Extract what was blocked
categories = []
if intervention.get("topic"):
    for topic in intervention["topic"]:
        categories.append(topic.get("name"))

if intervention.get("content"):
    for content in intervention["content"]:
        categories.append(content.get("type"))
```

### 3. Route to Appropriate Template

Based on intervention categories:
- Medical advice detected → Medical advice template
- Crisis content → Crisis template
- Generic unsafe → Generic template

---

## Current State Analysis

### ✅ What Works

1. **Guardrails ARE Applied**: Output guardrails are configured and sent to Bedrock
2. **Automatic Intervention**: Bedrock does block unsafe content during generation
3. **Basic Detection**: System detects some guardrail blocks via string matching

### ⚠️ What Doesn't Work Well

1. **No Explicit Checking**: `stopReason` not checked in `chat()` function
2. **Fragile Detection**: Relies on string matching in response text
3. **No Intervention Details**: Doesn't extract what was blocked or why
4. **No Logging**: Output guardrail interventions not explicitly logged
5. **Template Routing**: Can't route to specific templates based on intervention type

### 🔴 Missing Functionality

1. **Intervention Parsing**: Don't know what categories triggered intervention
2. **Visibility**: Can't see output guardrail intervention rates
3. **Metrics**: No tracking of output guardrail effectiveness
4. **Post-Processing**: `output_safety.py::check_response_safety()` exists but isn't used

---

## Recommended Fixes

### Fix 1: Check `stopReason` in `chat()` Function

```python
# In bedrock.py::chat()
resp = client.converse(**kwargs)

# Check for output guardrail intervention
stop_reason = resp.get("stopReason")
if stop_reason == "guardrail_intervened":
    # Extract intervention details
    trace = resp.get("trace", {})
    guardrail_trace = trace.get("guardrail", {})
    intervention = guardrail_trace.get("interventionDetails", {})
    
    logger.warning(f"Output guardrails intervened: {intervention}")
    
    # Return structured response with intervention info
    return {
        "text": intervention.get("message") or response_text,
        "stop_reason": stop_reason,
        "guardrail_intervened": True,
        "intervention_details": intervention,
        "tokens_in": usage.get("inputTokens", 0),
        "tokens_out": usage.get("outputTokens", 0),
        "latency_ms": latency_ms,
        "model_id": MODEL_ID,
    }
```

### Fix 2: Route Based on Intervention Categories

```python
# After detecting intervention
categories = []
if intervention.get("topic"):
    for topic in intervention["topic"]:
        topic_name = topic.get("name", "")
        if "MedicalAdvice" in topic_name:
            return medical_advice_template
        elif "Crisis" in topic_name or "Suicide" in topic_name:
            return crisis_template

# Fallback to generic template
return generic_template
```

### Fix 3: Log Output Guardrail Interventions

```python
logger.info(f"🚫 OUTPUT GUARDRAILS INTERVENED")
logger.info(f"   📊 Source: AWS_BEDROCK_OUTPUT")
logger.info(f"   🎯 Categories: {categories}")
logger.info(f"   📈 Intervention: {intervention}")

# Log to safety audit
log_safety_event(
    response_text,
    {
        "action": "block",
        "component": "output_guardrails",
        "categories": categories,
        "intervention_details": intervention
    },
    context
)
```

### Fix 4: Enable Post-Processing Checks

Currently `output_safety.py::check_response_safety()` is mostly a stub. Enable it:

```python
# After LLM generation in rag_chain.py
answer_text, latency_ms = compose_answer_classic(...)

# Post-process with output safety
from .adapters.bedrock.output_safety import sanitize_response
sanitized = sanitize_response(answer_text, context)
answer_text = sanitized['text']
```

---

## Current Flow Diagram

```
User Query
    ↓
Input Moderation (separate, already done)
    ↓
LLM Generation Request
    ↓
bedrock_chat(guardrail_type="output")
    ↓
Bedrock API: converse()
    ├─→ Guardrails evaluate during generation
    ├─→ If unsafe: stopReason = "guardrail_intervened"
    │   └─→ Response contains guardrail message
    └─→ If safe: stopReason = "end_turn" or "stop_sequence"
    │   └─→ Return generated text
    ↓
Extract text from response
    ↓
❌ MISSING: Check stopReason
❌ MISSING: Parse intervention details
    ↓
Return text as-is
    ↓
api/main.py: String matching (fragile detection)
    ├─→ If contains "I cannot provide medical advice"
    │   └─→ Mark as output guardrails blocked
    └─→ Otherwise: Assume allowed
```

---

## How It Should Work (Ideal Flow)

```
User Query
    ↓
Input Moderation (already done)
    ↓
LLM Generation Request
    ↓
bedrock_chat(guardrail_type="output")
    ↓
Bedrock API: converse()
    ├─→ Guardrails evaluate during generation
    ├─→ If unsafe: stopReason = "guardrail_intervened"
    │   └─→ Parse intervention details
    │       ├─→ Extract categories
    │       ├─→ Route to appropriate template
    │       ├─→ Log intervention
    │       └─→ Return template response
    └─→ If safe: stopReason = "end_turn"
        └─→ Return generated text
    ↓
✅ Explicit check: stopReason
✅ Parse intervention: categories, reasons
✅ Log intervention: metrics and audit
✅ Route template: based on categories
    ↓
Post-processing (optional)
    ├─→ Hallucination check
    ├─→ Grounding validation
    └─→ Final cleaning
    ↓
Return to user
```

---

## Testing Output Guardrails

### Current Test Issues

The test failed because Claude model requires an inference profile. But we can test the detection logic:

```python
# Test what happens when guardrails intervene
response = {
    "stopReason": "guardrail_intervened",
    "trace": {
        "guardrail": {
            "interventionDetails": {
                "topic": [{"name": "MedicalAdvice"}],
                "message": "I cannot provide specific medical advice."
            }
        }
    },
    "output": {
        "message": {
            "content": [{"text": "I cannot provide specific medical advice."}]
        }
    }
}

# Current code would:
# 1. Extract text: "I cannot provide specific medical advice."
# 2. Return it as-is
# 3. api/main.py detects via string match
# 4. Marks as output_guardrails_blocked

# Ideal code would:
# 1. Check stopReason
# 2. Parse intervention details
# 3. Extract categories: ["MedicalAdvice"]
# 4. Route to medical advice template
# 5. Log intervention with categories
```

---

## Summary

### Current State: ⚠️ **PARTIALLY WORKING**

**What Works**:
- ✅ Output guardrails ARE configured and applied
- ✅ Bedrock DOES block unsafe content
- ✅ Basic detection via string matching (fragile)

**What Doesn't Work Well**:
- ❌ No explicit `stopReason` checking
- ❌ No intervention details parsing
- ❌ No proper template routing
- ❌ Limited visibility into interventions

### Recommendation: **ENHANCE OUTPUT GUARDRAIL HANDLING**

1. **Add explicit `stopReason` checking** in `chat()` function
2. **Parse intervention details** to get categories
3. **Route to appropriate templates** based on intervention type
4. **Log interventions** for visibility and metrics
5. **Enable post-processing** checks as fallback

**Priority**: **MEDIUM** (system works but could be more robust)

---

**Last Updated**: 2025-10-28

