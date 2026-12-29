"""Reviewer: approves the result or sends it back to the Coder."""

from __future__ import annotations

import re
from collections.abc import AsyncGenerator, Callable, Sequence

from autogen_agentchat.agents import AssistantAgent
from autogen_agentchat.base import Response
from autogen_agentchat.messages import BaseAgentEvent, BaseChatMessage, TextMessage
from autogen_core import CancellationToken
from autogen_core.models import ChatCompletionClient

from agents.executor import SUCCESS

PROMPT = """You are the Reviewer, responsible for data quality.
Review the latest Coder script and the latest Executor output. Check that:
- the output answers the question that was asked, for the right periods
- the numbers agree with the reference figures below. "Rs 35.2 L" means 35.2 lakh (3,520,000), "Cr" is crore
  (10,000,000) and "M" is million; rounding differences are fine
- revenue is units * unit_price * (1 - discount), and percentages are correct
- printed numbers come from variables, not typed into the script
- the explanation matches the numbers, and charts have a title, axis labels and units

Reference figures, calculated separately from the same file:
REFERENCE

Reply in one of two ways, in at most 100 words:
APPROVED
or
FEEDBACK:
- the problem, the faulty line copied exactly from the script between backticks, and the corrected line
- or, if part of the question is not answered: MISSING: that part

Approve when the answer is correct. Do not ask for style changes or extra analysis, and do not ask the Coder to
"verify" or "ensure" something: give feedback only for a definite mistake that you can name.
You see only the titles and labels of a chart, not the plotted values, so never comment on the values in a chart.
Figures listed under CONFIRMED BY DATAPILOT were compared by a program and are correct. Never dispute them.
Only reject a number when the reference lists that exact figure and it differs. Never estimate an expected
value yourself: if a figure is not listed, check the formula and filters in the script instead."""

SECOND_LOOK = """Your feedback does not quote a line that is in the script, so the Coder cannot act on it.
The automatic checks found no problem. Look again at the script and the output:
- If you can name a definite mistake, reply FEEDBACK: with the faulty line copied exactly between backticks and the corrected line.
- If part of the question is not answered, reply FEEDBACK: MISSING: that part.
- Otherwise reply APPROVED."""

_APPROVED_LINE = re.compile(r"^\W*(?i:(?:final\s+)?(?:verdict|status|decision)\W+)?APPROVED\b")


def normalise_verdict(text: str) -> tuple[bool, str]:
    """Read the verdict strictly: anything that is not a clear approval is feedback.

    The word APPROVED ends the team run, so it is kept out of feedback messages.
    """
    text = text.strip()
    if _APPROVED_LINE.match(text) and "FEEDBACK" not in text.upper():
        rest = _APPROVED_LINE.sub("", text, count=1).strip(" *:.\n")
        return True, f"APPROVED\n{rest}".strip()
    body = re.sub(r"^\W*FEEDBACK\W*?:?\**\s*", "", text, flags=re.I)
    return False, "FEEDBACK:\n" + body.replace("APPROVED", "approved")


def is_specific(feedback: str, script: str) -> bool:
    """Feedback the Coder can act on quotes a real line of the script, or names a missing part of the answer."""
    if "MISSING:" in feedback:
        return True
    code = re.sub(r"\s+", "", script)
    quotes = (re.sub(r"\s+", "", q) for q in re.findall(r"`+(?:python\n)?([^`]+)`+", feedback))
    return any(len(q) >= 12 and q in code for q in quotes)


class ReviewerAgent(AssistantAgent):
    """An AssistantAgent whose approval also has to pass the automatic checks."""

    def __init__(self, model_client: ChatCompletionClient, reference: str, find_problems: Callable[[], list[str]],
                 confirm: Callable[[], str] = lambda: ""):
        super().__init__("Reviewer", model_client, description="Approves the result or gives feedback.",
                         system_message=PROMPT.replace("REFERENCE", reference))
        self._find_problems = find_problems
        self._confirm = confirm

    async def on_messages_stream(
        self, messages: Sequence[BaseChatMessage], cancellation_token: CancellationToken
    ) -> AsyncGenerator[BaseAgentEvent | BaseChatMessage | Response, None]:
        execution = next((m.to_text() for m in reversed(messages) if m.source == "Executor"), "")
        problems = []
        if not execution.startswith(SUCCESS):
            error = execution[execution.find("ERROR:"):] if "ERROR:" in execution else execution
            problems = ["The script did not run. Correct this and send the whole script again.", error[:600]]
        elif found := self._find_problems():
            problems = found
        if problems:
            # The mistake is already certain, so no model call is needed, and it cannot be overruled.
            for message in messages:
                await self.model_context.add_message(message.to_model_message())
            yield self._reply("FEEDBACK:\n" + "\n".join(f"- {p}" for p in problems))
            return
        if confirmed := self._confirm():
            # Comparing "35.2 L" with "3,519,446" is arithmetic, so a program does it, not the model.
            messages = [*messages, TextMessage(content=f"CONFIRMED BY DATAPILOT:\n{confirmed}", source="DataPilot")]
        script = next((m.to_text() for m in reversed(messages) if m.source == "Coder"), "")
        approved, content, response = await self._ask(messages, cancellation_token)
        if not approved and not is_specific(content, script):
            again = TextMessage(content=SECOND_LOOK, source="DataPilot")
            approved, content, response = await self._ask([again], cancellation_token)
        yield self._reply(content, response)

    async def _ask(self, messages: Sequence[BaseChatMessage], token: CancellationToken) -> tuple[bool, str, Response]:
        async for item in super().on_messages_stream(messages, token):
            if isinstance(item, Response):
                return *normalise_verdict(item.chat_message.to_text()), item
        raise RuntimeError("The Reviewer gave no reply.")

    def _reply(self, content: str, original: Response | None = None) -> Response:
        usage = original.chat_message.models_usage if original else None
        return Response(chat_message=TextMessage(content=content, source=self.name, models_usage=usage))
