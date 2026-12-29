"""Application settings, read from .env and validated before any agent starts."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parent.parent
APP_NAME = "AskMySales"  # shown on the page, in reports and in downloaded scripts
MAX_MESSAGES = 12  # per analysis run, including the user's question


@dataclass(frozen=True)
class Settings:
    api_key: str = field(default="", repr=False)
    model: str = "gpt-4o-mini"
    team_mode: str = "round_robin"  # or "selector"
    currency: str = "Rs"           # used when the CSV itself does not show a currency
    execution_timeout: int = 60
    llm_timeout: int = 120

    def problems(self) -> list[str]:
        found = []
        if not self.api_key or self.api_key.startswith("your_"):
            found.append("OPENAI_API_KEY is not set. Copy .env.example to .env and add your key.")
        if self.team_mode not in ("round_robin", "selector"):
            found.append("TEAM_MODE must be round_robin or selector.")
        return found


def load_settings(env_file: Path = ROOT / ".env") -> Settings:
    # A value in .env wins over a machine-wide variable, so an old key set in Windows
    # cannot silently replace the one the user just typed into the project.
    values = {**os.environ, **{k: v for k, v in dotenv_values(env_file).items() if v}}

    def number(name: str, default: int) -> int:
        text = values.get(name, "")
        return int(text) if text.isdigit() and int(text) > 0 else default

    return Settings(
        api_key=values.get("OPENAI_API_KEY", "").strip(),
        model=values.get("OPENAI_MODEL", "").strip() or "gpt-4o-mini",
        team_mode=values.get("TEAM_MODE", "").strip().lower() or "round_robin",
        currency=values.get("DEFAULT_CURRENCY", "").strip() or "Rs",
        execution_timeout=number("EXECUTION_TIMEOUT_SECONDS", 60),
        llm_timeout=number("LLM_TIMEOUT_SECONDS", 120),
    )
