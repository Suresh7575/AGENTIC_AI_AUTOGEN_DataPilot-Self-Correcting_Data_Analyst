"""Builds the AutoGen team that writes, runs, reviews and corrects the analysis.

round_robin (default): Coder -> Executor -> Reviewer, repeating.
selector: the model picks the next speaker. After each run it decides whether the Coder has to
correct the script or the Reviewer can check it, so an error can skip the Reviewer. The other
turns have only one sensible speaker, so they cost no model call.

Both stop when the Reviewer says APPROVED or after 12 messages.
"""

from collections.abc import Sequence

from autogen_agentchat.agents import CodeExecutorAgent
from autogen_agentchat.base import ChatAgent
from autogen_agentchat.conditions import MaxMessageTermination, TextMentionTermination
from autogen_agentchat.messages import BaseAgentEvent, BaseChatMessage
from autogen_agentchat.teams import RoundRobinGroupChat, SelectorGroupChat
from autogen_core.models import ChatCompletionClient

from config.settings import MAX_MESSAGES


SELECTOR_PROMPT = """You decide who speaks next in a data analysis team.
{roles}

Conversation:
{history}

Look at the last Executor message. If it reports an ERROR, choose Coder. If it starts with "OK.", choose Reviewer.
Reply with one name from {participants} and nothing else."""


def candidates(messages: Sequence[BaseAgentEvent | BaseChatMessage]) -> list[str]:
    """Who may speak next. New code always runs before anyone comments on it."""
    return {"Coder": ["Executor"], "Executor": ["Coder", "Reviewer"]}.get(messages[-1].source, ["Coder"])


def build_team(mode: str, coder: ChatAgent, executor: CodeExecutorAgent, reviewer: ChatAgent,
               model_client: ChatCompletionClient) -> RoundRobinGroupChat | SelectorGroupChat:
    stop = TextMentionTermination("APPROVED", sources=["Reviewer"]) | MaxMessageTermination(MAX_MESSAGES)
    members = [coder, executor, reviewer]
    if mode == "selector":
        return SelectorGroupChat(members, model_client, termination_condition=stop, candidate_func=candidates,
                                 selector_prompt=SELECTOR_PROMPT)
    return RoundRobinGroupChat(members, termination_condition=stop)
