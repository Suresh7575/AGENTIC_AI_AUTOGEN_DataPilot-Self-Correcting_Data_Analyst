"""Layer 1 of the sandbox: read generated code (without running it) and refuse risky constructs.

The message goes back to the Coder, so each one says what to do instead.
"""

from __future__ import annotations

import ast

ALLOWED_IMPORTS = {"pandas", "numpy", "matplotlib", "math", "datetime", "calendar", "collections",
                   "itertools", "functools", "statistics", "textwrap", "warnings", "re", "json",
                   "decimal", "typing", "__future__"}

BLOCKED_NAMES = {"open", "eval", "exec", "compile", "__import__", "input", "breakpoint", "globals", "locals",
                 "vars", "getattr", "setattr", "delattr", "memoryview", "__builtins__", "__loader__", "__spec__"}

# Attributes that lead from an allowed library back to the operating system, or that
# read files through native code where the runtime guard could not see them.
BLOCKED_ATTRIBUTES = {"os", "sys", "subprocess", "socket", "shutil", "importlib", "builtins", "ctypes", "ctypeslib",
                      "io", "common", "system", "popen", "eval", "query", "fromfile", "memmap", "DataSource",
                      "to_pickle", "to_parquet", "to_feather", "to_orc", "to_sql", "to_hdf", "to_clipboard",
                      "to_excel", "switch_backend", "load_library", "f2py", "distutils", "testing", "show_versions"}


def check_code(code: str) -> list[str]:
    """Return the reasons this code may not run. An empty list means it may."""
    try:
        tree = ast.parse(code)
    except (SyntaxError, ValueError):
        return []  # let Python itself report the syntax error with its line number
    problems: list[str] = []
    for node in ast.walk(tree):
        line = f"line {getattr(node, 'lineno', '?')}"
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            modules = [a.name for a in node.names] if isinstance(node, ast.Import) else [node.module or "."]
            for module in modules:
                if module.split(".")[0] not in ALLOWED_IMPORTS:
                    problems.append(f"{line}: import of '{module}' is not allowed. Use pandas, numpy and matplotlib only.")
            names = [part for a in node.names for part in a.name.split(".")]
            names += (getattr(node, "module", None) or "").split(".")
            problems += [f"{line}: '{n}' is not allowed." for n in names if _blocked_attribute(n)]
        elif isinstance(node, ast.Name) and node.id in BLOCKED_NAMES:
            problems.append(f"{line}: '{node.id}' is not allowed. Read data only with pd.read_csv(\"sales_data.csv\").")
        elif isinstance(node, ast.Attribute) and _blocked_attribute(node.attr):
            problems.append(f"{line}: '.{node.attr}' is not allowed. Use plain pandas operations, e.g. boolean "
                            "masks instead of query().")
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            text = node.value.strip().lower()
            if text.startswith(("http://", "https://", "ftp://", "s3://", "file:", "\\\\", "//")) or "../" in text \
                    or "..\\" in text:
                problems.append(f"{line}: only files in the current folder may be used, not '{node.value[:60]}'.")
    return list(dict.fromkeys(problems))


def _blocked_attribute(name: str) -> bool:
    # Private names (collections._sys, x.__class__) are the usual way back to system modules.
    return (name in BLOCKED_ATTRIBUTES or name.startswith("_") and name != "__future__"
            or name.startswith("read_") and name != "read_csv")
