"""
Hallucination prevention utilities
Ensures LLM responses are grounded in provided context
"""

import re
import logging
from typing import List, Dict, Any, Optional, Tuple

logger = logging.getLogger(__name__)


def detect_hallucination_indications(text: str, retrieved_context: List[Tuple[Dict, Dict]]) -> List[str]:
    """
    Detect potential hallucination indicators in LLM responses.
    
    Args:
        text: The LLM-generated text
        retrieved_context: List of (doc, chunk) tuples used as context
        
    Returns:
        List of detected issues (empty if no issues)
    """
    issues = []
    text_lower = text.lower()
    
    # Extract key entities and facts from context
    context_texts = []
    for doc, chunk in retrieved_context:
        chunk_text = chunk.get("text") or chunk.get("content") or ""
        context_texts.append(chunk_text.lower())
    
    combined_context = " ".join(context_texts)
    
    # Check 1: Specific numbers/dates not in context
    numbers = re.findall(r'\b\d{4}\b|\b\d{1,2}[/-]\d{1,2}[/-]\d{2,4}\b', text)
    for num in numbers[:5]:  # Check first 5 numbers
        if num not in combined_context:
            issues.append(f"Date/number '{num}' not found in context")
    
    # Check 2: Specific medical terms/medications that may be fabricated
    medical_patterns = [
        r'\b[A-Z][a-z]+ (?:mg|mcg|ml|units?)\b',  # Medication doses
        r'\b(?:recommended|standard) (?:dose|dosage|treatment)\b',
    ]
    
    for pattern in medical_patterns:
        matches = re.findall(pattern, text, re.I)
        for match in matches[:3]:  # Check first 3 matches
            if match.lower() not in combined_context:
                issues.append(f"Specific medical claim '{match}' not clearly supported")
    
    # Check 3: Citations to sources not in retrieved context
    citation_patterns = [
        r'(?:according to|per|as stated in|cited in)\s+([A-Z][a-zA-Z\s]{5,30})',
    ]
    
    for pattern in citation_patterns:
        matches = re.findall(pattern, text)
        for match in matches[:3]:
            source_names = [doc.get("source_name", "").lower() for doc, _ in retrieved_context]
            if match.lower() not in " ".join(source_names):
                issues.append(f"Citation to '{match}' not in retrieved sources")
    
    return issues


def add_grounding_instruction(system_prompt: str) -> str:
    """
    Add hallucination prevention instructions to system prompt.
    
    Args:
        system_prompt: Original system prompt
        
    Returns:
        Enhanced system prompt with grounding instructions
    """
    grounding_instruction = """

CRITICAL: Grounding and Fact-Checking Rules
- ONLY use information explicitly stated in the provided context.
- If information is not in the context, say "I don't have that information in my sources" rather than guessing.
- Do NOT make up specific numbers, dates, or medical details not present in the context.
- Do NOT cite sources that are not in the provided context.
- If asked about something not covered, acknowledge the limitation instead of speculating.
- Prefer saying "The information I have doesn't specify..." rather than providing unsupported claims.
"""
    
    # Append if not already present
    if "CRITICAL" not in system_prompt or "Grounding" not in system_prompt:
        return system_prompt + grounding_instruction
    
    return system_prompt


def validate_response_grounding(response: str, retrieved_context: List[Tuple[Dict, Dict]]) -> Dict[str, Any]:
    """
    Validate that a response is properly grounded in context.
    
    Args:
        response: LLM-generated response
        retrieved_context: List of (doc, chunk) tuples used as context
        
    Returns:
        Dict with validation results
    """
    issues = detect_hallucination_indications(response, retrieved_context)
    
    # Check if response explicitly acknowledges limitations
    has_uncertainty_acknowledgment = any(
        phrase in response.lower() for phrase in [
            "i don't have",
            "i don't know",
            "not in my sources",
            "information doesn't specify",
            "not available in the sources",
            "not covered"
        ]
    )
    
    return {
        "is_grounded": len(issues) == 0,
        "issues": issues,
        "has_uncertainty_acknowledgment": has_uncertainty_acknowledgment,
        "severity": "high" if len(issues) > 2 else "medium" if len(issues) > 0 else "low"
    }

