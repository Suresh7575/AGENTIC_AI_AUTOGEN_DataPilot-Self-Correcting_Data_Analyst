"""Read an uploaded sales CSV or Excel file and turn it into a clean, predictable table.

Real files name columns differently ("Qty", "Units Sold"), mix date styles and store
numbers as text ("Rs 1,999", "10%"). Everything is normalised once, here, so generated
analysis code can rely on stable names and types. Nothing is ever invented: a value that
cannot be read becomes missing and is counted.
"""

from __future__ import annotations

import csv
import difflib
import io
import re
import zipfile
from dataclasses import dataclass, field

import pandas as pd

MAX_BYTES = 50 * 1024 * 1024
MAX_UNPACKED_BYTES = 500 * 1024 * 1024  # an Excel file is a zip, and can unpack to far more
EXCEL = (".xlsx", ".xlsm")
ALL_SHEETS = "*"  # choice that stacks every sheet with the same columns; not a valid Excel sheet name

# Standard name -> other headers that mean the same thing (already normalised).
SYNONYMS: dict[str, tuple[str, ...]] = {
    "order_date": ("date", "txn_date", "transaction_date", "invoice_date", "sale_date", "sales_date",
                   "purchase_date", "order_dt", "order_day", "bill_date", "timestamp", "created_at"),
    "region": ("zone", "area", "territory", "state", "location", "market", "sales_region", "store_region",
               "city", "branch"),
    "category": ("dept", "department", "product_category", "item_category", "segment", "product_line",
                 "product_type", "cat"),
    "product": ("item", "item_name", "product_name", "sku", "sku_name", "article", "description",
                "product_title"),
    "units": ("qty", "quantity", "units_sold", "quantity_sold", "qty_sold", "no_of_units", "volume",
              "order_quantity", "pieces"),
    "unit_price": ("price", "rate", "selling_price", "price_per_unit", "unit_cost_price", "mrp", "list_price",
                   "unit_rate", "price_each"),
    "discount": ("disc", "disc_pct", "discount_pct", "discount_rate", "discount_percent",
                 "discount_percentage", "markdown"),
    "revenue": ("sales", "total_sales", "sales_amount", "net_sales", "amount", "total_amount", "net_amount",
                "total", "total_price", "line_total", "turnover", "total_revenue", "net_revenue"),
    "order_id": ("order_no", "order_number", "invoice_no", "invoice_id", "invoice_number", "transaction_id",
                 "txn_id", "bill_no"),
}
NUMERIC = ("units", "unit_price", "discount", "revenue")

CURRENCIES = (("₹", "₹"), (r"\brs\b\.?|\binr\b|rupee", "Rs"), (r"\$|\busd\b", "$"),
              (r"€|\beur\b", "€"), (r"£|\bgbp\b", "£"))

DATE_FORMATS = ("%Y-%m-%d", "%Y/%m/%d", "%d/%m/%Y", "%m/%d/%Y", "%d-%m-%Y", "%m-%d-%Y", "%d.%m.%Y",
                "%d/%m/%y", "%m/%d/%y", "%d %b %Y", "%d-%b-%Y", "%d-%b-%y", "%b %d, %Y", "%d %B %Y",
                "%B %d, %Y", "%Y%m%d")


class DataLoadError(ValueError):
    """The upload cannot be used. The message is safe to show to the user."""


@dataclass
class Dataset:
    filename: str
    df: pd.DataFrame
    mapping: dict[str, str]                       # standard name -> original header
    currency: str | None = None                   # detected from headers or values
    notes: list[str] = field(default_factory=list)  # what was changed while cleaning
    invalid_counts: dict[str, int] = field(default_factory=dict)

    @property
    def date_range(self) -> tuple[str, str] | None:
        if "order_date" not in self.df or self.df["order_date"].isna().all():
            return None
        dates = self.df["order_date"]
        return dates.min().strftime("%Y-%m-%d"), dates.max().strftime("%Y-%m-%d")


def load_csv(raw: bytes, filename: str) -> Dataset:
    return _build_dataset(_read_table(raw, filename), filename)


def is_excel(filename: str) -> bool:
    return filename.lower().endswith(EXCEL)


def read_sheets(raw: bytes, filename: str) -> dict[str, pd.DataFrame]:
    """Every sheet that holds a table, as text, so Excel and CSV files are cleaned the same way."""
    if len(raw) > MAX_BYTES:
        raise DataLoadError("This file is larger than 50 MB. Please upload a smaller extract.")
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            if sum(item.file_size for item in archive.infolist()) > MAX_UNPACKED_BYTES:
                raise DataLoadError("This Excel file is too large when opened. Please save the sheet you need as CSV.")
        book = pd.read_excel(io.BytesIO(raw), sheet_name=None, header=None, dtype=str, engine="openpyxl")
    except DataLoadError:
        raise
    except Exception as exc:  # a damaged or password-protected file fails in many different ways
        raise DataLoadError("This Excel file could not be opened. It may be damaged or password-protected. "
                            "Save it again in Excel, or save the sheet as CSV.") from exc
    sheets = {}
    for name, cells in book.items():
        cells = cells.dropna(how="all").dropna(axis=1, how="all")
        if len(cells) < 2 or len(cells.columns) < 2:
            continue  # an empty sheet, or notes
        header = [str(c).strip() if pd.notna(c) else f"column_{i}" for i, c in enumerate(cells.iloc[0], 1)]
        table = cells.iloc[1:].reset_index(drop=True)
        table.columns = header
        sheets[str(name)] = _strip(table)
    if not sheets:
        raise DataLoadError("No sheet with a header row and data was found in this Excel file.")
    return sheets


def matching_sheets(sheets: dict[str, pd.DataFrame]) -> list[str]:
    """The largest group of sheets with the same columns, such as one sheet per month."""
    groups: dict[tuple, list[str]] = {}
    for name, table in sheets.items():
        groups.setdefault(tuple(sorted(normalise_name(c) for c in table.columns)), []).append(name)
    best = max(groups.values(), key=len)
    return best if len(best) > 1 else []


def load_excel(sheets: dict[str, pd.DataFrame], filename: str, sheet: str) -> Dataset:
    """One sheet, or every matching sheet stacked into one table with a "sheet" column."""
    if sheet != ALL_SHEETS:
        ds = _build_dataset(sheets[sheet].copy(), filename)
        if len(sheets) > 1:
            ds.notes.append(f"Only the sheet '{sheet}' is used.")
        return ds
    names = matching_sheets(sheets)
    first = {normalise_name(c): c for c in sheets[names[0]].columns}
    tables = [sheets[n].rename(columns=lambda c: first[normalise_name(c)]).assign(sheet=n) for n in names]
    ds = _build_dataset(pd.concat(tables, ignore_index=True), filename)
    ds.notes.append(f"{len(names)} sheets with the same columns were combined: {', '.join(names)}.")
    if left := [n for n in sheets if n not in names]:
        ds.notes.append(f"Not included, because the columns differ: {', '.join(left)}.")
    return ds


def _build_dataset(table: pd.DataFrame, filename: str) -> Dataset:
    table, mapping = _standardise_columns(table)
    ds = Dataset(filename=filename, df=table, mapping=mapping)
    ds.currency = _detect_currency(table, mapping)

    if "order_date" in table:
        table["order_date"] = _parse_dates(table["order_date"], ds)
    for name in NUMERIC:
        if name in table:
            table[name] = _parse_numbers(name, table[name], ds)
    # Unmapped columns are converted only when they clearly hold numbers.
    for name in table.columns.difference(["order_date", "order_id", *NUMERIC]):
        numbers = _to_number(table[name])
        present = table[name].notna().sum()
        if name not in SYNONYMS and present and numbers.notna().sum() == present:
            table[name] = numbers
    return ds


def _read_table(raw: bytes, filename: str) -> pd.DataFrame:
    if not filename.lower().endswith(".csv"):
        raise DataLoadError("Please upload a CSV (.csv) or Excel (.xlsx) file.")
    if len(raw) > MAX_BYTES:
        raise DataLoadError("This file is larger than 50 MB. Please upload a smaller extract.")
    if not raw.strip():
        raise DataLoadError("This file is empty.")
    if b"\x00" in raw[:4096]:
        raise DataLoadError("This does not look like a text CSV file. Please export it as CSV and try again.")
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("cp1252", errors="replace")

    first_line = next(line for line in text.splitlines() if line.strip())
    delimiter = max(",;\t|", key=first_line.count)
    if delimiter not in first_line:
        raise DataLoadError("Only one column was found. A sales CSV needs a header row with several columns.")
    try:
        table = pd.read_csv(io.StringIO(text), sep=delimiter, dtype=str, skipinitialspace=True)
    except (pd.errors.ParserError, csv.Error, ValueError) as exc:
        raise DataLoadError(f"The CSV could not be read: {exc}") from exc
    table = table.dropna(how="all").reset_index(drop=True)
    if table.empty:
        raise DataLoadError("The file has column headers but no data rows.")
    return _strip(table)


def _strip(table: pd.DataFrame) -> pd.DataFrame:
    return table.apply(lambda col: col.str.strip())


def normalise_name(name: str) -> str:
    return re.sub(r"\W+", "_", str(name).lower().replace("%", " pct ")).strip("_") or "column"


def _match_score(name: str, standard: str) -> float:
    """How strongly a header suggests a standard column. 0 means no match."""
    options = (standard, *SYNONYMS[standard])
    if name == standard:
        return 4
    if name in options:
        return 3
    tokens = set(name.split("_"))
    # A multi-word header that contains a known one ("customer_order_date").
    if any(set(option.split("_")) <= tokens for option in options if "_" in option):
        return 2
    if standard == "order_date" and "date" in tokens:
        return 1.5
    close = max(difflib.SequenceMatcher(None, name, option).ratio() for option in options)
    return close if close >= 0.88 and len(name) > 4 else 0


def _standardise_columns(table: pd.DataFrame) -> tuple[pd.DataFrame, dict[str, str]]:
    originals = list(table.columns)
    names = [normalise_name(c) for c in originals]
    candidates = sorted(
        ((_match_score(name, standard), -i, standard) for i, name in enumerate(names) for standard in SYNONYMS),
        reverse=True,
    )
    chosen: dict[int, str] = {}
    for score, neg_i, standard in candidates:
        if score and -neg_i not in chosen and standard not in chosen.values():
            chosen[-neg_i] = standard

    final: list[str] = []
    for i, name in enumerate(names):
        new = chosen.get(i, name)
        if i not in chosen and new in SYNONYMS:
            new += "_2"
        while new in final:
            new += "_2"
        final.append(new)
    table.columns = final
    return table, {standard: originals[i] for i, standard in sorted(chosen.items())}


def _detect_currency(table: pd.DataFrame, mapping: dict[str, str]) -> str | None:
    text = ""
    for name in ("unit_price", "revenue"):
        if name in table:
            text += f" {normalise_name(mapping[name]).replace('_', ' ')} {mapping[name]} "
            text += " ".join(table[name].dropna().head(50))
    # "Rs1,999" has no word break between the unit and the number.
    text = re.sub(r"(?<=[a-z])(?=\d)", " ", text.lower())
    return next((symbol for pattern, symbol in CURRENCIES if re.search(pattern, text)), None)


def _parse_dates(col: pd.Series, ds: Dataset) -> pd.Series:
    # Drop a time part such as "2026-08-02 10:30" or "2026-08-02T10:30:00Z".
    text = col.str.replace(r"[T ]\d{1,2}:\d{2}.*$", "", regex=True)
    parsed = {fmt: pd.to_datetime(text, format=fmt, errors="coerce") for fmt in DATE_FORMATS}
    counts = {fmt: int(p.notna().sum()) for fmt, p in parsed.items()}
    ranked = sorted(DATE_FORMATS, key=lambda f: -counts[f])  # stable: day-first wins ties
    best = ranked[0]
    result = parsed[best]
    swapped = best.replace("%d", "#").replace("%m", "%d").replace("#", "%m")
    if swapped != best and counts.get(swapped) == counts[best] and counts[best]:
        ds.notes.append("Dates such as 03/04 could be read two ways. They were read as day/month/year.")
    for fmt in ranked[1:]:
        # Never fill gaps with the opposite day/month order: that would silently swap them.
        if counts[fmt] and fmt != swapped and result.isna().any():
            result = result.fillna(parsed[fmt])
    _count_invalid("order_date", col, result, ds)
    return result


def _to_number(col: pd.Series) -> pd.Series:
    text = col.astype("string").str.lower().str.replace(r"^\((.*)\)$", r"-\1", regex=True)
    text = text.str.replace(r"₹|\$|€|£|%|\s|rs\.?|inr|usd|eur|gbp", "", regex=True)
    if text.str.fullmatch(r"-?[\d.]*\d,\d{1,2}").any() and not text.str.contains(r"\.\d{1,2}$", regex=True).any():
        text = text.str.replace(".", "", regex=False).str.replace(",", ".", regex=False)  # 1.999,50
    numbers = pd.to_numeric(text.str.replace(",", "", regex=False), errors="coerce").astype("float64")
    return numbers.where(numbers.abs() != float("inf"))


def _parse_numbers(name: str, col: pd.Series, ds: Dataset) -> pd.Series:
    numbers = _to_number(col)
    _count_invalid(name, col, numbers, ds)
    if name == "discount":
        if col.str.contains("%", na=False).any() or numbers.max() > 1:
            numbers = numbers / 100
            ds.notes.append("Discounts were given as percentages and converted to fractions (10% becomes 0.10).")
    return numbers


def _count_invalid(name: str, before: pd.Series, after: pd.Series, ds: Dataset) -> None:
    invalid = int((before.notna() & after.isna()).sum())
    if invalid:
        ds.invalid_counts[name] = invalid
