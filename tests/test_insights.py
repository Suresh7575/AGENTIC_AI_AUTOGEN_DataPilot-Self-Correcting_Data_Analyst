"""Dashboard figures, checked against the hand-calculated totals in conftest.py."""

import pytest

from core.data_loader import load_csv
from core.data_validator import validate
from core.insights import format_money, overview


def test_overview_matches_hand_calculated_totals(dataset):
    o = overview(dataset, validate(dataset))
    assert (o.records, o.missing, o.duplicates) == (8, 0, 0)
    assert dict(o.trend.itertuples(index=False)) == {"2025-08": 700, "2025-09": 330}
    assert dict(o.breakdowns["category"].itertuples(index=False)) == {"Garden": 650, "Toys": 380}
    facts = dict(o.facts)
    assert facts["fact_category"] == {"name": "Garden", "amount": "$650", "share": "63%"}
    assert facts["fact_month"] == {"name": "Aug 2025", "amount": "$700"}
    assert "fact_complete" in facts


def test_missing_values_are_counted_not_guessed():
    ds = load_csv(b"Date,Region,Qty,Price\n2025-01-01,East,2,10\n2025-01-02,,x,10\n", "a.csv")
    o = overview(ds, validate(ds))
    assert o.missing == 2 and dict(o.facts)["fact_missing"] == {"count": "2"}


def test_file_without_revenue_has_no_charts():
    ds = load_csv(b"Region,Qty\nEast,2\nWest,3\n", "a.csv")
    o = overview(ds, validate(ds))
    assert o.trend is None and not o.breakdowns


@pytest.mark.parametrize("value, currency, text", [
    (3519462, "Rs", "Rs 35.2 L"), (12500000, "₹", "₹1.2 Cr"), (5910, "$", "$5,910"), (-2500000, "$", "-$2.5M")])
def test_money_matches_the_format_used_in_answers(value, currency, text):
    assert format_money(value, currency) == text


def test_charts_use_the_same_figures_as_the_text():
    from ui.components import chart_values
    import pandas as pd
    amount, table = chart_values(pd.DataFrame({"name": ["A", "B"], "revenue": [38460000.0, 900000.0]}), "name", "Rs", "en")
    assert amount == "Revenue (Rs Cr)"
    assert f"{table[amount][0]:.1f}" == "3.8" == format_money(38460000, "Rs")[3:6]
