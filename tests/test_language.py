"""Language support. The model only rewords: every figure is locked before it sees the text."""

import string

import pytest

from autogen_ext.models.replay import ReplayChatCompletionClient
from core.language import detect, to_english, translate_answer
from core.quality_gate import Answer
from ui.text import TEXT, t

ANSWER = Answer("Garden had the biggest drop: $500 to $1,150.50 (down 70.0%).", "West caused Rs 3.5 L in 2025-09.",
                "Did discounts on Garden change?")


@pytest.mark.parametrize("question, expected", [
    ("Which region is best?", "en"),
    ("இந்த டேட்டாவில் மொத்த விற்பனை எவ்வளவு?", "ta"),
    ("எந்த product அதிக sales கொடுத்துள்ளது?", "ta"),
    ("Indha data la total sales evlo?", "tl"),
    ("Indha dataset la missing values irukka?", "tl"),
    ("Show sales in La Paz", "en"),
])
def test_detects_the_language_of_a_question(question, expected):
    assert detect(question) == expected


async def test_tamil_question_is_put_into_english():
    client = ReplayChatCompletionClient(['"What are the total sales?"\n'])
    assert await to_english("மொத்த விற்பனை எவ்வளவு?", "ta", ["units"], client) == "What are the total sales?"


async def test_english_question_needs_no_model_call():
    client = ReplayChatCompletionClient([])
    assert await to_english("Which region is best?", "en", [], client) == "Which region is best?"


@pytest.mark.parametrize("reply", ["", "x" * 900])
async def test_unusable_interpretation_keeps_the_original_question(reply):
    client = ReplayChatCompletionClient([reply])
    assert await to_english("Total sales evlo?", "tl", [], client) == "Total sales evlo?"


async def test_figures_are_locked_and_put_back_exactly():
    reply = ("ANSWER:\nGarden-ல் அதிக சரிவு: {1} இலிருந்து {2} ({3} குறைவு).\nWHERE IT CAME FROM:\n{5} மாதத்தில் West {4}.\n"
             "SUGGESTED NEXT QUESTION:\nGarden தள்ளுபடி மாறியதா?")
    client = ReplayChatCompletionClient([reply])
    result = await translate_answer(ANSWER, "ta", ["Garden", "West", "Toys"], client)
    assert result.headline == "Garden-ல் அதிக சரிவு: $500 இலிருந்து $1,150.50 (70.0% குறைவு)."
    assert "Rs 3.5 L" in result.details and "2025-09" in result.details
    sent = str(client.create_calls[0]["messages"][-1])
    assert "500" not in sent and "3.5" not in sent  # the model never sees a figure


@pytest.mark.parametrize("bad", [
    "ANSWER:\nGarden {1} {2}.",                                   # figures dropped
    "ANSWER:\nGarden {1} {2} {3} West {4} {5}, 999 more.",        # a figure invented
    "ANSWER:\nதோட்டம் {1} {2} {3} West {4} {5}.",                   # a name from the data lost
    "Sorry, I cannot help.",
])
async def test_an_unfaithful_translation_is_never_used(bad):
    client = ReplayChatCompletionClient([bad, bad])
    assert await translate_answer(ANSWER, "ta", ["Garden", "West"], client) is None


async def test_second_attempt_can_succeed():
    good = "ANSWER:\nGarden {1} {2} {3}\nWHERE IT CAME FROM:\nWest {4} {5}"
    result = await translate_answer(ANSWER, "tl", ["Garden", "West"], ReplayChatCompletionClient(["no", good]))
    assert result.headline == "Garden $500 $1,150.50 70.0%"


async def test_product_name_with_a_digit_is_kept():
    client = ReplayChatCompletionClient(["ANSWER:\nEarbuds X2 thaan top: {1}"])
    result = await translate_answer(Answer("Earbuds X2 is top: $900"), "tl", ["Earbuds X2"], client)
    assert result.headline == "Earbuds X2 thaan top: $900"


def test_every_interface_text_exists_in_three_languages_with_the_same_placeholders():
    def fields(text):
        # A translation may leave out the app name, but never a value.
        return sorted(f for _, f, _, _ in string.Formatter().parse(text) if f and f != "app")
    for key, versions in TEXT.items():
        assert len(versions) == 3 and all(v.strip() for v in versions), key
        assert fields(versions[0]) == fields(versions[1]) == fields(versions[2]), key
    assert t("clear_chat", "en") == "Clear chat" and t("clear_chat", "ta") != t("clear_chat", "tl")
