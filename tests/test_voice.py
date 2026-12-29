from core.quality_gate import Answer
from ui.voice import LISTEN, SPEAK, speech_text


def test_answer_is_written_out_for_speech():
    answer = Answer("*Electronics* fell from Rs 35.2 L to Rs 1.5 Cr.", "South: ₹5,24,614", "What next?")
    text = speech_text(answer, "en")
    assert "35.2 lakh rupees" in text and "1.5 crore rupees" in text and "5,24,614 rupees" in text
    assert "*" not in text and "What next" not in text


def test_tamil_speech_uses_tamil_units():
    assert "35.2 லட்சம் ரூபாய்" in speech_text(Answer("விற்பனை Rs 35.2 L"), "ta")


def test_speech_languages():
    assert SPEAK["ta"] == LISTEN["ta"] == LISTEN["tl"] == "ta-IN" and SPEAK["en"] == LISTEN["en"] == "en-IN"


def test_currency_after_the_number_is_spoken_too():
    assert "25945472 rupees" in speech_text(Answer("South: 25945472 Rs"), "en")
