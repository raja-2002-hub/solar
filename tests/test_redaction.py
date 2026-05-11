# Unit tests for PII redaction: ensure emails, phone numbers, DOB with cues, and names are masked,
# while non-PII content relevant for retrieval remains intact.
from src.solara_ds.redaction import (
    redact_text,
    EMAIL_TOKEN,
    PHONE_TOKEN,
    DOB_TOKEN,
    NAME_TOKEN,
)


# Email addresses should be replaced and the local part should not appear.
def test_email_redaction():
    print("\n🧪 TEST: Email address redaction")
    print("   Testing that emails are replaced with [EMAIL] token")
    s = "Please email me at alice.smith@example.com."
    out = redact_text(s)
    print(f"   Input: {s}")
    print(f"   Output: {out}")
    assert EMAIL_TOKEN in out
    assert "alice" not in out.lower()
    print("   ✅ Email redacted successfully")


# Phone numbers in common international and AU formats should be masked.
def test_phone_redaction_international_and_au():
    print("\n🧪 TEST: Phone number redaction (international & AU formats)")
    print("   Testing various phone formats: +61, 04xx, (03), +1")
    cases = ["+61 412 345 678", "0412 345 678", "(03) 9123 4567", "+1 (650) 555-1234"]
    for c in cases:
        out = redact_text(f"Call {c} please")
        print(f"   '{c}' -> {PHONE_TOKEN in out and '[PHONE]' or 'NOT REDACTED'}")
        assert PHONE_TOKEN in out
    print("   ✅ All phone formats redacted")


# Only redact dates of birth when preceded by a cue; plain dates should not be masked.
def test_dob_only_with_cue():
    print("\n🧪 TEST: Date of birth redaction (only with cue)")
    print("   Testing DOB with cue is redacted, plain dates are not")
    s = "DOB: 1990-03-12"
    out = redact_text(s)
    print(f"   With cue: '{s}' -> {DOB_TOKEN in out and '[DOB]' or 'NOT REDACTED'}")
    assert DOB_TOKEN in out
    # simple date is ok (no PII)
    s2 = "On 1990-03-12 we visited hospital."
    out2 = redact_text(s2)
    print(f"   Plain date: '{s2}' -> {DOB_TOKEN in out2 and '[DOB]' or 'NOT REDACTED'}")
    assert DOB_TOKEN not in out2
    print("   ✅ DOB redaction works only with cues")


# Name cues and titles should trigger masking of person names.
def test_name_cues_and_titles():
    print("\n🧪 TEST: Name redaction with cues and titles")
    print("   Testing that names are redacted when preceded by cues (name, patient, Dr)")
    assert NAME_TOKEN in redact_text("My name is John Doe and I feel dizzy.")
    assert NAME_TOKEN in redact_text("Patient: Jane Doe reports nausea.")
    assert NAME_TOKEN in redact_text("Dr Jane Doe confirmed the plan.")
    print("   ✅ Names with cues/titles redacted")


# JSON-like name fields should have their values masked.
def test_json_field_name():
    print("\n🧪 TEST: Name redaction in JSON fields")
    print("   Testing that names in JSON 'name' fields are redacted")
    s = '{"name":"Bob Marley","age":40}'
    out = redact_text(s)
    print(f"   Input: {s}")
    print(f"   Output: {out}")
    assert NAME_TOKEN in out
    assert "Bob" not in out
    print("   ✅ JSON name field redacted")


# Non-PII tokens that aid retrieval (e.g., medical terms) should be preserved.
def test_non_pii_tokens_preserved_for_retrieval():
    print("\n🧪 TEST: Non-PII medical terms preserved")
    print("   Testing that medical terms (chemotherapy, nausea, fatigue) are NOT redacted")
    s = "John Doe asks about chemotherapy side effects like nausea and fatigue."
    out = redact_text(s)
    print(f"   Input: {s}")
    print(f"   Output: {out}")
    assert "chemotherapy" in out and "fatigue" in out
    print("   ✅ Medical terms preserved for retrieval")
