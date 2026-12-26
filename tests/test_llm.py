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
