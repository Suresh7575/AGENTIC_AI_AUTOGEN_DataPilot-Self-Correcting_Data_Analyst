"""Parent side of the sandbox: starts, limits and cleans up the child process."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import sysconfig
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd
import psutil

from sandbox.policy import check_code
from utils.chart_generator import build_preamble

RUNNER = Path(__file__).with_name("runner.py")
DEFAULT_WORKSPACE = Path(__file__).with_name("workspace")
DATA_FILE = "sales_data.csv"
CHART_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_\-]{0,60}\.png")
MAX_OUTPUT_BYTES = 200_000
MAX_CHART_BYTES = 10 * 1024 * 1024
MAX_MEMORY_BYTES = 1536 * 1024 * 1024


@dataclass
class ExecutionResult:
    code: str                                   # the exact analysis.py that ran
    ok: bool
    stdout: str = ""
    error_type: str | None = None
    message: str = ""
    files: dict[str, bytes] = field(default_factory=dict)
    charts: list[dict] = field(default_factory=list)
    seconds: float = 0.0


class SandboxExecutor:
    """Runs one script at a time against one dataset. Each run gets a fresh folder."""

    def __init__(self, df: pd.DataFrame, workspace: Path = DEFAULT_WORKSPACE, timeout: float = 60,
                 currency: str = "Rs"):
        self._csv = df.to_csv(index=False, date_format="%Y-%m-%d").encode("utf-8")
        self._workspace = Path(workspace)
        self._timeout = timeout
        self._preamble = build_preamble(currency)

    @property
    def data_csv(self) -> bytes:
        return self._csv

    def run(self, code: str, enforce_policy: bool = True) -> ExecutionResult:
        script = self._preamble + code.strip() + "\n"
        if enforce_policy and (problems := check_code(code)):
            return ExecutionResult(script, False, error_type="SandboxPolicyError",
                                   message="SandboxPolicyError: the code was not run.\n" + "\n".join(problems[:6]))
        started = time.monotonic()
        run_dir = self._workspace / f"run_{uuid.uuid4().hex[:12]}"
        run_dir.mkdir(parents=True)
        try:
            (run_dir / DATA_FILE).write_bytes(self._csv)
            (run_dir / "analysis.py").write_text(script, encoding="utf-8")
            result = self._execute(script, run_dir)
        finally:
            _remove(run_dir)
        result.seconds = time.monotonic() - started
        return result

    def _execute(self, script: str, run_dir: Path) -> ExecutionResult:
        out_path = run_dir / "_stdout.txt"
        # The base interpreter is used because a venv's python.exe starts a second process.
        python = getattr(sys, "_base_executable", None) or sys.executable
        with out_path.open("wb") as out:
            process = subprocess.Popen(
                [python, "-I", "-B", "-X", "utf8", str(RUNNER), str(run_dir), sysconfig.get_paths()["purelib"]],
                cwd=run_dir, env=_clean_environment(run_dir), stdin=subprocess.DEVNULL, stdout=out,
                stderr=subprocess.DEVNULL, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            stopped = self._supervise(process, out_path)
        with out_path.open("rb") as handle:
            stdout = handle.read(MAX_OUTPUT_BYTES).decode("utf-8", errors="replace").replace("\r\n", "\n").strip()
        if stopped:
            return ExecutionResult(script, False, stdout[:2000], stopped[0], f"{stopped[0]}: {stopped[1]}")
        try:
            report = json.loads((run_dir / "_report.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return ExecutionResult(script, False, stdout, "SandboxError",
                                   f"SandboxError: the script stopped unexpectedly (exit code {process.returncode}).")
        files = _collect_charts(run_dir)
        charts = [c for c in report["charts"] if c["file"] in files]
        return ExecutionResult(script, report["ok"], stdout, report["error_type"], report["message"], files, charts)

    def _supervise(self, process: subprocess.Popen, out_path: Path) -> tuple[str, str] | None:
        """Wait for the child, stopping it when it breaks a limit."""
        deadline = time.monotonic() + self._timeout
        try:
            while process.poll() is None:
                if time.monotonic() > deadline:
                    return "TimeoutError", f"the script ran longer than {self._timeout:g} seconds."
                if out_path.stat().st_size > MAX_OUTPUT_BYTES:
                    return "OutputLimitError", "the script printed too much. Print only the final answer."
                try:
                    if psutil.Process(process.pid).memory_info().rss > MAX_MEMORY_BYTES:
                        return "MemoryError", "the script used too much memory. Aggregate before joining or pivoting."
                except psutil.NoSuchProcess:
                    pass
                time.sleep(0.05)
            return None
        finally:
            if process.poll() is None:
                process.kill()
            process.wait()


def _clean_environment(run_dir: Path) -> dict[str, str]:
    """Only what Python needs to start. API keys and user settings are never copied."""
    env = {k: os.environ[k] for k in ("SYSTEMROOT", "WINDIR", "SYSTEMDRIVE") if k in os.environ}
    cache = run_dir.parent.parent / ".mplcache"  # font index, reused between runs; read-only for the script
    cache.mkdir(exist_ok=True)
    return env | {"TEMP": str(run_dir), "TMP": str(run_dir), "MPLBACKEND": "Agg", "MPLCONFIGDIR": str(cache),
                  "USERPROFILE": str(run_dir), "HOME": str(run_dir), "OPENBLAS_NUM_THREADS": "2"}


def _collect_charts(run_dir: Path) -> dict[str, bytes]:
    files = {}
    for path in sorted(run_dir.iterdir()):
        if (CHART_NAME.fullmatch(path.name) and path.is_file() and not path.is_symlink()
                and path.resolve().parent == run_dir.resolve() and path.stat().st_size <= MAX_CHART_BYTES):
            data = path.read_bytes()
            if data.startswith(b"\x89PNG\r\n\x1a\n"):
                files[path.name] = data
    return files


def _remove(run_dir: Path) -> None:
    for _ in range(5):
        shutil.rmtree(run_dir, ignore_errors=True)
        if not run_dir.exists():
            return
        time.sleep(0.2)  # Windows can hold a file briefly after the process ends


def clear_stale_runs(workspace: Path = DEFAULT_WORKSPACE, older_than_seconds: float = 3600) -> None:
    """Remove run folders left behind if the app was closed in the middle of a run."""
    for path in Path(workspace).glob("run_*"):
        if path.is_dir() and time.time() - path.stat().st_mtime > older_than_seconds:
            _remove(path)
