"""The progress track may only show what really happened."""

from core.quality_gate import Answer
from core.session_manager import Turn
from core.workflow import Outcome, Step
from ui.progress import stages


def turn(*statuses, status="running", outcome=None):
    agent = {"plan": "Planner", "code": "Coder", "fix": "Coder", "success": "Executor", "error": "Executor",
             "feedback": "Reviewer", "approved": "Reviewer", "human": "UserProxy"}
    return Turn(1, "q", status, [Step(agent[s], s, "") for s in statuses], outcome)


def states(t):
    return {s.key: s.state for s in stages(t)}


def test_start_of_a_run():
    s = states(turn())
    assert s["understand"] == "active" and set(list(s.values())[1:]) == {"waiting"}


def test_error_is_shown_as_a_problem_being_corrected():
    s = states(turn("plan", "code", "error"))
    assert (s["generate"], s["validate"], s["correct"], s["present"]) == ("done", "problem", "active", "waiting")


def test_code_that_ran_is_not_yet_validated():
    assert states(turn("plan", "code", "success"))["validate"] == "active"


def test_approval_without_errors_says_no_correction_was_needed():
    done = Outcome(True, "", 5, answer=Answer("x"))
    s = states(turn("plan", "code", "success", "approved", "human", status="approved", outcome=done))
    assert (s["validate"], s["correct"], s["present"]) == ("done", "skipped", "done")


def test_corrections_are_counted():
    done = Outcome(True, "", 9, answer=Answer("x"))
    t = turn("plan", "code", "error", "fix", "success", "feedback", "fix", "success", "approved", status="awaiting_human", outcome=done)
    assert next(s for s in stages(t) if s.key == "correct").count == 2


def test_unapproved_result_is_never_shown_as_validated():
    out = Outcome(False, "limit", 12, answer=Answer("x"))
    s = states(turn("plan", "code", "success", "feedback", status="awaiting_human", outcome=out))
    assert s["validate"] == "problem" and s["correct"] == "problem" and s["present"] == "done"


def test_failed_run():
    s = states(turn("plan", "code", "error", "fix", "error", status="failed", outcome=Outcome(False, "limit", 12)))
    assert s["validate"] == "problem" and s["correct"] == "problem" and s["present"] == "problem"
    assert states(turn(status="failed"))["understand"] == "problem"
