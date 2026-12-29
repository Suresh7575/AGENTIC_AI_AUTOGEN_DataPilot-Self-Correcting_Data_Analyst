"""Turns the recorded agent messages into six plain stages. Nothing is shown that did not happen."""

from __future__ import annotations

from dataclasses import dataclass

from core.session_manager import Turn


@dataclass
class Stage:
    key: str
    state: str  # waiting, active, done, problem or skipped
    count: int = 0


def stages(turn: Turn) -> list[Stage]:
    steps = [s for s in turn.steps if s.agent != "UserProxy"]
    running = turn.status == "running"
    last = steps[-1].status if steps else ""
    planned = any(s.status == "plan" for s in steps)
    coded = any(s.agent == "Coder" for s in steps)
    fixes = sum(s.status == "fix" for s in steps)
    answered = bool(turn.outcome and turn.outcome.answer)

    def reached(done: bool, active: bool) -> str:
        if done:
            return "done"
        return "waiting" if not active else "active" if running else "problem"

    if last == "approved":
        validate, correct = "done", "done" if fixes else "skipped"
    elif last in ("error", "feedback"):
        validate, correct = "problem", "active" if running else "problem"
    else:  # not checked yet, or stopped before a verdict
        validate = reached(False, coded)
        correct = "done" if fixes else "waiting"
    present = "done" if answered else reached(False, last == "approved" or not running)
    return [
        Stage("understand", reached(planned, True)),
        Stage("inspect", "done" if planned else "waiting"),  # the plan is written from the inspected columns
        Stage("generate", reached(coded, planned)),
        Stage("validate", validate),
        Stage("correct", correct, fixes),
        Stage("present", present),
    ]
