"""Figures for the dashboard, calculated directly from the uploaded file. No model is involved."""

from __future__ import annotations

from dataclasses import dataclass, field

import pandas as pd

from core.data_loader import Dataset
from core.data_validator import QualityReport
from core.reference import with_revenue
from utils.chart_generator import format_money

BREAKDOWNS = ("category", "region", "product")


@dataclass
class Overview:
    records: int
    columns: int
    missing: int
    duplicates: int
    issues: int
    total: str | None = None                               # total revenue, ready to show
    trend: pd.DataFrame | None = None                      # month, revenue
    breakdowns: dict[str, pd.DataFrame] = field(default_factory=dict)  # name, revenue; largest first
    facts: list[tuple[str, dict]] = field(default_factory=list)        # text key and its values


def overview(ds: Dataset, report: QualityReport, currency: str = "Rs") -> Overview:
    currency = ds.currency or currency
    result = Overview(len(ds.df), len(ds.df.columns), sum(report.missing_values.values()), report.duplicate_rows,
                      len(report.errors) + len(report.warnings))
    df = with_revenue(ds.df)
    if "revenue" in df and df["revenue"].notna().any():
        total = df["revenue"].sum()
        result.total = format_money(total, currency)
        for name in BREAKDOWNS:
            if name in df and df[name].nunique() > 1:
                table = df.groupby(name)["revenue"].sum().sort_values(ascending=False).head(8)
                result.breakdowns[name] = table.rename_axis("name").reset_index()
                if name != "product" and total > 0:
                    result.facts.append((f"fact_{name}", {"name": str(table.index[0]), "share": f"{table.iloc[0] / total:.0%}",
                                                          "amount": format_money(table.iloc[0], currency)}))
        if ds.date_range:
            months = df.groupby(df["order_date"].dt.strftime("%Y-%m"))["revenue"].sum()
            if len(months) > 1:
                result.trend = months.rename_axis("month").reset_index()
                result.facts.append(("fact_month", {"name": pd.Timestamp(months.idxmax()).strftime("%b %Y"),
                                                    "amount": format_money(months.max(), currency)}))
    result.facts.append(("fact_missing", {"count": f"{result.missing:,}"}) if result.missing else ("fact_complete", {}))
    return result
