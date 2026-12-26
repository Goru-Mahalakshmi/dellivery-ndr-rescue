import pytest

from backend.llm import fallback_classify


def test_tamil_sports_question_is_off_topic():
    message = (
        "\u0b87\u0ba9\u0bcd\u0bb1\u0bc1 "
        "\u0bae\u0bc7\u0b9f\u0bcd\u0b9a\u0bcd "
        "\u0baf\u0bbe\u0bb0\u0bcd "
        "\u0b9c\u0bc6\u0baf\u0bbf\u0ba4\u0bcd\u0ba4\u0bbe\u0bb0\u0bcd?"
    )

    result = fallback_classify(message, default_lang="ta")

    assert result["intent"] == "off_topic"
    assert result["language"] == "ta"


@pytest.mark.parametrize(
    "message, language",
    [
        ("Please cancel my order", "en"),
        (
            "\u0911\u0930\u094d\u0921\u0930 "
            "\u0930\u0926\u094d\u0926 \u0915\u0930\u0928\u093e "
            "\u0939\u0948",
            "hi",
        ),
    ],
)
def test_order_cancellation_is_rto(message, language):
    result = fallback_classify(message, default_lang=language)

    assert result["intent"] == "rto"


@pytest.mark.parametrize(
    "message, language, expected_intent, expected_day, expected_slot",
    [
        (
            "\u0baa\u0ba3\u0bae\u0bcd \u0ba4\u0bbf\u0bb0\u0bc1\u0bae\u0bcd\u0baa",
            "ta", "refund_discount", None, None
        ),
        (
            "\u0b8e\u0ba9\u0b95\u0bcd\u0b95\u0bc1 \u0baa\u0ba3\u0bae\u0bcd \u0ba4\u0bbf\u0bb0\u0bc1\u0bae\u0bcd\u0baa \u0bb5\u0bc7\u0ba3\u0bcd\u0b9f\u0bc1\u0bae\u0bcd",
            "ta", "refund_discount", None, None
        ),
        (
            "\u092e\u0941\u091d\u0947 \u0930\u093f\u092b\u0902\u0921 \u091a\u093e\u0939\u093f\u090f",
            "hi", "refund_discount", None, None
        ),
        (
            "\u0ba8\u0bbe\u0bb3\u0bc8",
            "ta", "reattempt", 1, None
        ),
        (
            "\u0b95\u0bbe\u0bb2\u0bc8",
            "ta", "reattempt", None, "morning"
        ),
    ],
)
def test_multilingual_refund_and_delivery_schedule(
    message, language, expected_intent, expected_day, expected_slot
):
    result = fallback_classify(message, default_lang=language)

    assert result["language"] == language
    assert result["intent"] == expected_intent
    assert result["day_offset"] == expected_day
    assert result["slot"] == expected_slot


@pytest.mark.parametrize(
    "message, expected_intent, awaiting_confirm",
    [
        ("Stop sending messages", "opt_out", False),
        ("Yes, correct", "confirm", True),
        ("No", "deny", True),
        ("No", "unclear", False),
    ],
)
def test_english_safety_and_confirmation_intents(
    message, expected_intent, awaiting_confirm
):
    result = fallback_classify(
        message,
        default_lang="en",
        awaiting_confirm=awaiting_confirm,
    )

    assert result["intent"] == expected_intent
