"""The whole journey through the real Streamlit script: upload, ask, correct, decide, follow up."""

from pathlib import Path
from unittest.mock import patch

import pytest
from scripts import BROKEN, GOOD, NO_LABELS, PLAN, SIMPLE
from streamlit.testing.v1 import AppTest

from autogen_ext.models.replay import ReplayChatCompletionClient
from config.settings import Settings

APP = str(Path(__file__).resolve().parent.parent / "app.py")


@pytest.fixture
def app(monkeypatch, tmp_path):
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    monkeypatch.setattr("core.session_manager.OUTPUTS", tmp_path)
    return AppTest.from_file(APP, default_timeout=60).run()


def texts(at) -> str:
    return "\n".join(str(e.value) for kind in ("html", "markdown", "caption", "subheader", "info", "warning", "error", "success")
                     for e in at.get(kind)).replace("\\", "")


def html(at) -> str:
    return "\n".join(str(e.value) for e in at.get("html"))


def ask(at, question, replies):
    client = ReplayChatCompletionClient(replies)
    with patch("core.workflow.create_model_client", return_value=client):
        at.chat_input[0].set_value(question).run()
    assert not at.exception
    return at


def button(at, label):
    return next(b for b in at.button if b.label == label)


def test_first_screen_asks_for_a_file(app):
    assert not app.exception
    page = html(app)
    assert "AskMySales" in page and "Ask your sales anything" in page and "You are here" in page and "Your Data. Your Language. Smarter Decisions." in page
    assert not app.chat_input and not app.metric


def test_invalid_upload_shows_a_clear_error(app):
    app.file_uploader[0].upload("bad.csv", b"").run()
    assert not app.exception and "empty" in app.error[0].value


def test_unsupported_file_type_names_the_supported_format(app):
    app.file_uploader[0].upload("sales.pdf", b"PK").run()
    assert not app.exception and "CSV" in app.error[0].value
    assert not app.metric


def test_damaged_excel_file_is_explained(app):
    app.file_uploader[0].upload("sales.xlsx", b"PK").run()
    assert not app.exception and "could not be opened" in app.error[0].value and not app.metric


def test_excel_sheets_can_be_combined_or_chosen(app, workbook):
    app.file_uploader[0].upload("sales.xlsx", workbook).run()
    assert not app.exception and "8 rows" in texts(app)  # both months together
    ask(app, "Which region is best?", [PLAN, SIMPLE, "APPROVED"])
    assert "West contributed most: $530" in texts(app)
    app.selectbox[0].set_value("Aug").run()
    assert not app.exception and "4 rows" in texts(app) and "contributed most" not in texts(app)


def test_upload_shows_dataset_information(app, store_csv):
    app.file_uploader[0].upload("store_orders.csv", store_csv).run()
    assert not app.exception
    assert "store_orders.csv" in texts(app)
    assert "8 rows" in texts(app)
    assert [m.label for m in app.metric] == ["Total sales", "Best category", "Best region", "Best month"]
    assert "Txn Date" in str(app.dataframe[1].value)


def test_full_journey_with_correction_approval_and_follow_up(app, store_csv):
    app.file_uploader[0].upload("store_orders.csv", store_csv).run()
    ask(app, "Which category fell most in September?", [PLAN, BROKEN, NO_LABELS, GOOD, "APPROVED"])
    labels = " ".join(s.label for s in app.status)
    assert "KeyError" in labels and "Reviewer" in labels and "Planner" in labels
    page = texts(app)
    assert "Garden had the biggest drop: $500 to $150" in page
    assert {b.label for b in app.get("download_button")} >= {"Download your report", "analysis.py", "category_trend.png", "region_breakdown.png"}
    assert app.chat_input[0].disabled  # waiting for the person

    button(app, "Approve answer").click().run()
    assert not app.exception and "Approved by you" in texts(app)
    assert not app.chat_input[0].disabled

    ask(app, "Which region contributed most to that?", [PLAN, SIMPLE, "APPROVED"])
    page = texts(app)
    assert "Garden had the biggest drop" in page and "West contributed most: $530" in page


def test_rejection_offers_a_retry_with_the_comment(app, store_csv):
    app.file_uploader[0].upload("store_orders.csv", store_csv).run()
    ask(app, "Which region is best?", [PLAN, SIMPLE, "APPROVED"])
    app.text_input[0].set_value("Only August")
    button(app, "Reject").click().run()
    assert "Rejected by you" in texts(app)
    client = ReplayChatCompletionClient([PLAN, SIMPLE, "APPROVED"])
    with patch("core.workflow.create_model_client", return_value=client):
        button(app, "Analyse again with my comment").click().run()
    assert not app.exception
    assert "Only August" in str(client.create_calls[0])


def test_model_failure_is_explained(app, store_csv):
    app.file_uploader[0].upload("store_orders.csv", store_csv).run()
    with patch("core.workflow.create_model_client", side_effect=RuntimeError("401 invalid_api_key sk-abc123456789")):
        app.chat_input[0].set_value("Which region is best?").run()
    assert not app.exception
    assert "API key" in texts(app) and "sk-abc" not in texts(app)


def test_clear_chat_clears_the_conversation(app, store_csv):
    app.file_uploader[0].upload("store_orders.csv", store_csv).run()
    ask(app, "Which region is best?", [PLAN, SIMPLE, "APPROVED"])
    button(app, "Clear chat").click().run()
    assert "contributed most" not in texts(app) and "store_orders.csv" in texts(app)


def test_missing_key_blocks_questions(monkeypatch, store_csv):
    monkeypatch.setattr("config.settings.load_settings", Settings)
    at = AppTest.from_file(APP, default_timeout=60).run()
    at.file_uploader[0].upload("store_orders.csv", store_csv).run()
    assert not at.exception
    assert "OPENAI_API_KEY" in texts(at) and at.chat_input[0].disabled


def test_figures_the_coder_claims_without_running_code_are_not_shown(app, store_csv):
    app.file_uploader[0].upload("store_orders.csv", store_csv).run()
    ask(app, "Which region is best?", [PLAN, "ANSWER: North earned Rs 8750000.\n" + SIMPLE, "APPROVED"])
    assert "8750000" not in texts(app) and "contributed most: $530" in texts(app)


TAMIL = "ANSWER:\nWest அதிகம் பங்களித்தது: {1}."


def ask_in(at, question, language_replies, agent_replies):
    """Asks with separate scripted models for the language layer and for the agents."""
    agents = ReplayChatCompletionClient(agent_replies)
    helpers = [ReplayChatCompletionClient(r) for r in language_replies]
    with patch("core.workflow.create_model_client", return_value=agents), \
            patch("core.language.create_model_client", side_effect=helpers):
        question(at)
    assert not at.exception
    return agents


def test_tamil_question_gets_a_tamil_answer_with_the_checked_figure(app, store_csv):
    app.file_uploader[0].upload("store_orders.csv", store_csv).run()
    app.segmented_control[0].set_value("ta").run()
    agents = ask_in(app, lambda at: at.chat_input[0].set_value("எந்த region அதிகம் விற்றது?").run(),
                    [["Which region sold the most?"], [TAMIL]], [PLAN, SIMPLE, "APPROVED"])
    assert "QUESTION: Which region sold the most?" in str(agents.create_calls[0])
    page = texts(app)
    assert "West அதிகம் பங்களித்தது: $530." in page
    assert "எந்த region அதிகம் விற்றது?" in page and "Which region sold the most?" in page
    assert "West contributed most: $530" in page  # the checked English original stays available
    button(app, "பதிலை ஏற்கிறேன்").click().run()
    assert not app.exception and "நீங்கள் ஏற்றுக்கொண்டீர்கள்" in texts(app)


def test_unfaithful_translation_falls_back_to_the_checked_answer(app, store_csv):
    app.file_uploader[0].upload("store_orders.csv", store_csv).run()
    app.segmented_control[0].set_value("tl").run()
    ask_in(app, lambda at: at.chat_input[0].set_value("Endha region top?").run(),
           [["Which region is best?"], ["ANSWER:\nWest $999", "ANSWER:\nWest $999"]], [PLAN, SIMPLE, "APPROVED"])
    page = texts(app)
    assert "999" not in page and "West contributed most: $530" in page and "Nambagamaana translation varala" in page


def test_suggested_question_reaches_the_agents_in_english(app, store_csv):
    app.file_uploader[0].upload("store_orders.csv", store_csv).run()
    app.segmented_control[0].set_value("ta").run()
    agents = ask_in(app, lambda at: button(at, "சிறப்பாக விற்கும் வகைகளைக் காட்டுங்கள்.").click().run(),
                    [[TAMIL]], [PLAN, SIMPLE, "APPROVED"])  # only one language call: no interpretation needed
    assert "QUESTION: Show the top-performing categories." in str(agents.create_calls[0])


def test_language_can_change_without_losing_the_conversation(app, store_csv):
    app.file_uploader[0].upload("store_orders.csv", store_csv).run()
    ask(app, "Which region is best?", [PLAN, SIMPLE, "APPROVED"])
    app.segmented_control[0].set_value("tl").run()
    assert not app.exception and "West contributed most: $530" in texts(app)


def test_progress_track_shows_the_real_correction(app, store_csv):
    app.file_uploader[0].upload("store_orders.csv", store_csv).run()
    ask(app, "Which category fell most?", [PLAN, BROKEN, GOOD, "APPROVED"])
    assert "Corrections: 1" in html(app)
    button(app, "Approve answer").click().run()
    ask(app, "Which region is best?", [PLAN, SIMPLE, "APPROVED"])
    assert "Not needed" in html(app)
