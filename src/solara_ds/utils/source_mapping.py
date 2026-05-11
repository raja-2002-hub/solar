# src/solara_ds/utils/source_mapping.py
from __future__ import annotations
import re
from urllib.parse import urlparse
from typing import Optional

# --- Domain → source_type mapping (expand as needed) ---
_DOMAIN_MAP = {
    # National
    "cancer.org.au": "national",
    # State Cancer Councils
    "cancervic.org.au": "state",
    "cancerqld.org.au": "state",
    "cancersa.org.au": "state",
    "cancerwa.asn.au": "state",
    "cancertas.org.au": "state",
    "cancernt.org.au": "state",
    "cancercouncil.com.au": "state",  # path may indicate specific state site
    # State Health Depts
    "health.nsw.gov.au": "state",
    "health.vic.gov.au": "state",
    "health.qld.gov.au": "state",
    "health.wa.gov.au": "state",
    "sahealth.sa.gov.au": "state",
    "health.tas.gov.au": "state",
    "health.nt.gov.au": "state",
    "eviq.org.au": "state",
    # Hospitals / Services
    "petermac.org": "hospital",
    "svha.org.au": "hospital",
    "barwonhealth.org.au": "hospital",
    
}

_STATE_TOKENS = {"nsw", "vic", "qld", "sa", "wa", "tas", "nt", "act"}

def _domain_from_url(url: str) -> Optional[str]:
    try:
        host = urlparse(url).netloc.lower()
        return host or None
    except Exception:
        return None

def _map_domain(host: str, url: str) -> Optional[str]:
    # Exact host match first
    for d, st in _DOMAIN_MAP.items():
        if host.endswith(d):
            # extra path-based hints for cancercouncil.com.au/{state}
            if d == "cancercouncil.com.au":
                path = urlparse(url).path.lower()
                if any(f"/{s}/" in path or path.endswith(f"/{s}") for s in _STATE_TOKENS):
                    return "state"
                # default to state (they’re state-run sites on this domain)
                return "state"
            return st
    return None

def _from_source_field(source_name: str) -> Optional[str]:
    s = (source_name or "").lower()
    if not s.strip():
        return None

    # Cancer Council - more specific matching
    if "cancer council" in s:
        # If a state token appears near the phrase → state
        if any(tok in s for tok in _STATE_TOKENS):
            return "state"
        if "australia" in s or "national" in s:
            return "national"
        # Default CC → national (often implies national)
        return "national"

    # Hospitals / services - more comprehensive matching
    hospital_indicators = [
        "hospital", "health service", "healthservice", "health network", 
        "svha", "peter mac", "petermac", "barwon", "rch", "royal children",
        "st vincent", "monash health", "austin health", "alfred", "epworth"
    ]
    if any(x in s for x in hospital_indicators):
        return "hospital"

    # Health departments (state)
    if "health.gov.au" in s or "department of health" in s:
        # Without a clear country/state qualifier, be conservative → state common case
        return "state"

    return None

def _from_text(text: str) -> Optional[str]:
    t = (text or "").lower()
    if not t.strip():
        return None

    # Strong signals for national
    national_indicators = [
        "cancer council 13 11 20", "cancer council australia", 
        "national cancer", "australian cancer", "cancer australia"
    ]
    if any(indicator in t for indicator in national_indicators):
        return "national"

    # Strong signals for state
    state_indicators = [
        "cancer council nsw", "cancer council vic", "cancer council qld",
        "cancer council sa", "cancer council wa", "cancer council tas",
        "cancer council nt", "cancer council act"
    ]
    if any(indicator in t for indicator in state_indicators):
        return "state"

    # Strong signals for hospital
    hospital_indicators = [
        "peter mac", "st vincent", "svha", "eviq", "royal children",
        "monash health", "austin health", "alfred", "epworth", "barwon health"
    ]
    if any(indicator in t for indicator in hospital_indicators):
        return "hospital"

    # Generic tokens: if a state token appears and there's "cancer council" or "health"
    if ("cancer council" in t or "health" in t) and any(f" {s} " in t for s in _STATE_TOKENS):
        return "state"

    return None

def detect_source_type(url: Optional[str], source_name: Optional[str], text_snippet: Optional[str]) -> str:
    """
    Returns one of: 'hospital' | 'national' | 'state'
    Deterministic order: URL domain → Source field → Text content → fallback=national
    """
    # 1) URL → domain mapping
    if url:
        host = _domain_from_url(url)
        if host:
            st = _map_domain(host, url)
            if st:
                return st

    # 2) Source field
    st = _from_source_field(source_name or "")
    if st:
        return st

    # 3) Text snippet (first ~800 chars ideally)
    st = _from_text(text_snippet or "")
    if st:
        return st

    # 4) Fallback (requested: remove 'generic' and bias to national)
    return "national"
