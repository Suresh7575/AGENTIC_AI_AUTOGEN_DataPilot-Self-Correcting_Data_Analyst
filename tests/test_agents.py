import pytest
from autogen_ext.models.replay import ReplayChatCompletionClient
from scripts import BROKEN, GOOD, NO_LABELS, PLAN, SIMPLE

from agents.model_client import create_model_client
from agents.reviewer import is_specific, normalise_verdict
from config.settings import Settings
from core.workflow import Outcome, build_task, run_analysis

Q = "Which category had the biggest revenue drop in September vs August, and which region caused most of it?"


async def run(replies, dataset, tmp_path, mode="round_robin", question=Q, **kwargs):
    client = ReplayChatCompletionClient(replies)
    settings = Settings(api_key="test", team_mode=mode)
    items = [i async for i in run_analysis(question, dataset, settings, tmp_path / "out", model_client=client, **kwargs)]
    assert isinstance(items[-1], Outcome)
    return items[:-1], items[-1], client


@pytest.mark.parametrize("mode", ["round_robin", "selector"])
async def test_real_error_is_corrected_then_reviewed_then_approved(dataset, tmp_path, mode):
    replies = [PLAN, BROKEN, NO_LABELS, GOOD, "APPROVED"]
    if mode == "selector":  # here the model also answers "who speaks next?" after each run
        replies = [PLAN, BROKEN, "Coder", NO_LABELS, "Reviewer", GOOD, "Reviewer", "APPROVED"]
    steps, out, _ = await run(replies, dataset, tmp_path, mode)
    kinds = [(s.agent, s.status) for s in steps]
    assert kinds[:3] == [("Planner", "plan"), ("Coder", "code"), ("Executor", "error")]
    failed = next(s for s in steps if s.status == "error")
    assert failed.result.error_type == "KeyError" and "revenue" in failed.result.message
    # The checks refuse a chart with no axis labels without asking the model.
    feedback = [s for s in steps if s.agent == "Reviewer" and s.status == "feedback"][-1]
    assert "region_breakdown.png" in feedback.content and "axis" in feedback.content
    assert kinds[-1] == ("Reviewer", "approved") and out.approved
    # Expected values are worked out by hand in conftest.py.
    assert "Garden" in out.answer.headline and "$500" in out.answer.headline and "$150" in out.answer.headline
    assert "West" in out.answer.details and "71%" in out.answer.details
    assert {p.name for p in out.files} >= {"analysis.py", "category_trend.png", "region_breakdown.png", "sales_data.csv"}
    assert out.message_count <= 12


async def test_selector_lets_the_model_choose_the_next_speaker(dataset, tmp_path):
    steps, _, client = await run([PLAN, BROKEN, "Coder", GOOD, "Reviewer", "APPROVED"], dataset, tmp_path, "selector")
    asked = [c for c in client.create_calls if "who speaks next" in str(c["messages"][0].content)]
    assert len(asked) == 2  # only when there is a real choice
    assert [s.agent for s in steps] == ["Planner", "Coder", "Executor", "Coder", "Executor", "Reviewer"]


async def test_reviewer_cannot_approve_failed_code(dataset, tmp_path):
    steps, out, client = await run([PLAN, BROKEN, GOOD, "APPROVED"], dataset, tmp_path)
    first_review = next(s for s in steps if s.agent == "Reviewer")
    assert first_review.status == "feedback" and "KeyError" in first_review.content
    assert out.approved


@pytest.mark.parametrize("mode", ["round_robin", "selector"])
async def test_run_stops_at_twelve_messages(dataset, tmp_path, mode):
    again = ["Reviewer"] if mode == "selector" else []
    replies = [PLAN] + [GOOD, *again, "FEEDBACK:\n- MISSING: the region."] * 10
    steps, out, _ = await run(replies, dataset, tmp_path, mode)
    assert out.message_count == 12 and len(steps) == 11  # the question is the first message
    assert not out.approved and "Maximum number of messages" in out.stop_reason
    assert out.answer.headline  # the last working result is still available, marked unapproved


async def test_never_working_code_ends_without_an_answer(dataset, tmp_path):
    _, out, _ = await run([PLAN] + [BROKEN, "Coder"] * 6, dataset, tmp_path, "selector")
    assert not out.approved and out.answer is None and out.files == []


async def test_reply_without_code_is_treated_as_an_error(dataset, tmp_path):
    steps, out, _ = await run([PLAN, "Electronics probably won.", GOOD, "APPROVED"], dataset, tmp_path)
    assert next(s for s in steps if s.agent == "Executor").status == "error"
    assert out.approved


async def test_follow_up_carries_previous_question_and_answer(dataset, tmp_path):
    _, out, client = await run([PLAN, SIMPLE, "APPROVED"], dataset, tmp_path,
                               question="Which region contributed most to that category?",
                               history=[("Which category had the highest revenue?", "Garden led with $650.")])
    sent = "\n".join(str(m.content) for call in client.create_calls for m in call["messages"])
    assert "Garden led with $650." in sent and out.approved
    assert "West" in out.answer.headline and "$530" in out.answer.headline  # 300 + 100 + 50 + 80


@pytest.mark.parametrize("text,approved", [
    ("APPROVED", True), ("**APPROVED**\nAll good.", True), ("Verdict: APPROVED", True),
    ("FEEDBACK:\n- Cannot be APPROVED yet.", False), ("NOT APPROVED", False), ("This looks fine", False),
    ("APPROVED\nFEEDBACK:\n- add labels", False),
])
def test_verdict_is_read_strictly(text, approved):
    ok, content = normalise_verdict(text)
    assert ok is approved
    assert content.startswith("APPROVED" if approved else "FEEDBACK:")
    assert approved or "APPROVED" not in content


def test_task_lists_the_months_that_exist(dataset):
    assert "Months present: 2025-08, 2025-09" in build_task("q", dataset, "$", [])


BAD_BARS = '''```python
import matplotlib.pyplot as plt
fig, ax = plt.subplots()
ax.bar(["2025-08", "2025-09"], [1, 2, 3, 4])
```'''


async def test_common_chart_error_comes_with_a_hint(dataset, tmp_path):
    steps, _, _ = await run([PLAN, BAD_BARS, GOOD, "APPROVED"], dataset, tmp_path)
    error = next(s for s in steps if s.status == "error").content
    assert "shape mismatch" in error and "plot.bar" in error


NO_DISCOUNT = GOOD.replace(' * (1 - df["discount"].fillna(0))', "")


async def test_revenue_without_the_discount_cannot_be_approved(dataset, tmp_path):
    steps, out, _ = await run([PLAN, NO_DISCOUNT, GOOD, "APPROVED"], dataset, tmp_path)
    feedback = next(s for s in steps if s.status == "feedback")
    assert "ignores the discount" in feedback.content and out.approved
    assert "$500" in out.answer.headline  # not $600


async def test_reviewer_is_told_which_figures_are_already_confirmed(dataset, tmp_path):
    _, _, client = await run([PLAN, GOOD, "APPROVED"], dataset, tmp_path)
    review = str(client.create_calls[-1]["messages"][-1].content)
    assert "CONFIRMED BY DATAPILOT" in review
    assert "$500 is the correct figure for: 2025-08 / Garden" in review and "$250 is the correct figure for: drop" in review


async def test_vague_feedback_gets_a_second_look(dataset, tmp_path):
    steps, out, client = await run([PLAN, GOOD, "FEEDBACK:\n- Please verify the figures.", "APPROVED"], dataset, tmp_path)
    assert out.approved and out.message_count == 5 and "does not quote a line" in str(client.create_calls[-1])


async def test_the_reviewer_can_insist(dataset, tmp_path):
    vague = "FEEDBACK:\n- Please verify the figures."
    steps, out, _ = await run([PLAN, GOOD, vague, vague, GOOD, "APPROVED"], dataset, tmp_path)
    assert [s.status for s in steps if s.agent == "Reviewer"] == ["feedback", "approved"]


def test_specific_feedback_quotes_the_script():
    script = "total = df['a'].sum()\nprint(total)"
    assert is_specific("Use mean: `total = df['a'].sum()`", script) and is_specific("MISSING: the region", script)
    assert not is_specific("`total = df['b'].sum()` is wrong", script) and not is_specific("Please verify.", script)


def test_the_users_own_column_words_are_explained(dataset):
    text = build_task("q", dataset, "$", [])
    assert '"Dept" means category' in text and "only the column names listed above" in text


def test_only_openai_is_used(monkeypatch):
    monkeypatch.setenv("OPENAI_BASE_URL", "http://localhost:11434/v1")
    client = create_model_client(Settings(api_key="test"))
    assert str(client._client.base_url).startswith("https://api.openai.com/")
