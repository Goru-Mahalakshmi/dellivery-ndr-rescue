"""Tests for local PII extraction and masking."""
from backend.pii import extract_address_fields, mask_for_llm, redact_for_log


def test_extracts_english_hinglish_hindi_tamil_addresses():
    en = extract_address_fields("The address is wrong. It is Flat 302, Shanti Apartments, Sector 21, near SBI ATM, pincode 560038")
    assert en == {"line1": "Flat 302, Shanti Apartments, Sector 21", "landmark": "SBI ATM", "pincode": "560038"}

    hi_r = extract_address_fields("Address galat hai. Flat 302, Shanti Apartments, Sector 21, Reliance Fresh ke paas, pincode 226010")
    assert hi_r == {"line1": "Flat 302, Shanti Apartments, Sector 21", "landmark": "Reliance Fresh", "pincode": "226010"}

    ta = extract_address_fields("முகவரி தவறு. B-17, Green Park Extension, Hanuman temple அருகில், பின்கோடு 600020")
    assert ta == {"line1": "B-17, Green Park Extension", "landmark": "Hanuman temple", "pincode": "600020"}


def test_extracts_bad_5_digit_pincode_for_rejection():
    bad = extract_address_fields("Address galat hai. Flat 302, Shanti Apartments, Sector 21, SBI ATM ke paas, pincode 41102")
    assert bad["pincode"] == "41102"
    corr = extract_address_fields("Sorry, 411021 hai")
    assert corr["pincode"] == "411021"
    assert corr["line1"] is None


def test_mask_for_llm_removes_phone_name_address_pin():
    raw = "Hi I am Kavya, call 9876543210. Address: Flat 302, Shanti Apartments, Sector 21, near SBI ATM, pincode 560038"
    masked = mask_for_llm(raw, customer_name="Kavya Sharma")
    assert "9876543210" not in masked
    assert "Kavya" not in masked
    assert "Flat 302" not in masked
    assert "560038" not in masked
    assert "<PHONE>" in masked and "<NAME>" in masked and "<PIN>" in masked


def test_redact_for_log_scrubs_bearer_and_phone():
    out = redact_for_log("Authorization: Bearer secret_abc123 phone=9167021521")
    assert "secret_abc123" not in out
    assert "9167021521" not in out
