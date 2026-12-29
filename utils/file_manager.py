"""Saving finished results, and listing what the user can download."""

from __future__ import annotations

from pathlib import Path

from sandbox.executor import DATA_FILE, ExecutionResult


def save_result(result: ExecutionResult, data_csv: bytes, folder: Path) -> list[Path]:
    """Write analysis.py, its charts and the cleaned data it reads into one folder."""
    folder.mkdir(parents=True, exist_ok=True)
    contents = {"analysis.py": result.code.encode("utf-8"), **result.files, DATA_FILE: data_csv}
    paths = []
    for name, data in contents.items():
        path = folder / name
        if path.resolve().parent != folder.resolve():
            raise ValueError(f"Unexpected output path: {name}")
        path.write_bytes(data)
        paths.append(path)
    return paths
