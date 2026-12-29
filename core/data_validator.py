"""Explain, in plain language, what an uploaded dataset can and cannot answer."""

from __future__ import annotations

from dataclasses import dataclass, field

from pandas.api.types import is_numeric_dtype

from core.data_loader import Dataset

EXPECTED = ("order_date", "region", "category", "product", "units", "unit_price", "discount")
NEEDED_FOR = {
    "order_date": "monthly trends and period comparisons",
    "region": "region breakdowns",
    "category": "category breakdowns",
    "product": "product rankings",
    "discount": "discount questions (revenue will be units x unit price)",
}


@dataclass
class QualityReport:
    errors: list[str] = field(default_factory=list)      # analysis is not possible
    warnings: list[str] = field(default_factory=list)    # analysis is possible, with care
    missing_columns: list[str] = field(default_factory=list)
    missing_values: dict[str, int] = field(default_factory=dict)
    duplicate_rows: int = 0
    can_compute_revenue: bool = False

    @property
    def can_analyse(self) -> bool:
        return not self.errors


def validate(ds: Dataset) -> QualityReport:
    df = ds.df
    report = QualityReport(
        missing_columns=[c for c in EXPECTED if c not in df],
        missing_values={c: int(n) for c, n in df.isna().sum().items() if n},
        duplicate_rows=int(df.duplicated().sum()),
        can_compute_revenue="revenue" in df or {"units", "unit_price"} <= set(df.columns),
    )
    if not any(is_numeric_dtype(df[c]) and df[c].notna().any() for c in df):
        report.errors.append("No numeric column (such as units, price or sales amount) was found, "
                             "so there is nothing to calculate.")
    if not report.can_compute_revenue:
        report.warnings.append("Revenue cannot be calculated. It needs a units column and a unit price column, "
                               "or a ready-made revenue column.")
    for name, purpose in NEEDED_FOR.items():
        if name in report.missing_columns:
            report.warnings.append(f"No {name.replace('_', ' ')} column was found. It is needed for {purpose}.")
    for name, count in ds.invalid_counts.items():
        kind = "date" if name == "order_date" else "number"
        report.warnings.append(f"{count:,} value(s) in '{ds.mapping.get(name, name)}' are not a valid {kind} "
                               "and are treated as missing.")
    if report.duplicate_rows:
        report.warnings.append(f"{report.duplicate_rows:,} fully duplicated row(s) found. They are kept.")
    for name in ("units", "unit_price"):
        if name in df and (negatives := int((df[name] < 0).sum())):
            report.warnings.append(f"{negatives:,} negative value(s) in '{name}'. These may be returns.")
    if "discount" in df and (bad := int(((df["discount"] < 0) | (df["discount"] > 1)).sum())):
        report.warnings.append(f"{bad:,} discount(s) are below 0% or above 100%.")
    return report
