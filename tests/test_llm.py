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