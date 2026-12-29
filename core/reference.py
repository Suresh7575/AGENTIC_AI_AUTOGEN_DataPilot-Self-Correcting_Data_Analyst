"""Reference figures calculated by DataPilot's own code, not by a model.

They are shown to the Reviewer only. The Coder never sees them, so its answer has to come
from its own executed calculation, and the Reviewer can compare the two.
"""

from __future__ import annotations

import calendar
import re

import pandas as pd

from core.data_loader import Dataset
from utils.chart_generator import format_money


def with_revenue(df: pd.DataFrame) -> pd.DataFrame:
    """Add revenue = units * unit_price * (1 - discount), unless the file already has it."""
    df = df.copy()
    if "revenue" not in df and {"units", "unit_price"} <= set(df.columns):
        discount = df["discount"].fillna(0) if "discount" in df else 0
        df["revenue"] = df["units"] * df["unit_price"] * (1 - discount)
    return df


def _months_to_show(months: list[str], question: str) -> list[str]:
    """The months the question names ("September vs August", "2026-09"), or the latest three."""
    named = {n for n in range(1, 13)
             if re.search(rf"\b({calendar.month_name[n]}|{calendar.month_abbr[n]}|{calendar.month_abbr[n]}t)\b", question, re.I)}
    if not re.search(r"\bMay\b", question):  # "may" is usually a verb
        named.discard(5)
    chosen = [m for m in months if m in question or int(m[-2:]) in named]
    return (chosen or months)[-3:]


_GROUPS = (("month",), ("category",), ("region",), ("product",), ("category", "region"), ("product", "region"),
           ("month", "category"), ("month", "region"), ("month", "product"), ("month", "category", "region"),
           ("month", "product", "region"))


def _figures(ds: Dataset, question: str) -> dict[tuple[str, ...], pd.Series]:
    """Revenue for each grouping, then the change between the months that matter. Indexed by name."""
    df = with_revenue(ds.df)
    recent: list[str] = []
    if "order_date" in df:
        df["month"] = df["order_date"].dt.strftime("%Y-%m")
        recent = _months_to_show(sorted(df["month"].dropna().unique()), question)
    tables = {}
    for keys in _GROUPS:
        if not set(keys) <= set(df.columns):
            continue
        # Detailed tables cover only the relevant months, to keep the prompt short.
        rows = df[df["month"].isin(recent)] if "month" in keys and len(keys) > 1 else df
        tables[keys] = rows.groupby(list(keys))["revenue"].sum().sort_index()
        if keys[0] == "month" and len(keys) > 1 and len(recent) > 1:
            before, after = recent[-2:]
            wide = tables[keys].unstack("month").reindex(columns=[before, after]).fillna(0)
            drop = (wide[before] - wide[after]).sort_values(ascending=False)
            tables[(f"drop from {before} to {after}", *keys[1:])] = drop
    return tables


def _other_figures(ds: Dataset, question: str) -> dict[str, pd.Series]:
    """Average discount and units sold, when the question is about them."""
    df = with_revenue(ds.df)
    recent: list[str] = []
    if "order_date" in df:
        df["month"] = df["order_date"].dt.strftime("%Y-%m")
        recent = _months_to_show(sorted(df["month"].dropna().unique()), question)
    tables = {}
    for column, words, title, how in (("discount", r"discount", "Average discount", "mean"),
                                      ("units", r"units?|quantity|how many|volume", "Units", "sum")):
        if column not in df or not re.search(rf"\b(?:{words})", question, re.I):
            continue
        for keys in (("category",), ("region",), ("product",), ("month",), ("month", "category"), ("month", "region"),
                     ("month", "product")):
            if set(keys) <= set(df.columns):
                rows = df[df["month"].isin(recent)] if "month" in keys else df
                tables[f"{title} by {' and '.join(keys)}"] = rows.groupby(list(keys))[column].agg(how)
    return tables


def _label(key) -> str:
    return " / ".join(map(str, key)) if isinstance(key, tuple) else str(key)


def build_reference(ds: Dataset, question: str = "", currency: str = "Rs") -> str:
    df = with_revenue(ds.df)
    if "revenue" not in df:
        return "Revenue cannot be calculated from this dataset."

    def show(value: float) -> str:
        short = format_money(value, currency)
        return f"{value:,.0f} ({short})" if short[-1].isalpha() else f"{value:,.0f}"

    parts = [f"Total revenue: {show(df['revenue'].sum())} from {len(df):,} rows"]
    for keys, totals in _figures(ds, question).items():
        if keys == ("month",):
            totals = totals.tail(12)
        elif len(keys) == 1:
            totals = totals.sort_values(ascending=False).head(8)
        elif "product" in keys and "region" in keys:
            continue  # long, so used only by confirmed_figures
        heading = f"By {' and '.join(keys)}" if not keys[0].startswith("drop") else f"{keys[0].capitalize()} by {' and '.join(keys[1:])}"
        parts.append(f"{heading}: " + "; ".join(f"{_label(k)}: {show(v)}" for k, v in totals.head(60).items()))
    for title, table in _other_figures(ds, question).items():
        style = "{:.1%}" if "discount" in title else "{:,.0f}"
        parts.append(f"{title}: " + "; ".join(f"{_label(k)}: {style.format(v)}" for k, v in table.head(60).items()))
    return "\n".join(parts)


def ignored_discount(ds: Dataset, code: str) -> list[str]:
    """Revenue calculated without the discount looks plausible and is always too high."""
    if "discount" not in ds.df or "revenue" in ds.df or "unit_price" not in code \
            or re.search(r"""["']discount["']|\.discount\b""", code):
        return []
    if not re.search(r"revenue|sales", code.replace("sales_data.csv", ""), re.I):
        return []  # for example a question about prices only
    return ['Revenue ignores the discount, so every amount is too high. Use df["revenue"] = df["units"] * '
            'df["unit_price"] * (1 - df["discount"].fillna(0))']


_AMOUNT = re.compile(r"(?:Rs\.?|INR|[₹$€£])\s?(\d+(?:,\d+)*(?:\.(\d+))?)(?:\s?(Cr|L|M))?\b")
_SCALE = {"": 1, "L": 1e5, "Cr": 1e7, "M": 1e6}


def _amounts(line: str) -> list[tuple[str, float, float]]:
    """Each amount in a line as (text, value, largest rounding difference)."""
    line = re.sub(r"(\d[\d,.]*)\s?(?:Rs|INR|₹)(?!\w|\s?\d)", r"Rs \1", line)  # "2,000 Rs"
    found = []
    for match in _AMOUNT.finditer(line):
        digits, decimals, unit = match.groups()
        scale = _SCALE[unit or ""]
        found.append((match[0], float(digits.replace(",", "")) * scale, 0.51 * scale / 10 ** len(decimals or "")))
    return found


def _named(name: str, text: str) -> bool:
    return bool(re.search(rf"(?<!\w){re.escape(name)}(?!\w)", text, re.I))


def _known(ds: Dataset, question: str, output: str) -> list[tuple[str, float]]:
    """Reference revenue figures whose names all appear in the output, as (label, value)."""
    if "revenue" not in with_revenue(ds.df):
        return []
    known = []
    for keys, totals in _figures(ds, question).items():
        prefix = f"{keys[0]}: " if keys[0].startswith("drop") else ""
        for key, value in totals.items():
            names = [str(k) for k in (key if isinstance(key, tuple) else (key,))]
            if all(re.fullmatch(r"\d{4}-\d{2}", n) or _named(n, output) for n in names):
                known.append((prefix + _label(key), value))
    return known


def confirmed_figures(ds: Dataset, question: str, output: str) -> str:
    """What each printed figure is, according to the reference, so the Reviewer does no arithmetic."""
    known = _known(ds, question, output)
    others = [(f"{title}: {_label(k)}", v) for title, table in _other_figures(ds, question).items() for k, v in table.items()
              if all(re.fullmatch(r"\d{4}-\d{2}", str(n)) or _named(str(n), output) for n in (k if isinstance(k, tuple) else (k,)))]
    # A label with more names in it says more exactly what the figure is.
    known.sort(key=lambda item: -item[0].count(" / "))
    others.sort(key=lambda item: -item[0].count(" / "))
    lines, unlisted = {}, []
    for line in output.splitlines():
        for text, value, rounding in _amounts(line):
            matches = [label for label, right in known if abs(abs(right) - value) <= rounding]
            if value and matches:
                lines[text] = f"{text} is the correct figure for: {' or '.join(matches[:3])}"
            else:
                unlisted.append(text)
        for match in re.finditer(r"(?<![\d.])(\d+\.(\d+))%", line):
            matches = [label for label, right in others if "discount" in label
                       and abs(right * 100 - float(match[1])) <= 0.51 / 10 ** len(match[2])]
            if matches:
                lines[match[0]] = f"{match[0]} is the correct figure for: {' or '.join(matches[:3])}"
            else:
                unlisted.append(match[0])
    if unlisted := [u for u in dict.fromkeys(unlisted) if u not in lines]:
        lines[""] = (f"Not in the reference list: {', '.join(unlisted[:12])}. That does not make them wrong. Judge them only by "
                     "reading the script, and accept them unless you can name the faulty line.")
    return "\n".join(lines.values())


_DROP_WORD = re.compile(r"\b(drop|dropped|fell|fall|decline|declined|decrease|decreased)\b", re.I)
def typed_figures(code: str, output: str) -> str:
    """Whether a printed figure was written into the script instead of calculated."""
    figures = {f for f in re.findall(r"\d[\d,]*\.\d+|\d[\d,]{2,}", output) if not re.fullmatch(r"(?:19|20)\d\d", f)}
    typed = sorted(f for f in figures if re.search(rf"(?<![\d.]){re.escape(f)}(?![\d.])", code))
    if typed:
        return f"Typed into the script, so check them: {', '.join(typed[:8])}"
    return "No printed figure is typed into the script. All of them come from variables."


_CLAIMED_DROP = re.compile(r"(?:drop|decline|decrease|fall)(?:ped|d)?\s+(?:of|by)\s+-?(?P<a>AMOUNT)|"
                           r"(?:caused|contributed|contributing)\s+-?(?P<b>AMOUNT)|"
                           r"(?P<c>AMOUNT)\s+of\s+the\s+(?:\S+\s+){0,2}drop".replace(
                               "AMOUNT", r"(?:Rs\.?|INR|[₹$€£])\s?\d[\d,]*(?:\.\d+)?(?:\s?(?:Cr|L|M))?\b"), re.I)


def false_drops(ds: Dataset, question: str, output: str) -> list[str]:
    """Amounts called a drop that are really an increase, or one month's revenue."""
    if not _DROP_WORD.search(question):
        return []
    known = _known(ds, question, output)
    regions = [str(r) for r in ds.df["region"].dropna().unique()] if "region" in ds.df else []
    problems = {}
    for match in _CLAIMED_DROP.finditer(output):
        line = output[output.rfind("\n", 0, match.start()) + 1:].split("\n")[0]
        named = [r for r in regions if _named(r, line)]
        if match["b"] and len(named) == 1:  # "South caused Rs 5.2 L" must be a drop in South
            for text, value, rounding in _amounts(match["b"]):
                local = [right for label, right in known if label.startswith("drop") and _named(named[0], label)]
                if local and not any(right > 0 and abs(right - value) <= rounding for right in local):
                    problems[text] = f"{text} is not the drop in {named[0]}. {_how_to(ds, question)}"
            continue
        for text, value, rounding in _amounts(match["a"] or match["b"] or match["c"]):
            same = [(label, right) for label, right in known if abs(abs(right) - value) <= rounding]
            if not same or any(label.startswith("drop") and right > 0 for label, right in same):
                continue
            label, _ = same[0]
            meaning = f"an increase ({label.split(': ')[-1]} went up)" if label.startswith("drop") else f"the revenue of {label}"
            problems[text] = (f"{text} is not a drop, it is {meaning}. "
                              f"{_how_to(ds, question)}")
    return list(problems.values())[:3]


def _how_to(ds: Dataset, question: str) -> str:
    """The exact lines to use. A general description was not enough for the model to correct a reversed sign."""
    period = next((keys[0] for keys in _figures(ds, question) if keys[0].startswith("drop")), "")
    before, after = re.findall(r"\d{4}-\d{2}", period) or ("earlier", "later")
    return (f'With one row per name and one column per month, use: table["drop"] = table["{before}"] - table["{after}"]; '
            'table = table.sort_values("drop", ascending=False); top = table.index[0]. A positive drop means revenue fell.')


def wrong_top_drop(ds: Dataset, question: str, output: str) -> list[str]:
    """For "which one fell most, and where?": the names given must be the ones with the largest drop.

    Skipped when the question itself names a category, region or product, because it is then about a part of the data.
    """
    if not _DROP_WORD.search(question) or not re.search(r"\b(most|biggest|largest|highest)\b", question, re.I) \
            or "revenue" not in with_revenue(ds.df):
        return []
    dimensions = [c for c in ("category", "product", "region") if c in ds.df]
    values = {c: [str(v) for v in ds.df[c].dropna().unique()] for c in dimensions}
    if any(_named(v, question) for names in values.values() for v in names):
        return []
    drops = {keys[1:]: table for keys, table in _figures(ds, question).items() if keys[0].startswith("drop")}
    claim = next((line for line in output.splitlines()
                  if re.search(r"\b(most|biggest|largest|highest)\b", line, re.I) and _DROP_WORD.search(line)), "")
    for column in dimensions:
        named = [v for v in values[column] if _named(v, claim)]
        if (column,) not in drops or len(named) != 1:
            continue
        table = drops[(column,)]
        table.index = table.index.map(str)
        if table[named[0]] < table.max():
            return [f"{named[0]} does not have the largest drop by {column}. {_how_to(ds, question)}"]
        parts = drops.get((column, "region"))
        if column == "region" or parts is None:
            return []
        inside = parts[parts.index.get_level_values(0).map(str) == named[0]].droplevel(0)
        inside.index = inside.index.map(str)
        for line in output.splitlines():
            regions = [r for r in values["region"] if _named(r, line)]
            if re.search(r"\b(caused|most|main|mainly|contributed)\b", line, re.I) and len(regions) == 1:
                if inside.get(regions[0], 0) < inside.max():
                    return [f"{regions[0]} did not cause most of the {named[0]} drop. Keep only {named[0]}, then group by region. "
                            f"{_how_to(ds, question)}"]
                return []
        return []
    return []


def left_out_rows(ds: Dataset, output: str) -> list[str]:
    """Totals that almost match the whole file, in a file with incomplete rows.

    A script that filters or groups by month also drops orders without a readable date. The result
    looks right but is slightly too low. A deliberate filter gives a clearly different figure.
    """
    keys = [c for c in ("order_date", "category", "region", "product") if c in ds.df]
    incomplete = [c for c in keys if ds.df[c].isna().any()]
    df = with_revenue(ds.df)
    if not incomplete or "revenue" not in df:
        return []
    totals = {str(n): v for c in keys if c != "order_date" for n, v in df.groupby(c)["revenue"].sum().items()}
    totals["Total revenue"] = df["revenue"].sum()
    problems = {}
    for line in dict.fromkeys(output.splitlines()):
        names = [n for n in totals if re.search(rf"(?<!\w){re.escape(n)}(?!\w)", line, re.I)]
        amounts = _amounts(line)
        if len(names) != 1 or len(amounts) != 1:
            continue
        text, shown, rounding = amounts[0]
        right = totals[names[0]]
        if rounding < abs(right - shown) <= 0.02 * abs(right):
            problems.setdefault(names[0], f"{names[0]} is shown as {text}, but the whole file gives {right:,.0f}. Some rows are left "
                            f"out: {', '.join(c.replace('_', ' ') for c in incomplete)} is missing in a few rows. Do not filter or "
                            "group by month unless the question asks for a period.")
    return list(problems.values())[:3]
