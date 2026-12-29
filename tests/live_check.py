"""Run real questions against the configured model and save the conversation as evidence.

    python tests/live_check.py data/sample_sales.csv "First question" "Follow-up question"

Not collected by pytest, because it needs a working model and takes longer. The decision is
recorded as "not reviewed by a person": only the Streamlit buttons can approve an answer.
"""

import asyncio
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from config.settings import load_settings  # noqa: E402
from core.data_loader import load_csv  # noqa: E402
from core.workflow import Outcome, run_analysis  # noqa: E402


async def main(csv: str, questions: list[str]) -> None:
    settings = load_settings()
    if problems := settings.problems():
        sys.exit("\n".join(problems))
    dataset = load_csv(Path(csv).read_bytes(), Path(csv).name)
    root = Path("outputs") / f"live_{time.strftime('%Y%m%d_%H%M%S')}_{os.getpid()}"
    history: list[tuple[str, str]] = []
    for number, question in enumerate(questions, 1):
        folder = root / f"question_{number}"
        folder.mkdir(parents=True)
        log = (folder / "conversation.md").open("w", encoding="utf-8")
        started = time.monotonic()

        def write(text: str, log=log) -> None:
            print(text, flush=True)
            print(text, file=log, flush=True)

        write(f"# {question}\n\nModel: {settings.model}, team: {settings.team_mode}, data: {csv}")
        async for item in run_analysis(question, dataset, settings, folder, history):
            clock = f"{time.monotonic() - started:.0f}s"
            if isinstance(item, Outcome):
                write(f"\n## Outcome ({clock})\n\nReviewer approved: {item.approved}\n\n{item.stop_reason}\n\n"
                      f"Messages: {item.message_count}\n\nFiles: {[p.name for p in item.files]}")
                if item.answer:
                    history.append((question, f"{item.answer.headline} {item.answer.details}"))
            else:
                write(f"\n## {item.agent}: {item.status} ({clock})\n\n{item.content}")
        log.close()


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1], sys.argv[2:]))
