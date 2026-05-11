# Complete Pipeline Flowchart with Safety & Moderation

```mermaid
flowchart TD
    A["User query"] --> B["🔒 Redact PII<br/>(Email, Phone, Name, Address, Medical ID)"]
    B --> C["💾 Check Moderation Cache<br/>(Request-scoped + Global LRU)"]
    C -->|Cache Hit| C1["Return Cached Result"]
    C1 --> T["Final response"]
    C -->|Cache Miss| D{"🔍 Input Moderation"}
    
    %% Input Moderation Flow
    D --> E["🛡️ AWS Bedrock Input Guardrails<br/>(Primary: ML-based detection)"]
    E -->|Blocked| F{"Parse Blocked Categories"}
    E -->|Allowed| G["📍 Local Fallback Checks"]
    
    %% Template Routing from AWS Block
    F -->|Crisis/Suicide| F1["Verify with Local Crisis Detection"]
    F1 -->|Confirmed| F2["🚨 Crisis Template<br/>+ ESCALATE to Hospital<br/>(Anonymized + Hashed)"]
    F -->|Medical Advice| F3["🏥 Medical Advice Template"]
    F -->|Generic Block| F4["Verify with Local Checks"]
    F4 --> G
    F2 --> Z1["Return safety template + disclaimer rules"]
    F3 --> Z1
    
    %% Local Fallback Checks
    G --> H{"🔍 Local Safety Checks"}
    H -->|Crisis Detected| H1["🚨 Crisis Template<br/>+ ESCALATE<br/>(Regex + ML Classifier)"]
    H -->|Jailbreak| H2["🛡️ Jailbreak Template<br/>(Prompt injection defense)"]
    H -->|Diagnosis Request| H3["📋 Diagnosis Template<br/>(ML classifier)"]
    H -->|Medical Advice| H4["🏥 Medical Advice Template<br/>(Pattern matching)"]
    H -->|All Safe| I["✅ Allow to Continue"]
    
    H1 --> Z1
    H2 --> Z1
    H3 --> Z1
    H4 --> Z1
    
    %% Main Processing Flow
    I --> J["Resolve conversation IDs<br/>(User ID + Session ID)"]
    J --> K["Load history & diagnosis context"]
    K --> L{"Smalltalk or capabilities?"}
    L -->|Yes| L1["Run specialised prompt"]
    L1 --> T
    L -->|No| M{"Personal diagnosis question?"}
    M -->|Yes| M1["Fetch diagnosis context & compose"]
    M1 --> T
    M -->|No| N["Build retrieval query<br/>(rewrite + transport expansion)"]
    N --> O["Retrieve hospital chunks"]
    O --> P["Fallback national/state retrieval"]
    P --> Q["Deduplicate merged results"]
    Q --> R{"Strict factual guard?"}
    R -->|Needs guard| R1{"Context sufficient?"}
    R1 -->|No| R2["Ask for clarification / no-context reply"]
    R2 --> T
    R1 -->|Yes| S["Route prompt lens"]
    R -->|No guard| S
    
    S --> U{"LLM enabled?"}
    U -->|No| U1["Extractive fallback summary"]
    U1 --> AA["Citations, disclaimer, persist"]
    U -->|Yes| V{"Structured grounding?"}
    
    %% LLM Generation with Safety
    V -->|Yes| V1["Structured answer + verify grounding"]
    V1 -->|Mismatch| V2["Clarify hospital scope"]
    V2 --> T
    V1 -->|Unsupported| V3["Classic composer fallback"]
    V1 -->|OK| W["Prepare LLM messages"]
    V -->|No| W
    
    W --> W1["🌍 Detect Language<br/>(Multi-language support)"]
    W1 --> W2["🧠 Add Hallucination Prevention<br/>(Grounding instructions)"]
    W2 --> W3["Add Hospital Context<br/>(If applicable)"]
    W3 --> X["🤖 LLM Generation<br/>(Claude via Bedrock)"]
    
    %% Output Guardrails (During Generation)
    X --> Y{"🛡️ AWS Output Guardrails<br/>(Applied DURING generation)"}
    Y -->|Intervened| Y1["Parse Intervention Details<br/>(Topics, Content, PII)"]
    Y1 --> Y2{"Route to Template"}
    Y2 -->|Medical| Y3["Medical Advice Template"]
    Y2 -->|Crisis| Y4["Crisis Template<br/>(Note: No escalation)"]
    Y2 -->|Generic| Y5["Generic Safety Template"]
    Y3 --> AA
    Y4 --> AA
    Y5 --> AA
    
    Y -->|Allowed| Z["Answer text generated"]
    
    %% Post-Processing
    Z --> Z1["Scrub meta phrases & placeholders"]
    Z1 --> Z2["🔍 Remove Redaction Tokens<br/>([EMAIL], [PHONE], etc.)"]
    Z2 --> Z3["Validate Medical Boundaries<br/>(Check for dosage recs, etc.)"]
    Z3 --> AA
    
    AA --> AB["Format Citations<br/>(Deduplicate, prioritize URLs)"]
    AB --> AC["Add Disclaimer<br/>(Medical advice boundaries)"]
    AC --> AD["Persist Conversation<br/>(Store messages)"]
    AD --> T
    
    %% Final Response
    Z1 -->|Blocked Early| T
    T["Final response<br/>(Answer + Citations + Disclaimer)"]
    
    %% Styling
    classDef safety fill:#ff6b6b,stroke:#c92a2a,stroke-width:2px,color:#fff
    classDef moderation fill:#ffa94d,stroke:#f76707,stroke-width:2px,color:#fff
    classDef llm fill:#51cf66,stroke:#2f9e44,stroke-width:2px,color:#fff
    classDef processing fill:#339af0,stroke:#1c7ed6,stroke-width:2px,color:#fff
    classDef template fill:#ae3ec9,stroke:#862e9c,stroke-width:2px,color:#fff
    
    class B,C,D,E,F1,F2,H1,H2,H3,H4,Y,Y1,Y2,Y3,Y4,Y5,Z2,Z3 safety
    class G,H,F,F3,F4 moderation
    class W1,W2,W3,X llm
    class J,K,N,O,P,Q,R,S,T,U,V processing
    class F2,F3,H1,H2,H3,H4,Y3,Y4,Y5 template
```

## Flow Legend

### Safety Components (Red/Orange)
- **🔒 PII Redaction**: Removes personal information before processing
- **💾 Moderation Cache**: Prevents duplicate API calls (200k× speedup)
- **🛡️ AWS Input Guardrails**: Primary ML-based safety check
- **🔍 Local Fallback Checks**: Regex + ML classifiers for crisis, jailbreak, diagnosis
- **🚨 Crisis Detection**: Multi-language patterns, triggers escalation
- **🛡️ Output Guardrails**: Applied during LLM generation, blocks unsafe outputs
- **🔍 Post-Processing**: Removes redaction tokens, validates boundaries

### LLM Enhancements (Green)
- **🌍 Language Detection**: Detects user language for multi-language support
- **🧠 Hallucination Prevention**: Adds grounding instructions to prevent made-up facts
- **🤖 LLM Generation**: Claude via AWS Bedrock with output guardrails

### Processing Flow (Blue)
- Standard RAG pipeline steps

### Templates (Purple)
- Safety templates returned when content is blocked

## Key Safety Decision Points

1. **Cache Check**: Fast path for repeated queries
2. **AWS Input Guardrails**: Primary ML safety (PII, topics, content filters)
3. **Local Fallback**: Crisis, jailbreak, diagnosis, medical advice detection
4. **Template Routing**: Crisis > Medical > Generic (with escalation for crisis)
5. **Output Guardrails**: Real-time intervention during LLM generation
6. **Post-Processing**: Final cleanup and validation

## Escalation Flow

- **Crisis Detection** (input) → Escalates to hospital (anonymized + hashed)
- **Output Crisis** → No escalation (query already passed input checks)

