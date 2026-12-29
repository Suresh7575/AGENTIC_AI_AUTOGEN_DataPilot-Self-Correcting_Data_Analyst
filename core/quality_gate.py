"""Checks that do not depend on a model's opinion.

A language model may overlook an unlabelled axis. These checks read what the script really
printed and what its charts really contain, and the Reviewer cannot approve while any fail.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from sandbox.executor import ExecutionResult

_HEADINGS = {"ANSWER": "headline", "WHERE IT CAME FROM": "details", "SUGGESTED NEXT QUESTION": "next_question"}
_HEADING_LINE = re.compile(rf"^\W*({'|'.join(_HEADINGS)})\W*?(?::\W*(.*))?$")
_MONEY_WORDS = re.compile(r"\b(revenue|sales value|price|average order value)\b", re.I)

# "Revenue was 898.50": an amount of money with no currency. Percentages and counts are not matched.
_BARE_MONEY = re.compile(r"\brevenue\s(?:was|is|of|fell from|rose from)\s-?\d[\d,]*(?:\.\d+)?(?![\d%]|\s?%|\.\d)", re.I)
_RAW_PYTHON = re.compile(r"\bnp\.\w+\(|\bdtype:|\{\s*['\"(]|\bTimestamp\(|^\S.*\S {3,}-?\d[\d.,]*$", re.M)


@dataclass
class Answer:
    headline: str
    details: str = ""
    next_question: str = ""


def parse_answer(stdout: str) -> Answer | None:
    """Split the script's printed output into the sections shown to the user."""
    sections: dict[str, list[str]] = {}
    current = None
    for line in stdout.splitlines():
        if match := _HEADING_LINE.match(line.strip()):
            current = sections.setdefault(_HEADINGS[match[1]], [])
            line = line.split(":", 1)[1] if match[2] else ""
        if current is not None and line.strip():
            current.append(line.strip())
    if not sections.get("headline"):
        return None
    return Answer(**{name: "\n".join(lines) for name, lines in sections.items()})


def find_problems(result: ExecutionResult, currency: str) -> list[str]:
    problems = []
    answer = parse_answer(result.stdout)
    if answer is None:
        problems.append('The script printed no answer. Print "ANSWER:" followed by the result.')
    elif re.search(r"(?<![a-z])(nan|inf)(?![a-z])", f"{answer.headline} {answer.details}", re.I):
        problems.append("The answer contains nan or inf. Handle missing values and division by zero.")
    if answer and _RAW_PYTHON.search(f"{answer.headline}\n{answer.details}"):
        problems.append("The answer prints a raw Python dictionary or table. Loop over it and print one plain line per "
                        'item, e.g. for name, value in totals.items(): print(f"{name}: {money(value)}")')
    if answer and not re.search(r"\d|\b(missing|cannot|no)\b", f"{answer.headline} {answer.details}", re.I):
        problems.append("The answer contains no figures. Print the main results under ANSWER and WHERE IT CAME FROM, e.g. the "
                        "total for each category or region.")
    if answer and _BARE_MONEY.search(f"{answer.headline}\n{answer.details}"):
        problems.append("The answer shows money without a currency. Print every amount with money(value).")
    if answer and re.search(r"([$₹€£])\s?\1|\bRs\s?Rs\b", f"{answer.headline}\n{answer.details}"):
        problems.append("The currency is printed twice. money(value) already includes it.")
    for chart in result.charts:
        name = chart["file"]
        if not chart["axes"]:
            problems.append(f"{name} is empty. Plot data on it or do not save it.")
        for ax in chart["axes"]:
            title = ax["title"] or chart["suptitle"]
            missing = [label for label, text in (("title", title), ("x-axis label", ax["xlabel"]),
                                                 ("y-axis label", ax["ylabel"])) if not text.strip()]
            if missing:
                problems.append(f"{name} has no {', no '.join(missing)}. Add with ax.set_title, ax.set_xlabel "
                                "and ax.set_ylabel.")
            shown = " ".join([title, ax["xlabel"], ax["ylabel"], *ax["xticks"], *ax["yticks"]])
            percent = re.search(r"%|\bpercent|\bshare\b", f"{ax['xlabel']} {ax['ylabel']}", re.I)
            if _MONEY_WORDS.search(shown) and not percent and currency.lower() not in shown.lower():
                problems.append(f"{name} shows money without a currency. Put ({currency}) in the axis label.")
            if ax["series"] > 1 and not ax["legend"]:
                problems.append(f"{name} has several series but no legend. Call ax.legend().")
    return problems
