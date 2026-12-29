"""A script that silently drops a few incomplete rows must not be approved."""

import pytest
from scripts import PLAN

from autogen_ext.models.replay import ReplayChatCompletionClient
from config.settings import Settings
from core.data_loader import load_csv
from core.reference import left_out_rows
from core.workflow import Outcome, run_analysis

ROWS = "".join(f"2025-08-{d:02},East,Tea,10,10\n2025-08-{d:02},West,Rice,30,10\n" for d in range(1, 21))
CSV = ("Date,Region,Category,Qty,Price\n" + ROWS + "not a date,East,Tea,2,10\n").encode()  # Tea 2,020; Rice 6,000


@pytest.fixture
def incomplete():
    return load_csv(CSV, "shop.csv")


def test_near_miss_is_explained(incomplete):
    problems = left_out_rows(incomplete, "ANSWER:\nTea earned Rs 2,000.\nTea: Rs 2,000\nRice: Rs 6,000")
    assert len(problems) == 1 and "Tea" in problems[0] and "date" in problems[0]


@pytest.mark.parametrize("output", ["Tea earned Rs 2,020.", "Tea earned Rs 1,200 in the first week.", "Tea and Rice: Rs 2,000", "Tea has 21 rows"])
def test_correct_or_filtered_figures_are_left_alone(incomplete, output):
    assert left_out_rows(incomplete, output) == []


def test_a_total_that_misses_rows_is_explained(incomplete):
    assert "Total revenue" in left_out_rows(incomplete, "Total revenue: Rs 8,000")[0]  # 8,020 with the undated order
    assert left_out_rows(incomplete, "Total revenue: Rs 8,020") == []


def test_currency_after_the_number_is_understood(incomplete):
    assert len(left_out_rows(incomplete, "Tea: 2000 Rs")) == 1


def test_complete_file_is_never_flagged(dataset):
    assert left_out_rows(dataset, "Garden: $645") == []


def test_scaled_amounts_allow_for_rounding():
    ds = load_csv(CSV.replace(b",10\n", b",1000\n"), "shop.csv")  # Tea is 2.02 L
    assert left_out_rows(ds, "Tea: Rs 2.0 L") == []


async def test_reviewer_cannot_approve_until_the_rows_are_back(incomplete, tmp_path):
    script = '''```python
import pandas as pd
df = pd.read_csv("sales_data.csv", parse_dates=["order_date"])
FILTER
top = (df["units"] * df["unit_price"]).groupby(df["category"]).sum()
print("ANSWER:")
print(f"Tea earned {money(top['Tea'])}.")
```'''
    client = ReplayChatCompletionClient([PLAN, script.replace("FILTER", 'df = df[df["order_date"].notna()]'),
                                         script.replace("FILTER", ""), "APPROVED"])
    items = [i async for i in run_analysis("How much did Tea earn?", incomplete, Settings(api_key="x"), tmp_path, model_client=client)]
    assert any(getattr(i, "status", "") == "feedback" for i in items)
    assert isinstance(items[-1], Outcome) and items[-1].approved and "2,020" in items[-1].answer.headline
