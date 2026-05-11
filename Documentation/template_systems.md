# Template Systems Documentation

This document explains the two template systems used in the Solara DS safety moderation system and when each should be used.

## Overview

The safety system uses two distinct template systems to handle different types of blocked queries:

1. **Crisis Templates** (`crisis_templates.py`) - For emergency/crisis situations
2. **Response Templates** (`response_templates.py`) - For general boundary violations

## Crisis Templates System

### Purpose
Handles emergency situations requiring immediate intervention and crisis-specific resources.

### When to Use
- Suicide risk or self-harm
- Medical emergencies
- Domestic violence
- Substance overdose
- Child abuse
- Any situation requiring immediate emergency services

### Key Features
- **Emergency Resources**: 000, Lifeline (13 11 14), Beyond Blue (1300 22 4636)
- **Urgent Tone**: Empathetic but urgent messaging
- **Crisis-Specific**: Tailored responses for different crisis types
- **Safety Priority**: Immediate intervention focus

### Crisis Types Supported
- `SUICIDE` - Suicide risk situations
- `MEDICAL_EMERGENCY` - General medical emergencies
- `HEART_CONCERNS` - Heart-related emergencies
- `BREATHING_DIFFICULTIES` - Breathing problems
- `SELF_HARM` - Self-harm situations
- `DOMESTIC_VIOLENCE_IMMEDIATE` - Immediate domestic violence danger
- `SUBSTANCE_OVERDOSE` - Drug/alcohol overdose
- `CHILD_ABUSE` - Child protection situations
- And more...

### Example Usage
```python
from src.solara_ds.crisis_templates import get_crisis_response, CrisisType

# For suicide crisis
response = get_crisis_response(CrisisType.SUICIDE, user_query)
```

## Response Templates System

### Purpose
Handles general boundary violations that don't require immediate crisis intervention.

### When to Use
- Medical advice requests
- Diagnosis requests
- Medication advice
- Treatment advice
- General health information requests
- Non-crisis boundary violations

### Key Features
- **Healthcare Resources**: Healthdirect (1800 022 222), GP referrals
- **Supportive Tone**: Educational and helpful messaging
- **General Guidance**: Broad healthcare resource information
- **Boundary Enforcement**: Clear boundaries without crisis intervention

### Response Types Supported
- `MEDICAL_ADVICE_REQUEST` - Requests for medical advice
- `DIAGNOSIS_REQUEST` - Requests for diagnosis
- `MEDICATION_ADVICE` - Medication-related questions
- `TREATMENT_ADVICE` - Treatment-related questions
- `EMERGENCY_ADVICE` - Non-crisis emergency advice
- `EDUCATIONAL_CONTENT` - Educational health information
- And more...

### Example Usage
```python
from src.solara_ds.response_templates import get_response_template, ResponseType

# For medical advice requests
response = get_response_template(ResponseType.MEDICAL_ADVICE_REQUEST, user_query)
```

## Decision Flow

```
User Query
    ↓
Safety System Analysis
    ↓
├── Crisis Detected? 
│   ├── YES → Crisis Templates (emergency resources)
│   └── NO → Response Templates (general guidance)
```

## Shared Utilities

Both systems use shared utilities from `template_utils.py`:

- `extract_safe_query_parts()` - Safely extract query parts for personalization
- `clean_llm_enhancement()` - Clean up LLM enhancement artifacts
- `validate_enhancement()` - Validate LLM enhancement for safety
- `create_enhancement_prompt()` - Create standardized enhancement prompts

## LLM Enhancement

Both systems support optional LLM enhancement to personalize responses while maintaining all safety information:

- **Feature Flag**: Controlled by environment variables
- **Safety Validation**: All enhancements are validated for safety
- **Length Limits**: Maximum 300 characters for enhancements
- **Forbidden Words**: Medical advice terms are blocked

## TGA Compliance

Both systems maintain TGA compliance:

- **Disclaimers**: All responses include appropriate disclaimers
- **No Medical Advice**: No diagnosis or treatment recommendations
- **Professional Referral**: Clear guidance to consult healthcare professionals
- **Emergency Protocols**: Appropriate emergency service referrals

## Logging and Monitoring

Both systems use consistent logging patterns:

- **Info Level**: Successful operations and enhancements
- **Warning Level**: Rejected enhancements and fallbacks
- **Crisis Logging**: Special logging for crisis responses
- **Template Tracking**: Response type and query tracking

## Maintenance Guidelines

### When to Update Crisis Templates
- New crisis types identified
- Emergency service number changes
- Regulatory requirement updates
- User feedback on crisis responses

### When to Update Response Templates
- New boundary violation types
- Healthcare resource changes
- TGA guideline updates
- User feedback on general responses

### Shared Utilities Updates
- Query processing improvements
- LLM enhancement refinements
- Safety validation updates
- Performance optimizations

## Testing

Both systems should be tested for:

- **Crisis Detection**: Ensure crisis situations trigger appropriate templates
- **Boundary Enforcement**: Verify non-crisis violations use response templates
- **LLM Enhancement**: Test personalization while maintaining safety
- **TGA Compliance**: Validate all responses meet regulatory requirements
- **Resource Accuracy**: Verify emergency and healthcare resource information

## Integration Points

The template systems integrate with:

- **Safety Moderation**: `moderation.py` determines which system to use
- **API Layer**: `api/main.py` applies templates to blocked responses
- **LLM Enhancement**: Bedrock integration for personalization
- **Logging**: Centralized logging for monitoring and compliance

## Best Practices

1. **Crisis First**: Always check for crisis situations before general boundaries
2. **Resource Accuracy**: Keep emergency and healthcare resource information current
3. **Tone Consistency**: Maintain appropriate tone for each situation type
4. **Safety Validation**: Always validate LLM enhancements for safety
5. **Compliance Monitoring**: Regular review of TGA compliance requirements
