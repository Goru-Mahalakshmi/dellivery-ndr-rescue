"""Local PII extraction and masking BEFORE any text reaches Groq or logs.

Guarantees:
- Phone numbers, customer names, and street addresses are masked locally.
- Address parts (line1, landmark, pincode) are extracted locally in Python.
- Also provides log redaction helpers.
"""
from __future__ import annotations

import re

PHONE_RE = re.compile(r"(?<!\d)(?:\+?91[\s\-]?)?[6-9]\d{4}[\s\-]?\d{5}(?!\d)")
PIN_CANDIDATE_RE = re.compile(
    r"(?:pincode|pin\s*code|pin|पिनकोड|पिन|பின்கோடு)\s*[:\-]?\s*(\d{4,7})(?!\d)",
    re.IGNORECASE,
)
SIX_DIGIT_RE = re.compile(r"(?<!\d)(\d{6})(?!\d)")
FIVE_DIGIT_PIN_RE = re.compile(r"(?<!\d)(\d{5})(?!\d)")
EMAIL_RE = re.compile(r"\b[\w.\-+]+@[\w\-]+\.[\w.\-]+\b")

ADDRESS_PREFIX_RE = re.compile(
    r"^(?:.*?\b(?:full\s+)?address\s*[:\-]\s*"
    r"|(?:the\s+)?address\s+is\s+wrong\.?\s*(?:it\s+is\s*)?"
    r"|house\s+(?:no\.?|number)\s+(?:is\s+)?missing\.?\s*(?:full\s+address\s*[:\-]?\s*)?"
    r"|address\s+galat\s+hai\.?\s*"
    r"|ghar\s+ka\s+number\s+missing\s+tha\.?\s*"
    r"|पता\s+गलत\s+है[।.]?\s*"
    r"|घर\s+का\s+नंबर\s+नहीं\s+था[।.]?\s*"
    r"|முகவரி\s+தவறு\.?\s*)",
    re.IGNORECASE,
)

# Landmark patterns for English, Hinglish, Hindi, Tamil
LANDMARK_PATTERNS = [
    # "landmark SBI ATM" (stops before comma, pin, or end)
    re.compile(r"\blandmark\s+([^,।]+?)(?=\s*,\s*(?:pin|pincode|பின்கோடு|पिनकोड|\d)|,\s*$|$)", re.IGNORECASE),
    # "near SBI ATM"
    re.compile(r"\bnear\s+([^,।]+?)(?=\s*,\s*(?:pin|pincode|\d)|$)", re.IGNORECASE),
    # "Reliance Fresh ke paas"
    re.compile(r",\s*([^,।]+?)\s+ke\s+paas\b", re.IGNORECASE),
    # "Reliance Fresh के पास"
    re.compile(r",\s*([^,।]+?)\s+के\s+पास", re.IGNORECASE),
    # "Reliance Fresh அருகில்"
    re.compile(r",\s*([^,।]+?)\s+அருகில்", re.IGNORECASE),
]

ADDRESS_SIGNAL_WORDS = (
    "flat", "house", "plot", "apartment", "apt", "sector", "lane", "cross",
    "nagar", "colony", "extension", "road", "marg", "gali", "floor", "block",
    "landmark", "near", "ke paas", "के पास", "அருகில்", "address", "पता", "முகவரி",
    "pincode", "பின்கோடு", "पिनकोड",
)


def extract_pincode(text: str) -> str | None:
    """Extract a pincode candidate (including malformed 4-5 digit ones so we can reject them)."""
    m = PIN_CANDIDATE_RE.search(text)
    if m:
        return m.group(1)
    m6 = SIX_DIGIT_RE.search(text)
    if m6:
        return m6.group(1)
    # Only treat a 5-digit number as a pincode if it looks like a short correction or address text
    m5 = FIVE_DIGIT_PIN_RE.search(text)
    if m5 and any(tok in text.lower() for tok in ("pin", "sorry", "पिन", "பின்", "address", "पता", "முகவரி", "landmark", "near", "ke paas")):
        return m5.group(1)
    return None


def extract_address_fields(text: str) -> dict[str, str | None]:
    """Locally extract line1, landmark, and pincode from a customer message."""
    pincode = extract_pincode(text)
    cleaned = ADDRESS_PREFIX_RE.sub("", text.strip()).strip()
    landmark = None

    for pat in LANDMARK_PATTERNS:
        m = pat.search(cleaned)
        if m:
            landmark = m.group(1).strip(" ,.।")
            break

    # Remove trailing landmark/pincode clauses to obtain clean line1
    line1 = cleaned
    cut_patterns = [
        r",?\s*\blandmark\b.*$",
        r",?\s*\bnear\b.*$",
        r",\s*[^,।]+?\s+ke\s+paas\b.*$",
        r",\s*[^,।]+?\s+के\s+पास.*$",
        r",\s*[^,।]+?\s+அருகில்.*$",
        r",?\s*(?:pincode|pin\s*code|pin|पिनकोड|पिन|பின்கோடு)\s*[:\-]?\s*\d+.*$",
        r",?\s*\d{5,6}\s*$",
    ]
    for cp in cut_patterns:
        line1 = re.sub(cp, "", line1, flags=re.IGNORECASE).strip(" ,.।")

    # Reject trivial non-address strings (e.g. "Sorry, 411021 hai")
    if len(line1) < 6 or re.match(r"^(?:sorry|माफ़|மன்னிக்கவும்)\b", line1, re.IGNORECASE):
        line1 = None

    return {
        "line1": line1,
        "landmark": landmark,
        "pincode": pincode,
    }


def mask_for_llm(text: str, customer_name: str | None = None) -> str:
    """Mask phone numbers, emails, customer name, pincodes, and address details before calling Groq."""
    masked = PHONE_RE.sub("<PHONE>", text or "")
    masked = EMAIL_RE.sub("<EMAIL>", masked)

    if customer_name:
        for part in customer_name.strip().split():
            if len(part) >= 2:
                masked = re.sub(re.escape(part), "<NAME>", masked, flags=re.IGNORECASE)

    # Mask address lines if message looks like an address update
    lower = masked.lower()
    if any(word in lower for word in ADDRESS_SIGNAL_WORDS) and (
        re.search(r"\d", masked) or "landmark" in lower or "near" in lower
    ):
        fields = extract_address_fields(masked)
        if fields["line1"]:
            masked = masked.replace(fields["line1"], "<ADDRESS>")
        if fields["landmark"]:
            masked = masked.replace(fields["landmark"], "<LANDMARK>")
        if fields["pincode"]:
            masked = masked.replace(fields["pincode"], "<PIN>")
    else:
        masked = SIX_DIGIT_RE.sub("<PIN>", masked)

    return masked


def redact_for_log(text: str) -> str:
    """Scrub phones, emails, and potential Bearer keys before writing any log line."""
    out = PHONE_RE.sub("<PHONE>", text or "")
    out = EMAIL_RE.sub("<EMAIL>", out)
    out = re.sub(r"Bearer\s+[A-Za-z0-9._\-]+", "Bearer <REDACTED>", out, flags=re.IGNORECASE)
    return out
