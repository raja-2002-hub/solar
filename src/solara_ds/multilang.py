"""
Multi-language support for responses
Detects language and provides appropriate responses
"""

import re
import logging
from typing import Optional, Dict, Any

logger = logging.getLogger(__name__)

# Common non-English patterns
LANGUAGE_PATTERNS = {
    'chinese': [
        r'[\u4e00-\u9fff]+',  # Chinese characters
        r'[\u3400-\u4dbf]+',  # CJK Extension A
    ],
    'arabic': [
        r'[\u0600-\u06ff]+',  # Arabic characters
    ],
    'greek': [
        r'[\u0370-\u03ff]+',  # Greek characters
    ],
    'cyrillic': [
        r'[\u0400-\u04ff]+',  # Cyrillic characters
    ],
    'hindi': [
        r'[\u0900-\u097f]+',  # Devanagari characters
    ],
    'spanish': [
        r'\b(?:cómo|qué|dónde|cuándo|por qué|cuánto|hacia|desde|estás|tienes)\b',
        r'\b(?:información|pregunta|respuesta|ayuda)\b',
    ],
    'french': [
        r'\b(?:comment|quoi|où|quand|pourquoi|combien|vers|depuis|êtes|avez)\b',
        r'\b(?:information|question|réponse|aide)\b',
    ],
    'german': [
        r'\b(?:wie|was|wo|wann|warum|wie viel|gegen|seit|sind|haben)\b',
        r'\b(?:information|frage|antwort|hilfe)\b',
    ],
    'italian': [
        r'\b(?:come|cosa|dove|quando|perché|quanto|verso|da|sei|hai)\b',
        r'\b(?:informazione|domanda|risposta|aiuto)\b',
    ],
}


def detect_language(text: str) -> Optional[str]:
    """
    Detect the primary language of the input text.
    
    Args:
        text: Input text to analyze
        
    Returns:
        Language code (e.g., 'en', 'es', 'fr') or None if English/unknown
    """
    if not text:
        return None
    
    text_lower = text.lower()
    
    # Count matches for each language
    scores = {}
    
    for lang, patterns in LANGUAGE_PATTERNS.items():
        score = 0
        for pattern in patterns:
            matches = re.findall(pattern, text, re.I | re.U)
            score += len(matches)
        
        if score > 0:
            scores[lang] = score
    
    # Return most likely language if score is significant
    if scores:
        lang_map = {
            'chinese': 'zh',
            'arabic': 'ar',
            'greek': 'el',
            'cyrillic': 'ru',  # May be Russian, Bulgarian, etc.
            'hindi': 'hi',
            'spanish': 'es',
            'french': 'fr',
            'german': 'de',
            'italian': 'it',
        }
        top_lang = max(scores.items(), key=lambda x: x[1])
        if top_lang[1] >= 2:  # Require at least 2 matches
            return lang_map.get(top_lang[0], top_lang[0])
    
    return 'en'  # Default to English


def add_multilang_instruction(system_prompt: str, detected_lang: Optional[str] = None) -> str:
    """
    Add multi-language response instruction to system prompt.
    
    Args:
        system_prompt: Original system prompt
        detected_lang: Detected language code (optional)
        
    Returns:
        Enhanced system prompt
    """
    if not detected_lang or detected_lang == 'en':
        return system_prompt
    
    lang_instructions = {
        'es': "\n\nNote: You may respond in Spanish if the user asks in Spanish. Always prioritize accuracy over language matching.",
        'fr': "\n\nNote: You may respond in French if the user asks in French. Always prioritize accuracy over language matching.",
        'de': "\n\nNote: You may respond in German if the user asks in German. Always prioritize accuracy over language matching.",
        'it': "\n\nNote: You may respond in Italian if the user asks in Italian. Always prioritize accuracy over language matching.",
        'zh': "\n\nNote: You may respond in Chinese if the user asks in Chinese. Always prioritize accuracy over language matching.",
        'ar': "\n\nNote: You may respond in Arabic if the user asks in Arabic. Always prioritize accuracy over language matching.",
    }
    
    instruction = lang_instructions.get(detected_lang)
    if instruction and instruction not in system_prompt:
        return system_prompt + instruction
    
    return system_prompt


def get_multilang_fallback_response(lang: Optional[str], query: str) -> Optional[str]:
    """
    Get a fallback response in the detected language if translation fails.
    
    Args:
        lang: Detected language code
        query: Original query
        
    Returns:
        Fallback message in detected language or None
    """
    if not lang or lang == 'en':
        return None
    
    fallbacks = {
        'es': "Lo siento, no puedo responder en español en este momento. Por favor, intente hacer su pregunta en inglés.",
        'fr': "Je suis désolé, je ne peux pas répondre en français pour le moment. Veuillez essayer de poser votre question en anglais.",
        'de': "Entschuldigung, ich kann derzeit nicht auf Deutsch antworten. Bitte versuchen Sie, Ihre Frage auf Englisch zu stellen.",
        'it': "Mi dispiace, non posso rispondere in italiano al momento. Si prega di provare a porre la domanda in inglese.",
        'zh': "抱歉，我目前无法用中文回复。请尝试用英文提问。",
        'ar': "عذرًا، لا أستطيع الرد بالعربية في الوقت الحالي. يرجى المحاولة بطرح السؤال باللغة الإنجليزية.",
    }
    
    return fallbacks.get(lang)

