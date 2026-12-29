"""Executor: AutoGen's CodeExecutorAgent, connected to DataPilot's sandbox."""

from __future__ import annotations

import asyncio
import warnings

from autogen_agentchat.agents import CodeExecutorAgent
from autogen_core import CancellationToken
from autogen_core.code_executor import CodeBlock, CodeExecutor, CodeResult
from pydantic import BaseModel

from sandbox.executor import ExecutionResult, SandboxExecutor

SUCCESS = "OK."  # an Executor message that starts with this means the script finished

# Advice for errors whose message alone does not show how to correct them.
HINTS = {
    "shape mismatch": "ax.bar needs one height per x label. To compare two months side by side, use a table with one "
                      "column per month: table[[month_a, month_b]].plot.bar(ax=ax, rot=0)",
    "Failed to convert value(s) to axis units": "pass plain lists to Matplotlib, e.g. ax.bar(list(table.index), "
                                                "list(table[\"revenue\"]))",
    "Can only use .dt accessor": "load the dates as dates: pd.read_csv(\"sales_data.csv\", parse_dates=[\"order_date\"])",
}


class SandboxCodeExecutor(CodeExecutor):
    """Implements AutoGen's executor interface and remembers each result for the app."""

    component_config_schema = BaseModel

    def __init__(self, sandbox: SandboxExecutor, columns: list[str]):
        self._sandbox = sandbox
        self._columns = columns
        self.results: list[ExecutionResult] = []

    async def execute_code_blocks(self, code_blocks: list[CodeBlock],
                                  cancellation_token: CancellationToken) -> CodeResult:
        python = [b.code for b in code_blocks if b.language.lower() in ("python", "py", "")]
        result = await asyncio.to_thread(self._sandbox.run, "\n\n".join(python))
        self.results.append(result)
        return CodeResult(exit_code=0 if result.ok else 1, output=self._describe(result))

    def _describe(self, result: ExecutionResult) -> str:
        if not result.ok:
            text = f"ERROR: {result.message}"
            if result.error_type == "KeyError":
                text += f"\nColumns in sales_data.csv: {', '.join(self._columns)}"
            return text + "".join(f"\nHINT: {hint}" for words, hint in HINTS.items() if words in result.message)
        lines = [f"{SUCCESS} Analysis completed. Generated {len(result.files)} chart(s).", "", result.stdout[:4000]]
        for chart in result.charts:
            for ax in chart["axes"]:
                lines.append(f"\nCHART {chart['file']}: title={ax['title'] or chart['suptitle'] or 'MISSING'!r}, "
                             f"x-axis={ax['xlabel'] or 'MISSING'!r}, y-axis={ax['ylabel'] or 'MISSING'!r}, "
                             f"legend={ax['legend']}, x values={ax['xticks'][:8]}")
        return "\n".join(lines)

    async def start(self) -> None: ...

    async def stop(self) -> None: ...

    async def restart(self) -> None: ...


def create_executor(code_executor: SandboxCodeExecutor) -> CodeExecutorAgent:
    with warnings.catch_warnings():
        # AutoGen suggests a person approves each script. Here sandbox/policy.py checks every
        # script and the sandbox limits it, so the correction loop can run on its own.
        warnings.filterwarnings("ignore", message="No approval function set")
        return CodeExecutorAgent("Executor", code_executor, description="Runs the Coder's script in the sandbox.",
                                 sources=["Coder"])
