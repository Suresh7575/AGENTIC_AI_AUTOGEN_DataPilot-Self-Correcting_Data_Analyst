import logging

import pytest
from scripts import GOOD, PLAN

from autogen_ext.models.replay import ReplayChatCompletionClient
from config.settings import Settings, load_settings
from core.data_validator import validate
from core.session_manager import Session
from core.workflow import Outcome, explain_error, run_analysis
from utils.logger import get_logger


@pytest.fixture
async def session(dataset, tmp_path):
    s = Session(dataset, validate(dataset), root=tmp_path)
    turn = s.start_turn("Which category fell most?")
    async for item in run_analysis(turn.question, dataset, Settings(api_key="t"), s.folder(turn),
                                   model_client=ReplayChatCompletionClient([PLAN, GOOD, "APPROVED"])):
        s.record(turn, item)
    return s


async def test_reviewer_approval_is_not_human_approval(session):
    turn = session.turns[-1]
    assert turn.outcome.approved and turn.status == "awaiting_human"
    assert not session.can_ask  # nothing moves on until the person decides


async def test_human_approval_goes_through_the_user_proxy(session):
    await session.decide(approve=True)
    turn = session.turns[-1]
    assert turn.status == "approved" and turn.steps[-1].agent == "UserProxy"
    assert session.can_ask and session.history()[0][0] == "Which category fell most?"


async def test_conversation_and_decision_are_saved(session):
    path = session.folder(session.turns[-1]) / "conversation.md"
    assert "## Executor: success" in path.read_text(encoding="utf-8")
    await session.decide(approve=True)
    assert "Approved by the user." in path.read_text(encoding="utf-8")


async def test_human_rejection_keeps_the_reason_for_the_retry(session):
    await session.decide(approve=False, comment="Use only the East region")
    assert session.turns[-1].status == "rejected"
    assert "Use only the East region" in session.history()[0][1]


async def test_no_decision_is_possible_without_a_pending_answer(session):
    await session.decide(approve=True)
    with pytest.raises(ValueError):
        await session.decide(approve=True)


async def test_follow_up_uses_same_dataset_and_session(session):
    first = session.turns[-1]
    await session.decide(approve=True)
    second = session.start_turn("And which region?")
    assert session.folder(first).parent == session.folder(second).parent
    assert len(session.turns) == 2 and session.dataset.filename == "store_orders.csv"


def test_env_file_wins_over_machine_variable(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "old-machine-key")
    (tmp_path / ".env").write_text("OPENAI_API_KEY=from-file\nOPENAI_MODEL=some-model\n")
    s = load_settings(tmp_path / ".env")
    assert (s.api_key, s.model) == ("from-file", "some-model")
    assert "from-file" not in repr(s)


@pytest.mark.parametrize("key", ["", "your_openai_api_key"])
def test_missing_or_placeholder_key_is_a_problem(tmp_path, monkeypatch, key):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    (tmp_path / ".env").write_text(f"OPENAI_API_KEY={key}\n")
    assert load_settings(tmp_path / ".env").problems()


def test_errors_and_logs_never_show_the_key(caplog):
    text = explain_error(RuntimeError("Error code: 401 invalid_api_key: Incorrect API key provided: sk-abc123456789"))
    assert "sk-abc" not in text and "key" in text.lower()
    log = get_logger()
    log.propagate = True
    with caplog.at_level(logging.ERROR):
        log.error("failed with %s", "sk-abc123456789")
    assert "sk-abc123456789" not in caplog.text
