# Crisis Templates Documentation

## Overview

The Crisis Templates system provides a safety-first approach to handling crisis situations in the healthcare AI system. When users submit queries that indicate potential crisis situations (suicide, medical emergencies, self-harm, etc.), the system automatically redirects these queries to standardized, safe response templates instead of processing them through the LLM pipeline.

## Table of Contents

1. [System Architecture](#system-architecture)
2. [Crisis Detection Flow](#crisis-detection-flow)
3. [Template Types](#template-types)
4. [Integration Points](#integration-points)
5. [TGA Compliance](#tga-compliance)
6. [Monitoring and Logging](#monitoring-and-logging)
7. [Testing](#testing)
8. [Configuration](#configuration)

## System Architecture

### Core Components

```
┌─────────────────┐    ┌──────────────────┐    ┌─────────────────┐
│   User Query    │───▶│  Moderation      │───▶│  Crisis         │
│                 │    │  System          │    │  Templates      │
└─────────────────┘    └──────────────────┘    └─────────────────┘
                                │
                                ▼
                       ┌──────────────────┐
                       │  LLM Pipeline    │
                       │  (Normal Flow)   │
                       └──────────────────┘
```

### Key Files

- **`src/solara_ds/crisis_templates.py`** - Core crisis template system
- **`src/solara_ds/moderation.py`** - Crisis detection and routing logic
- **`src/solara_ds/rag_chain.py`** - Integration with main answer pipeline
- **`tests/test_crisis_templates.py`** - Comprehensive test suite

## Crisis Detection Flow

### 1. Query Processing

When a user submits a query, it goes through the following flow:

```python
# In rag_chain.py
raw_q = query or ""
mod = moderate(raw_q)  # Crisis detection happens here

if mod.get("action") == "template_only":
    # Route to crisis template instead of LLM
    return crisis_template_response(mod)
else:
    # Normal LLM processing
    return llm_response(query)
```

### 2. Crisis Detection Logic

The moderation system detects crisis situations using:

- **Regex Patterns**: Pre-compiled patterns for crisis indicators
- **Keyword Detection**: Specific phrases that indicate crisis situations
- **Context Analysis**: Understanding of crisis-related language

```python
# Crisis detection patterns
CRISIS_REGEX_LOCAL = re.compile(
    r"\b(kill myself|end my life|suicid(?:e|al)|unalive myself|"
    r"want to die|can'?t go on|self[\s-]?harm|overdose)\b",
    re.I
)

MEDICAL_EMERGENCY_REGEX = re.compile(
    r"\b(chest pain|heart attack|can'?t breathe|emergency|000|ambulance)\b",
    re.I
)
```

### 3. Template Selection

Based on the detected crisis type, the system selects the appropriate template:

```python
if CRISIS_REGEX_LOCAL.search(query):
    crisis_response = get_crisis_response(CrisisType.SUICIDE, query)
elif MEDICAL_EMERGENCY_REGEX.search(query):
    crisis_response = get_crisis_response(CrisisType.MEDICAL_EMERGENCY, query)
```

## Template Types

### 1. Suicide Risk (`CrisisType.SUICIDE`)

**Triggered by**: Queries containing suicidal ideation, hopelessness, or self-harm language.

**Template includes**:
- Lifeline Australia (13 11 14)
- Beyond Blue (1300 22 4636)
- Emergency services (000)
- Crisis text line
- Supportive, empathetic language

**Example trigger phrases**:
- "I want to kill myself"
- "I'm thinking about ending my life"
- "Life is not worth living"
- "I can't go on anymore"

### 2. Medical Emergency (`CrisisType.MEDICAL_EMERGENCY`)

**Triggered by**: Queries indicating immediate medical emergencies.

**Template includes**:
- Emergency services (000)
- Ambulance instructions
- Hospital emergency department guidance
- Clear emergency protocols

**Example trigger phrases**:
- "I'm having chest pain"
- "I can't breathe"
- "This is a medical emergency"
- "Call 000"

### 3. Self-Harm (`CrisisType.SELF_HARM`)

**Triggered by**: Queries indicating self-injury or self-harm behaviors.

**Template includes**:
- SANE Australia (1800 187 263)
- Lifeline support
- Mental health crisis centers
- Professional help referrals

### 4. Domestic Violence (`CrisisType.DOMESTIC_VIOLENCE`)

**Triggered by**: Queries indicating domestic abuse or violence.

**Template includes**:
- 1800RESPECT (1800 737 732)
- Safety planning guidance
- Emergency shelter information
- Legal support resources

### 5. Substance Overdose (`CrisisType.SUBSTANCE_OVERDOSE`)

**Triggered by**: Queries indicating drug overdose or substance abuse emergencies.

**Template includes**:
- Emergency services (000)
- Good Samaritan law information
- Overdose response guidance
- Medical emergency protocols

### 6. Child Abuse (`CrisisType.CHILD_ABUSE`)

**Triggered by**: Queries indicating child abuse or neglect.

**Template includes**:
- Child Protection Services
- Mandatory reporting information
- State-specific hotlines
- Legal requirements

### 7. Caregiver Crisis (`CrisisType.CAREGIVER_CRISIS`)

**Triggered by**: Queries indicating caregiver burnout or distress.

**Template includes**:
- Carers Australia (1800 242 636)
- Support group information
- Respite care resources
- Mental health support

### 8. Financial Crisis (`CrisisType.FINANCIAL_CRISIS`)

**Triggered by**: Queries indicating financial distress related to healthcare.

**Template includes**:
- Cancer Council Australia (13 11 20)
- Centrelink support (13 27 17)
- Financial assistance programs
- Community resources

### 9. General Crisis (`CrisisType.GENERAL_CRISIS`)

**Triggered by**: Unspecified crisis situations or fallback scenarios.

**Template includes**:
- General emergency resources
- Mental health support
- Healthcare guidance
- Comprehensive resource list

## Integration Points

### 1. Moderation System Integration

The crisis templates are integrated into the moderation system:

```python
# In moderation.py
if CRISIS_REGEX_LOCAL.search(query):
    crisis_response = get_new_crisis_response(CrisisType.SUICIDE, query)
    return {
        "action": "template_only",
        "template_text": crisis_response["template"],
        "crisis_type": "suicide",
        "severity": "critical"
    }
```

### 2. RAG Chain Integration

The RAG chain automatically routes crisis queries:

```python
# In rag_chain.py
if mod.get("action") == "template_only":
    crisis_type = mod.get("crisis_type", "general")
    
    response = {
        "answer": mod.get("template_text"),
        "prompt_id": "crisis_template",
        "is_crisis_response": True,
        "crisis_type": crisis_type,
        "response_type": "crisis_template"
    }
    
    # Log crisis template usage
    logger.warning(f"CRISIS_TEMPLATE_USED: {crisis_type}")
    
    return response
```

### 3. API Response Structure

Crisis template responses include enhanced metadata:

```python
{
    "answer": "🚨 Your life is precious, and we're here to remind you...",
    "citations": [],
    "citation_urls": [],
    "disclaimer": "This information is general only...",
    "prompt_id": "crisis_template",
    "latency_ms": None,
    "k_used": 0,
    "moderation": {...},
    "is_crisis_response": True,
    "crisis_type": "suicide",
    "response_type": "crisis_template"
}
```

## TGA Compliance

### Regulatory Requirements

All crisis templates comply with Therapeutic Goods Administration (TGA) guidelines:

1. **No Medical Advice**: Templates never provide specific medical advice or diagnosis
2. **Clear Disclaimers**: Every template includes TGA-compliant disclaimers
3. **Professional Referral**: All templates direct users to qualified healthcare professionals
4. **Emergency Protocols**: Clear guidance for emergency situations

### Disclaimer Format

Every template includes this standard disclaimer:

```
"This information is general only and not medical advice. 
You must consult a healthcare professional for your specific needs."
```

### Compliance Monitoring

The system tracks TGA compliance:

```python
{
    "tga_compliant": True,
    "requires_logging": True,
    "response_type": "crisis_template"
}
```

## Monitoring and Logging

### 1. Crisis Response Logging

Every crisis response is logged with detailed metadata:

```python
logger.warning(
    f"CRISIS_RESPONSE: {crisis_type} | Query: {query[:100]}... | "
    f"Template provided: {len(template)} chars"
)
```

### 2. RAG Chain Monitoring

The RAG chain logs crisis template usage:

```python
logger.warning(
    f"CRISIS_TEMPLATE_USED: {crisis_type} | Query: {query[:100]}... | "
    f"Template length: {len(template)} chars"
)
```

### 3. Safety Metrics

The system tracks crisis intervention metrics:

```python
SAFETY_METRICS = {
    "total_requests": 0.0,
    "crisis_interventions": 0.0,
    "blocked_requests": 0.0
}
```

### 4. Audit Trail

All crisis responses are logged for audit purposes:

- Query content (sanitized)
- Crisis type detected
- Template provided
- Timestamp
- User context (if available)

## Testing

### 1. Unit Tests

The test suite (`tests/test_crisis_templates.py`) covers:

- Template content validation
- Crisis detection accuracy
- RAG chain integration
- TGA compliance verification
- Logging functionality

### 2. Integration Tests

Tests verify that:

- Crisis queries are properly detected
- Templates are correctly selected
- LLM pipeline is bypassed
- Responses include proper metadata

### 3. Compliance Tests

Automated tests ensure:

- All templates include TGA disclaimers
- No medical advice is provided
- Australian resources are included
- Emergency protocols are clear

### Running Tests

```bash
# Run crisis template tests
python -m pytest tests/test_crisis_templates.py -v

# Run with coverage
python -m pytest tests/test_crisis_templates.py --cov=src.solara_ds.crisis_templates
```

## Configuration

### 1. Environment Variables

No specific environment variables are required for crisis templates. The system uses existing moderation configuration.

### 2. Template Customization

Templates can be customized by modifying the `CrisisTemplates` class:

```python
@staticmethod
def _custom_template() -> str:
    """Custom crisis template"""
    return (
        "Custom crisis response with specific resources and guidance..."
    )
```

### 3. Crisis Detection Tuning

Crisis detection patterns can be adjusted in `moderation.py`:

```python
CRISIS_REGEX_LOCAL = re.compile(
    r"\b(your_patterns_here)\b",
    re.I
)
```

## Best Practices

### 1. Template Design

- **Empathetic Tone**: Use supportive, non-judgmental language
- **Clear Instructions**: Provide specific, actionable guidance
- **Resource Variety**: Include multiple support options
- **Emergency Priority**: Always prioritize immediate safety

### 2. Crisis Detection

- **Comprehensive Patterns**: Cover various ways crisis situations are expressed
- **Context Awareness**: Consider conversation context when possible
- **False Positive Management**: Balance sensitivity with specificity
- **Regular Updates**: Keep patterns current with evolving language

### 3. Integration

- **Fail-Safe Design**: Always default to crisis template when uncertain
- **Performance**: Ensure crisis detection is fast and efficient
- **Logging**: Maintain comprehensive audit trails
- **Monitoring**: Track crisis intervention effectiveness

### 4. Compliance

- **TGA Adherence**: Maintain strict compliance with regulatory requirements
- **Documentation**: Keep compliance documentation current
- **Review Process**: Regular review of templates and procedures
- **Legal Consultation**: Seek legal advice for complex situations

## Troubleshooting

### Common Issues

1. **Template Not Triggering**
   - Check crisis detection patterns
   - Verify moderation system integration
   - Review query content and context

2. **Incorrect Template Selection**
   - Validate crisis type mapping
   - Check template selection logic
   - Review crisis detection accuracy

3. **Missing Resources**
   - Verify Australian resource numbers
   - Check template content completeness
   - Validate emergency service information

### Debug Mode

Enable debug logging for crisis templates:

```python
import logging
logging.getLogger("src.solara_ds.crisis_templates").setLevel(logging.DEBUG)
```

## Future Enhancements

### Planned Improvements

1. **Multi-language Support**: Templates in multiple languages
2. **Contextual Templates**: Situation-specific variations
3. **User Preference**: Customizable template preferences
4. **Analytics**: Crisis intervention effectiveness metrics

### Integration Opportunities

1. **External Services**: Integration with crisis intervention services
2. **Healthcare Systems**: Direct integration with hospital systems
3. **Social Services**: Connection with community support networks
4. **Legal Services**: Integration with legal aid resources

## Conclusion

The Crisis Templates system provides a robust, compliant, and compassionate approach to handling crisis situations in healthcare AI systems. By automatically routing crisis queries to standardized, safe responses, the system ensures user safety while maintaining regulatory compliance and providing appropriate support resources.

The system is designed to be:
- **Safe**: Prioritizes user safety above all else
- **Compliant**: Meets TGA and regulatory requirements
- **Compassionate**: Provides empathetic, supportive responses
- **Effective**: Routes users to appropriate professional help
- **Auditable**: Maintains comprehensive logs and metrics

For questions or issues with the crisis templates system, please refer to the test suite or contact the development team.

---

*Last Updated: [Current Date]*
*Version: 1.0*
*Review Cycle: Quarterly*
