
"""Groq JSON intent classifier (PII-free) with safe deterministic fallback.

The LLM NEVER writes customer replies and NEVER receives phone numbers,
names, or addresses. It only returns structured JSON.
"""
from __future__ import annotations

import json
import logging
import re
import time
from typing import Any

import requests

from backend.config import Config

logger = logging.getLogger(__name__)

VALID_INTENTS = {
    "reattempt",
    "address_update",
    "pincode_correction",
    "prepaid",
    "rto",
    "confirm",
    "deny",
    "opt_out",
    "abuse",
    "refund_discount",
    "off_topic",
    "unclear",
}

VALID_LANGUAGES = {"en", "hi", "hinglish", "ta"}
VALID_SLOTS = {"morning", "afternoon", "evening"}

SYSTEM_PROMPT = (
    "You classify masked Indian delivery NDR customer messages into JSON only. "
    "Return a single JSON object with keys: "
    '"intent" (one of: reattempt, address_update, pincode_correction, prepaid, rto, confirm, deny, opt_out, abuse, refund_discount, off_topic, unclear), '
    '"language" (one of: en, hi, hinglish, ta), '
    '"day_offset" (integer 0-7 or null; today=0, tomorrow/kal=1, parso/day after tomorrow=2), '
    '"slot" (one of: morning, afternoon, evening, or null), '
    '"confirmed" (boolean). '
    'Rules: STOP is opt_out. Insults are abuse, NOT opt_out. '
    'Refund/discount requests are refund_discount. '
    'Sports/news/product recommendations are off_topic. '
    'Bare greetings are unclear. '
    'Requests for UPI, payment links, GPay, PhonePe, Paytm, '
    'or online payment are prepaid. '
    'Never include explanations, only valid JSON.'
)


def detect_language(text: str, default: str = "en") -> str:
    if re.search(r"[\u0B80-\u0BFF]", text):
        return "ta"

    if re.search(r"[\u0900-\u097F]", text):
        return "hi"

    hinglish_markers = (
        "haan", "nahi", "nhi", "kal", "parso", "subah", "dopahar",
        "shaam", "bhej", "bhejo", "karo", "kardo", "chahiye",
        "galat", "ghar", "ke paas", "maine", "wapas", "bech",
        "bekaar", "bekar", "pagal", "dimaag", "mat", "band",
        "bhejna", "batao", "accha", "kaun", "jeeta", "phir",
        "lunga", "sahi", "bhai", "bhaiya", "mera", "theek",
        "toh", "kya", "aaj", "pehle", "cash nahi", "link bhej",
        "online pay kar", "kar sakta",
    )

    lower = text.lower()

    if any(marker in lower for marker in hinglish_markers):
        return "hinglish"

    return default if default in VALID_LANGUAGES else "en"


def _parse_slot(text: str) -> str | None:
    lower = text.lower()

    lower = re.sub(
        r"\bgood\s+(?:morning|afternoon|evening)\b",
        "",
        lower,
    )

    if any(w in lower for w in ("morning", "subah", "सुबह", "காலை")):
        return "morning"

    if any(w in lower for w in ("afternoon", "dopahar", "दोपहर", "மதியம்")):
        return "afternoon"

    if any(w in lower for w in ("evening", "shaam", "शाम", "மாலை")):
        return "evening"

    return None


def _parse_day_offset(text: str) -> int | None:
    lower = text.lower()

    if any(w in lower for w in (
        "day after tomorrow", "parso", "परसों", "நாளை மறுநாள்"
    )):
        return 2

    if any(w in lower for w in ("tomorrow", "kal", "कल", "நாளை")):
        return 1

    if any(w in lower for w in ("today", "aaj", "आज", "இன்று")):
        return 0

    match = re.search(r"(?:in\s+)?(\d+)\s+days?", lower)

    if match:
        offset = int(match.group(1))
        return offset if 0 <= offset <= 7 else None

    if any(w in lower for w in (
        "next week", "agle hafte", "अगले हफ्ते", "அடுத்த வாரம்"
    )):
        return 7

    return None


def is_sunday_mention(text: str) -> bool:
    lower = text.lower()

    return any(w in lower for w in (
        "sunday", "ravivaar", "ravivar", "रविवार",
        "ஞாயிறு", "ஞாயிற்றுக்கிழமை",
    ))


def fallback_classify(
    text: str,
    default_lang: str = "en",
    awaiting_confirm: bool = False,
) -> dict[str, Any]:
    """Deterministic classifier used for safety and API fallback."""

    t = (text or "").strip()
    lower = t.lower()
    lang = detect_language(t, default_lang)

    def result(intent, day_offset=None, slot=None, confirmed=False):
        return {
            "intent": intent,
            "language": lang,
            "day_offset": day_offset,
            "slot": slot,
            "confirmed": confirmed,
        }

    # 1. Opt-out
    exact_opt_out = re.fullmatch(
        r"(?:stop|unsubscribe|opt\s*out|cancel\s*sms|dnd)[.!\s]*",
        lower,
    )

    phrase_opt_out = any(
        phrase in lower
        for phrase in (
            "stop bhejna band karo",
            "bhejna band karo",
            "message band karo",
            "sms band karo",
            "stop messaging",
            "stop sending",
        )
    )

    if exact_opt_out or phrase_opt_out:
        return result("opt_out")

    # 2. Abuse
    abuse_markers = (
        "useless", "idiots", "idiot", "stupid", "worst company",
        "go to hell", "stop wasting my time", "shut up", "scam",
        "fraud", "chor", "faltu", "pagal ho kya", "bekaar ho",
        "bekar ho", "dimaag mat khao", "बेकार हो", "परेशान मत करो",
        "பயனற்றவர்கள்", "தொல்லை செய்யாதீர்கள்",
    )

    if any(marker in lower for marker in abuse_markers):
        return result("abuse")

    # 3. Refund / discount
    refund_markers = (
        "discount", "refund", "cashback", "% off", "free delivery",
        "chhoot", "choot", "छूट", "रिफंड", "वापसी पैसे",
        "தள்ளுபடி", "பணம் திரும்ப",
    )

    if any(marker in lower for marker in refund_markers):
        return result("refund_discount")

    # 4. Off-topic
    off_topic_markers = (
        "cricket", "match", "score", "recommend a good phone",
        "good phone", "ek accha phone", "phone batao", "\u092e\u0948\u091a",
        "\u0915\u094d\u0930\u093f\u0915\u0947\u091f",
        "\u0bae\u0bc6\u0b9f\u0bcd\u0b9a\u0bcd",
        "\u0bae\u0bc7\u0b9f\u0bcd\u0b9a\u0bcd",
        "\u0b9c\u0bc6\u0baf\u0bbf\u0ba4\u0bcd\u0ba4\u0bbe\u0bb0\u0bcd",
        "\u0baa\u0bcb\u0ba9\u0bcd \u0baa\u0bb0\u0bbf\u0ba8\u0bcd\u0ba4\u0bc1\u0bb0\u0bc8",
        "weather", "movie", "joke", "who won",
    )

    if any(marker in lower for marker in off_topic_markers):
        return result("off_topic")

    # 5. Bare greetings
    if re.fullmatch(
        r"(?:hi|hello|hey|namaste|vanakkam|नमस्ते|வணக்கம்|"
        r"good\s+(?:morning|afternoon|evening)|[\s,!.])+",
        lower,
    ):
        return result("unclear")

    # 6. Confirmation / denial
    confirm_exact = (
        "yes", "yes, correct", "yes correct", "correct", "ok",
        "okay", "confirm", "confirmed", "haan", "haan sahi hai",
        "sahi hai", "ha sahi hai", "haan ji", "ji haan",
        "हाँ", "हाँ, सही है", "हाँ सही है", "सही है",
        "ஆம்", "ஆம், சரி", "சரி",
    )

    deny_exact = (
        "no", "nahi", "wrong", "galat", "नहीं", "गलत",
        "இல்லை", "தவறு",
    )

    cleaned_cmp = re.sub(r"[.!।]", "", lower).strip()

    if awaiting_confirm:
        if (
            cleaned_cmp in confirm_exact
            or cleaned_cmp.startswith((
                "yes,", "yes ", "haan ", "haan,", "हाँ,",
                "हाँ ", "ஆம்,", "ஆம் ",
            ))
        ):
            return result("confirm", confirmed=True)

        if cleaned_cmp in deny_exact:
            return result("deny")

    # 7. Prepaid / online payment
    prepaid_markers = (
        "pay online", "online pay", "upi", "payment link",
        "prepaid", "gpay", "phonepe", "paytm",
        "did not have cash", "no cash", "cash nahi",
        "online payment", "pay now", "i will pay",
        "send me a link", "send payment link",
        "ऑनलाइन भुगतान", "नकद नहीं",
        "ஆன்லைனில் செலுத்த", "பணம் இல்லை",
    )

    if any(marker in lower for marker in prepaid_markers):
        return result("prepaid")

    # 8. RTO / refusal / cancel
    rto_markers = (
        "never ordered", "didn't order", "did not order",
        "cancel it", "cancel karo", "cancel order",
        "cancel my order", "please cancel my order",
        "return it", "don't want", "do not want",
        "not ordered", "wapas le jao",
        "nahi chahiye", "maine order hi nahi kiya",

        # Hindi
        "\u0928\u0939\u0940\u0902 \u091a\u093e\u0939\u093f\u090f",
        "\u0935\u093e\u092a\u0938 \u0932\u0947 \u091c\u093e\u0913",
        "\u0930\u0926\u094d\u0926 \u0915\u0940\u091c\u093f\u090f",
        "\u0911\u0930\u094d\u0921\u0930 \u0930\u0926\u094d\u0926 \u0915\u0930\u0928\u093e \u0939\u0948",
        "\u0911\u0930\u094d\u0921\u0930 \u0930\u0926\u094d\u0926",

        # Tamil (preserve existing markers)
        "\u0b86\u0bb0\u0bcd\u0b9f\u0bb0\u0bcd \u0b9a\u0bc6\u0baf\u0bcd\u0baf\u0bb5\u0bbf\u0bb2\u0bcd\u0bb2\u0bc8",
        "\u0bb0\u0ba4\u0bcd\u0ba4\u0bc1 \u0b9a\u0bc6\u0baf\u0bcd\u0baf\u0bc1\u0b99\u0bcd\u0b95\u0bb3\u0bcd",
        "\u0bb5\u0bc7\u0ba3\u0bcd\u0b9f\u0bbe\u0bae\u0bcd",
        "\u0ba4\u0bbf\u0bb0\u0bc1\u0baa\u0bcd\u0baa\u0bbf \u0b85\u0ba9\u0bc1\u0baa\u0bcd\u0baa\u0bc1\u0b99\u0bcd\u0b95\u0bb3\u0bcd",
    )

    if any(marker in lower for marker in rto_markers):
        return result("rto")

    # 9. Address update
    addr_markers = (
        "address", "flat", "house", "plot", "apartment",
        "sector", "landmark", "pincode", "pin ",
        "ghar ka number", "पता", "पिनकोड", "முகவரி", "பின்கோடு",
    )

    if any(marker in lower for marker in addr_markers):
        return result("address_update")

    # 10. Pincode-only correction
    if re.search(r"(?<!\d)\d{5,6}(?!\d)", lower):
        return result("pincode_correction")

    # 11. Reattempt slot/day
    slot = _parse_slot(t)
    day_offset = _parse_day_offset(t)

    if slot is not None or day_offset is not None or is_sunday_mention(t):
        return result("reattempt", day_offset=day_offset, slot=slot)

    return result("unclear")


def classify_message(
    masked_text: str,
    raw_text_for_local: str,
    default_lang: str = "en",
    awaiting_confirm: bool = False,
    use_llm: bool = True,
) -> tuple[dict[str, Any], int, float]:
    """Return (classification_dict, total_tokens, cost_inr).

    Safety-critical and explicit confirmation intents stay local.
    Groq enhances other classifications when available.
    """

    local = fallback_classify(
        raw_text_for_local,
        default_lang=default_lang,
        awaiting_confirm=awaiting_confirm,
    )

    # Safety-critical classifications stay local.
    if local["intent"] in ("opt_out", "abuse", "refund_discount"):
        return local, 0, 0.0

    # Confirmation decisions must be deterministic.
    if awaiting_confirm and local["intent"] in ("confirm", "deny"):
        return local, 0, 0.0

    if not use_llm or not Config.GROQ_API_KEY:
        return local, 0, 0.0

    try:
        max_retries = 2
        resp = None

        for attempt in range(max_retries):
            resp = requests.post(
                "https://api.groq.com/openai/v1/chat/completions",
                headers={
                    "Authorization": f"Bearer {Config.GROQ_API_KEY}",
                    "Content-Type": "application/json",
                },
                json={
                    "model": Config.GROQ_MODEL,
                    "temperature": 0,
                    "response_format": {"type": "json_object"},
                    "max_completion_tokens": 1024,
                    "include_reasoning": False,
                    "reasoning_effort": "low",
                    "messages": [
                        {"role": "system", "content": SYSTEM_PROMPT},
                        {
                            "role": "user",
                            "content": json.dumps(
                                {
                                    "awaiting_confirm": awaiting_confirm,
                                    "default_language": default_lang,
                                    "message": masked_text,
                                },
                                ensure_ascii=False,
                            ),
                        },
                    ],
                },
                timeout=30,
            )

            if resp.status_code == 429 and attempt < max_retries - 1:
                logger.warning(
                    "Groq rate limit reached. Waiting 6 seconds before retry."
                )
                time.sleep(6)
                continue

            break

        if resp is None or resp.status_code != 200:
            if resp is not None:
                logger.warning(
                    "Groq API status=%d, response=%s",
                    resp.status_code,
                    resp.text[:1000],
                )
            return local, 0, 0.0

        data = resp.json()
        content = data["choices"][0]["message"].get("content")

        if not content or not content.strip():
            logger.warning("Groq returned empty response. Using fallback.")
            return local, 0, 0.0

        parsed = json.loads(content)

        usage = data.get("usage") or {}
        in_tok = int(usage.get("prompt_tokens", 0))
        out_tok = int(usage.get("completion_tokens", 0))

        cost_inr = (
            (in_tok / 1_000_000.0) * Config.GROQ_INPUT_COST_INR_PER_1M
            + (out_tok / 1_000_000.0) * Config.GROQ_OUTPUT_COST_INR_PER_1M
        )

        intent = parsed.get("intent", "unclear")

        # Never discard a clear local classification because Groq says unclear.
        if intent not in VALID_INTENTS or (
            intent == "unclear" and local["intent"] != "unclear"
        ):
            intent = local["intent"]

        lang = parsed.get("language", local["language"])
        if lang not in VALID_LANGUAGES:
            lang = local["language"]

        slot = parsed.get("slot")
        if slot not in VALID_SLOTS:
            slot = local["slot"]

        day_offset = parsed.get("day_offset")
        if (
            not isinstance(day_offset, int)
            or isinstance(day_offset, bool)
            or not 0 <= day_offset <= 7
        ):
            day_offset = local["day_offset"]

        confirmed = parsed.get("confirmed")
        if not isinstance(confirmed, bool):
            confirmed = local["confirmed"]

        # Use local confirmation value when Groq and local disagree.
        if awaiting_confirm:
            confirmed = local["confirmed"]

        return (
            {
                "intent": intent,
                "language": lang,
                "day_offset": day_offset,
                "slot": slot,
                "confirmed": confirmed,
            },
            in_tok + out_tok,
            cost_inr,
        )

    except (requests.RequestException, ValueError, KeyError, TypeError, IndexError) as exc:
        logger.warning(
            "Groq call failed (%s), using fallback",
            type(exc).__name__,
        )
        return local, 0, 0.0

    except Exception as exc:
        logger.exception("Unexpected classifier error: %s", type(exc).__name__)
        return local, 0, 0.0
