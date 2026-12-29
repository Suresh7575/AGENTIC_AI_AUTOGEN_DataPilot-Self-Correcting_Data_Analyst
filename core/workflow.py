"""One analysis run: question -> plan -> code -> run -> review, repeated until approved."""

from __future__ import annotations

from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from pathlib import Path

from autogen_agentchat.base import TaskResult
from autogen_agentchat.messages import TextMessage
from autogen_core.models import ChatCompletionClient
from pandas.api.types import is_datetime64_any_dtype, is_numeric_dtype

from agents.coder import create_coder
from agents.executor import SUCCESS, SandboxCodeExecutor, create_executor
from agents.model_client import create_model_client
from agents.planner import create_planner
from agents.reviewer import ReviewerAgent
from agents.team import build_team
from config.settings import Settings
from core.data_loader import Dataset, normalise_name
from core.quality_gate import Answer, find_problems, parse_answer
from core.reference import (build_reference, confirmed_figures, false_drops, ignored_discount, left_out_rows,
                            typed_figures, wrong_top_drop)
from sandbox.executor import ExecutionResult, SandboxExecutor
from utils.file_manager import save_result
from utils.logger import redact


@dataclass
class Step:
    """One message in the agent conversation, as shown to the user."""

    agent: str
    status: str  # plan, code, fix, success, error, feedback, approved or human
    content: str
    result: ExecutionResult | None = None


@dataclass
class Outcome:
    approved: bool                  # by the Reviewer; the person decides separately
    stop_reason: str
    message_count: int
    result: ExecutionResult | None = None
    answer: Answer | None = None
    files: list[Path] = field(default_factory=list)


def describe_dataset(ds: Dataset, currency: str) -> str:
    """Column names, types and a few example values. Whole rows are not sent to the model."""
    lines = [f"DATASET: sales_data.csv, {len(ds.df):,} rows, currency {currency}"]
    if ds.date_range:
        lines.append(f"Dates run from {ds.date_range[0]} to {ds.date_range[1]}")
        months = sorted(ds.df["order_date"].dropna().dt.strftime("%Y-%m").unique())[-24:]
        lines.append(f"Months present: {', '.join(months)}")
    for name in ds.df.columns:
        col = ds.df[name].dropna()
        if is_datetime64_any_dtype(col):
            detail = "date"
        elif is_numeric_dtype(col):
            detail = f"number, {col.min():g} to {col.max():g}" if len(col) else "number, all missing"
        else:
            values = [str(v)[:40] for v in col.unique()[:12]]
            detail = f"text, {col.nunique()} values: {', '.join(values)}"
        missing = int(ds.df[name].isna().sum())
        lines.append(f"- {name}: {detail}" + (f" ({missing} missing)" if missing else ""))
    renamed = [f'"{old}" means {new}' for new, old in ds.mapping.items() if normalise_name(old) != new]
    if renamed:
        lines.append(f"The user may use other words: {', '.join(renamed)}. sales_data.csv has only the column names listed above.")
    if "revenue" not in ds.df and {"units", "unit_price"} <= set(ds.df.columns):
        discount = " * (1 - discount)" if "discount" in ds.df else ""
        lines.append(f"REVENUE is not a column. Always calculate it as units * unit_price{discount}")
    return "\n".join(lines)


def build_task(question: str, ds: Dataset, currency: str, history: list[tuple[str, str]]) -> str:
    parts = [describe_dataset(ds, currency)]
    if history:
        parts.append("EARLIER IN THIS SESSION:\n" + "\n".join(f"Q: {q}\nA: {a}" for q, a in history[-3:]))
    parts.append(f"QUESTION: {question}")
    return "\n\n".join(parts)


async def run_analysis(question: str, ds: Dataset, settings: Settings, out_dir: Path,
                       history: list[tuple[str, str]] | None = None,
                       model_client: ChatCompletionClient | None = None) -> AsyncIterator[Step | Outcome]:
    """Yield each agent message as it happens, then one Outcome."""
    currency = ds.currency or settings.currency
    client = model_client or create_model_client(settings)
    sandbox = SandboxExecutor(ds.df, timeout=settings.execution_timeout, currency=currency)
    code_executor = SandboxCodeExecutor(sandbox, list(ds.df.columns))
    results = code_executor.results
    # A follow-up may say "that month", so the previous question is searched for periods too.
    asked = f"{history[-1][0]} {question}" if history else question

    def check(result: ExecutionResult) -> list[str]:
        """The checks that no model can overrule."""
        found = (find_problems(result, currency) + ignored_discount(ds, result.code) + left_out_rows(ds, result.stdout)
                 + false_drops(ds, question, result.stdout))
        # A follow-up may be about "that category" only, so the overall ranking does not apply to it.
        return found if history else found + wrong_top_drop(ds, question, result.stdout)

    reviewer = ReviewerAgent(client, build_reference(ds, asked, currency),
                             lambda: check(results[-1]),
                             lambda: "\n".join(filter(None, (confirmed_figures(ds, asked, results[-1].stdout),
                                                            typed_figures(results[-1].code, results[-1].stdout)))))
    team = build_team(settings.team_mode, create_coder(client, currency), create_executor(code_executor),
                      reviewer, client)
    try:
        task = TextMessage(content=build_task(question, ds, currency, history or []), source="user")
        planned = await create_planner(client).run(task=task)
        plan = TextMessage(content=planned.messages[-1].to_text(), source="Planner")
        yield Step("Planner", "plan", plan.content)

        # The question and the plan open the team's conversation, so they count towards the 12.
        count, runs_seen, stop_reason, approved = 2, 0, "", False
        async for item in team.run_stream(task=[task, plan], output_task_messages=False):
            if isinstance(item, TaskResult):
                stop_reason = item.stop_reason or ""
            elif isinstance(item, TextMessage):
                count += 1
                fresh = results[-1] if len(results) > runs_seen else None
                step = _to_step(item, fresh if item.source == "Executor" else None, runs_seen > 0 or count > 3)
                if item.source == "Executor":
                    runs_seen = len(results)
                approved = step.status == "approved"
                yield step

        best = next((r for r in reversed(results) if r.ok and parse_answer(r.stdout)), None)
        yield Outcome(approved, stop_reason, count, best, parse_answer(best.stdout) if best else None,
                      save_result(best, sandbox.data_csv, out_dir) if best else [])
    finally:
        await client.close()


def _to_step(message: TextMessage, result: ExecutionResult | None, is_retry: bool) -> Step:
    text = message.content
    if message.source == "Coder":
        return Step("Coder", "fix" if is_retry else "code", text)
    if message.source == "Executor":
        return Step("Executor", "success" if text.startswith(SUCCESS) else "error", text, result)
    return Step("Reviewer", "approved" if text.startswith("APPROVED") else "feedback", text)


def explain_error(exc: Exception) -> str:
    """Turn a technical failure into something the user can act on, without exposing the key."""
    text = f"{type(exc).__name__} {exc}".lower()
    for words, message in (
        (("invalid_api_key", "authenticationerror", "error code: 401"),
         "The model provider rejected the API key. Check OPENAI_API_KEY in your .env file, then restart the app."),
        (("insufficient_quota",), "The OpenAI account has no remaining credit. Add billing credit and try again."),
        (("ratelimit", "error code: 429"), "The model provider is busy or rate-limited. Wait a minute and try again."),
        (("model_not_found", "notfounderror", "error code: 404"),
         "The model in OPENAI_MODEL is not available to this account. Check the name in your .env file."),
        (("timeout", "timed out"), "The model took too long to reply. Try again, or raise LLM_TIMEOUT_SECONDS in .env."),
        (("connection",), "The model provider could not be reached. Check your internet connection."),
    ):
        if any(w in text for w in words):
            return message
    return f"The analysis stopped unexpectedly: {redact(str(exc)).splitlines()[0][:300] if str(exc) else type(exc).__name__}"
