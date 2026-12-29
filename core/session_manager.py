"""Keeps the dataset, the questions and the user's decisions together for one session."""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from pathlib import Path

from agents.user_proxy import relay_decision
from config.settings import ROOT
from core.data_loader import Dataset
from core.data_validator import QualityReport
from core.quality_gate import Answer
from core.workflow import Outcome, Step
from utils.report import REPORT_FILE, build_pdf

OUTPUTS = ROOT / "outputs"


@dataclass
class Turn:
    number: int
    question: str
    status: str = "running"  # then awaiting_human, approved, rejected or failed
    steps: list[Step] = field(default_factory=list)
    outcome: Outcome | None = None
    comment: str = ""
    error: str = ""
    language: str = "en"
    shown: str = ""                 # the question as the person wrote it, when it was not English
    local: Answer | None = None     # the checked answer in the chosen language


@dataclass
class Session:
    dataset: Dataset
    report: QualityReport
    root: Path = field(default_factory=lambda: OUTPUTS)
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:10])
    turns: list[Turn] = field(default_factory=list)

    @property
    def pending(self) -> Turn | None:
        return self.turns[-1] if self.turns and self.turns[-1].status == "awaiting_human" else None

    @property
    def can_ask(self) -> bool:
        return self.report.can_analyse and self.pending is None

    def folder(self, turn: Turn) -> Path:
        return self.root / self.id / f"question_{turn.number}"

    def start_turn(self, question: str) -> Turn:
        turn = Turn(len(self.turns) + 1, question)
        self.turns.append(turn)
        return turn

    def record(self, turn: Turn, item: Step | Outcome) -> None:
        if isinstance(item, Step):
            turn.steps.append(item)
        else:
            turn.outcome = item
            turn.status = "awaiting_human" if item.answer else "failed"
            self._save_conversation(turn)
            self._save_report(turn)

    async def decide(self, approve: bool, comment: str = "") -> None:
        """Record the person's decision. Only the UI's buttons call this."""
        turn = self.pending
        if turn is None:
            raise ValueError("There is no answer waiting for a decision.")
        message = await relay_decision(turn.outcome.answer.headline, approve, comment)
        turn.steps.append(Step("UserProxy", "human", message))
        turn.status, turn.comment = ("approved" if approve else "rejected"), comment.strip()
        self._save_conversation(turn)
        self._save_report(turn)

    def _save_conversation(self, turn: Turn) -> None:
        """Keep a readable record next to the result, including runs that failed."""
        parts = [f"# {turn.question}", f"Data: {self.dataset.filename}. Status: {turn.status}. {turn.outcome.stop_reason}"]
        if turn.shown and turn.shown != turn.question:
            parts.append(f"Asked as: {turn.shown}")
        parts += [f"## {s.agent}: {s.status}\n\n{s.content}" for s in turn.steps]
        folder = self.folder(turn)
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "conversation.md").write_text("\n\n".join(parts) + "\n", encoding="utf-8")

    def _save_report(self, turn: Turn) -> None:
        """The PDF is written again after the person decides, so it always shows the current status."""
        outcome = turn.outcome
        if outcome is None or outcome.answer is None:
            return
        checked = "Checked by the Reviewer" if outcome.approved else "NOT fully checked by the Reviewer"
        decision = {"approved": "approved by the user", "rejected": "rejected by the user"}.get(
            turn.status, "waiting for the user's approval")
        path = self.folder(turn) / REPORT_FILE
        path.write_bytes(build_pdf(turn.question, outcome.answer.headline, outcome.answer.details, outcome.answer.next_question,
                                   [p.read_bytes() for p in outcome.files if p.suffix == ".png"],
                                   f"{self.dataset.filename}, {len(self.dataset.df):,} rows", f"{checked}, {decision}."))
        if path not in outcome.files:
            outcome.files.insert(0, path)

    def history(self) -> list[tuple[str, str]]:
        """Earlier questions with their answers, so follow-ups can refer to them."""
        past = []
        for turn in self.turns:
            if turn.outcome is None or turn.outcome.answer is None or turn.status not in ("approved", "rejected"):
                continue
            answer = f"{turn.outcome.answer.headline} {turn.outcome.answer.details}".strip()
            if turn.status == "rejected":
                answer = f"[The user rejected this answer. Reason: {turn.comment or 'not given'}] {answer}"
            past.append((turn.question, answer))
        return past
