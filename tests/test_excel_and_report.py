"""Excel files with several sheets, and the one-page PDF report."""

import io
import re

import matplotlib
import pandas as pd
import pytest

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

from core.data_loader import ALL_SHEETS, DataLoadError, load_excel, matching_sheets, read_sheets
from core.quality_gate import find_problems
from core.reference import confirmed_figures, false_drops, ignored_discount, with_revenue, wrong_top_drop
from sandbox.executor import ExecutionResult
from utils.report import build_pdf


def test_sheets_without_a_table_are_skipped(workbook):
    sheets = read_sheets(workbook, "s.xlsx")
    assert list(sheets) == ["Aug", "Sep", "Targets"] and matching_sheets(sheets) == ["Aug", "Sep"]


def test_combined_sheets_equal_the_csv(workbook, dataset):
    ds = load_excel(read_sheets(workbook, "s.xlsx"), "s.xlsx", ALL_SHEETS)
    columns = ["order_date", "region", "category", "product", "units", "unit_price", "discount"]
    pd.testing.assert_frame_equal(ds.df[columns], dataset.df[columns])
    assert ds.currency == "$" and ds.df["sheet"].tolist() == ["Aug"] * 4 + ["Sep"] * 4
    assert any("Targets" in n for n in ds.notes)


def test_one_sheet_can_be_used_alone(workbook):
    ds = load_excel(read_sheets(workbook, "s.xlsx"), "s.xlsx", "Sep")
    assert with_revenue(ds.df)["revenue"].sum() == 330


def test_workbook_without_data_is_rejected():
    out = io.BytesIO()
    pd.DataFrame().to_excel(out)
    with pytest.raises(DataLoadError, match="No sheet"):
        read_sheets(out.getvalue(), "e.xlsx")


def png() -> bytes:
    fig, ax = plt.subplots(figsize=(9, 5))
    ax.plot([1, 2])
    out = io.BytesIO()
    fig.savefig(out)
    plt.close(fig)
    return out.getvalue()


@pytest.mark.parametrize("lines", [1, 200])
def test_report_is_always_one_page(lines):
    pdf = build_pdf("Which <region> & why?", "Garden fell to ₹150.", "West: $250\n" * lines, "Why?", [png(), png()], "a.csv", "Checked.")
    assert pdf.startswith(b"%PDF") and len(re.findall(rb"/Type\s*/Page\b", pdf)) == 1
    assert len(re.findall(rb"/Subtype\s*/Image", pdf)) >= 1


def test_figures_are_confirmed_only_when_they_match(dataset):
    q = "September vs August"
    assert "2025-08 / Garden" in confirmed_figures(dataset, q, "Garden earned $500 in August")
    assert "Not in the reference list: $501" in confirmed_figures(dataset, q, "Garden earned $501 in August")


def test_discount_figures_are_confirmed(dataset):
    text = confirmed_figures(dataset, "Did discounts change in September vs August?", "Garden: 12.5% in August")
    assert "12.5% is the correct figure for: Average discount" in text  # (0% + 25%) / 2


DROP = "Which category had the biggest revenue drop in September vs August, and which region caused most of it?"


def test_a_right_drop_answer_passes_every_check(dataset):
    out = "Garden had the biggest drop: $500 to $150.\nWest caused $250 of the $350 drop (71%)."
    assert false_drops(dataset, DROP, out) == [] and wrong_top_drop(dataset, DROP, out) == []


def test_revenue_presented_as_a_drop_is_refused(dataset):
    out = "Garden had the biggest drop: $500 to $150.\nWest caused $300 of the $350 drop."  # $300 is West in August
    assert "not the drop in West" in false_drops(dataset, DROP, out)[0]


def test_the_whole_drop_cannot_be_given_to_one_region(dataset):
    assert "not the drop in West" in false_drops(dataset, DROP, "Garden had the biggest drop.\nWest caused $350 of the $350 drop.")[0]


def test_an_increase_presented_as_a_drop_is_refused(dataset):
    dataset.df.loc[6, "units"] = 20  # Toys now rise from 200 to 480
    assert "increase" in false_drops(dataset, DROP, "Toys had the biggest drop of $280.")[0]


@pytest.mark.parametrize("out,word", [("Toys had the biggest drop.", "Toys does not"),
                                      ("Garden had the biggest drop.\nEast caused most of it.", "East did not")])
def test_the_wrong_winner_is_refused(dataset, out, word):
    assert word in wrong_top_drop(dataset, DROP, out)[0]


def test_ranking_is_not_checked_for_a_part_of_the_data(dataset):
    assert wrong_top_drop(dataset, "Which category fell most in East, September vs August?", "Toys had the biggest drop.") == []


def test_price_questions_do_not_need_the_discount(dataset):
    assert ignored_discount(dataset, 'pd.read_csv("sales_data.csv")["unit_price"].mean()') == []
    assert ignored_discount(dataset, 'df["revenue"] = df["units"] * df["unit_price"]')


def test_an_answer_needs_figures():
    assert any("no figures" in p for p in find_problems(ExecutionResult("", True, "ANSWER: The report was generated."), "$"))
    assert find_problems(ExecutionResult("", True, "ANSWER: The region column is missing."), "$") == []


@pytest.mark.parametrize("text,bad", [("Revenue was 898.50", True), ("Revenue was $898.50", False),
                                      ("Revenue fell from 1,200 to 900", True), ("The share of revenue was 45.5%", False)])
def test_money_without_a_currency_is_a_problem(text, bad):
    assert bool(find_problems(ExecutionResult("", True, f"ANSWER: {text}"), "$")) is bad
