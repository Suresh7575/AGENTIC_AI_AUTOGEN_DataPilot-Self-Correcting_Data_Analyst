"""Calculations: the reference figures and the reproducibility of analysis.py."""

import subprocess
import sys

import pytest
from scripts import GOOD, PLAN

from autogen_ext.models.replay import ReplayChatCompletionClient
from config.settings import Settings
from core.data_loader import load_csv
from core.quality_gate import find_problems, parse_answer
from core.reference import build_reference, with_revenue
from core.workflow import Outcome, run_analysis
from sandbox.executor import ExecutionResult


def test_revenue_formula(dataset):
    assert with_revenue(dataset.df)["revenue"].tolist() == [200, 300, 100, 100, 100, 50, 100, 80]


def test_category_and_region_aggregation(dataset):
    rev = with_revenue(dataset.df)
    assert rev.groupby("category")["revenue"].sum().to_dict() == {"Garden": 650, "Toys": 380}
    assert rev.groupby("region")["revenue"].sum().to_dict() == {"East": 500, "West": 530}


def test_reference_lists_month_by_category(dataset):
    text = build_reference(dataset)
    assert "1,030" in text and "Garden" in text and "2025-09" in text


def test_reference_covers_the_months_named_in_the_question():
    rows = "".join(f"2026-{m:02d}-01,East,Toys,{m},10\n" for m in range(1, 13))
    ds = load_csv(("order_date,region,category,units,unit_price\n" + rows).encode(), "y.csv")
    text = build_reference(ds, "Which category fell in March vs Feb?")
    assert "2026-03 / Toys / East: 30" in text and "2026-02 / Toys / East: 20" in text
    assert "2026-12 / Toys / East" not in text
    assert "2026-12 / Toys / East" in build_reference(ds, "What may happen?")  # "may" is not a month here


def test_reference_covers_a_category_split_by_region(dataset):
    text = build_reference(dataset, "Which region contributed most to that category?")
    assert "Garden / West: 350" in text and "Garden / East: 300" in text


def test_reference_without_revenue_columns_does_not_crash(dataset):
    dataset.df = dataset.df.drop(columns=["unit_price"])
    assert "cannot be calculated" in build_reference(dataset)


def test_parse_answer_sections():
    a = parse_answer("noise\nANSWER:\nGarden fell.\n\nWHERE IT CAME FROM:\nWest.\nSUGGESTED NEXT QUESTION:\nWhy?")
    assert (a.headline, a.details, a.next_question) == ("Garden fell.", "West.", "Why?")
    assert parse_answer("nothing here") is None


def chart(**kw):
    axes = {"title": "Revenue by region", "xlabel": "Region", "ylabel": "Revenue ($)", "xticks": [], "yticks": [],
            "legend": [], "series": 1} | kw
    return {"file": "c.png", "suptitle": "", "axes": [axes]}


@pytest.mark.parametrize("bad,word", [({"title": ""}, "title"), ({"xlabel": ""}, "x-axis"), ({"ylabel": ""}, "y-axis"),
                                      ({"ylabel": "Revenue"}, "currency"), ({"series": 3}, "legend")])
def test_chart_problems_are_found(bad, word):
    result = ExecutionResult("", True, "ANSWER: x", charts=[chart(**bad)])
    assert any(word in p for p in find_problems(result, "$"))


def test_good_chart_and_answer_have_no_problems():
    assert find_problems(ExecutionResult("", True, "ANSWER: 5 orders", charts=[chart()]), "$") == []


def test_a_percentage_axis_needs_no_currency():
    result = ExecutionResult("", True, "ANSWER: 50%", charts=[chart(title="Share of revenue", ylabel="Percentage of revenue (%)")])
    assert find_problems(result, "$") == []


def test_missing_answer_and_nan_are_problems():
    assert find_problems(ExecutionResult("", True, "hello"), "$")
    assert find_problems(ExecutionResult("", True, "ANSWER: revenue was $nan"), "$")


@pytest.mark.parametrize("raw", ["Split: {'Toys': 5.0}", "Total np.float64(5909.5)", "region\nEast 5\nName: revenue, dtype: float64",
                                 "Cold drinks    5909.55"])
def test_raw_python_output_is_not_business_language(raw):
    problems = find_problems(ExecutionResult("", True, f"ANSWER: Toys led.\nWHERE IT CAME FROM:\n{raw}"), "$")
    assert any("raw Python" in p for p in problems)


async def test_downloaded_analysis_reproduces_the_answer(dataset, tmp_path):
    client = ReplayChatCompletionClient([PLAN, GOOD, "APPROVED"])
    async for item in run_analysis("q", dataset, Settings(api_key="t"), tmp_path / "out", model_client=client):
        pass
    assert isinstance(item, Outcome) and item.approved
    before = (tmp_path / "out" / "region_breakdown.png").read_bytes()
    # Run the saved file the way a user would: plain Python, no sandbox, no DataPilot.
    rerun = subprocess.run([sys.executable, "analysis.py"], cwd=tmp_path / "out", capture_output=True, text=True)
    assert rerun.returncode == 0, rerun.stderr
    assert rerun.stdout.strip() == item.result.stdout.strip()
    assert (tmp_path / "out" / "region_breakdown.png").read_bytes() == before
