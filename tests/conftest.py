"""Shared fixtures. The dataset is written by hand for the tests: it is not the
project brief's sample, uses different column names, and every expected number
below can be checked on paper."""

import io

import pandas as pd
import pytest

from core.data_loader import load_csv

# Revenue: Garden Aug 200+300=500, Sep 100+50=150 (drop 350; West -250, East -100)
#          Toys   Aug 100+100=200, Sep 100+80=180  (drop 20)
STORE_CSV = b"""Txn Date,Zone,Dept,Item Name,Qty,Rate,Disc %
2025-08-03,East,Garden,Hose,2,$100.00,0%
2025-08-10,West,Garden,Rake,4,$100.00,25%
2025-08-15,East,Toys,Kite,5,$20.00,0%
2025-08-20,West,Toys,Robot,2,$50.00,0%
2025-09-04,East,Garden,Hose,1,$100.00,0%
2025-09-11,West,Garden,Rake,1,$100.00,50%
2025-09-15,East,Toys,Kite,5,$20.00,0%
2025-09-21,West,Toys,Robot,2,$50.00,20%
"""


@pytest.fixture
def store_csv() -> bytes:
    return STORE_CSV


@pytest.fixture
def dataset():
    return load_csv(STORE_CSV, "store_orders.csv")


@pytest.fixture
def workbook() -> bytes:
    """The same orders as an Excel file: one sheet per month with real dates, plus notes and targets."""
    orders = pd.read_csv(io.BytesIO(STORE_CSV), parse_dates=["Txn Date"])
    orders["Rate"] = orders["Rate"].str.strip("$").astype(float)
    orders = orders.rename(columns={"Rate": "Rate ($)"})
    out = io.BytesIO()
    with pd.ExcelWriter(out) as writer:
        pd.DataFrame(["Prepared by the store"]).to_excel(writer, sheet_name="Notes", index=False, header=False)
        orders[:4].to_excel(writer, sheet_name="Aug", index=False, startrow=2)  # blank rows above the table
        orders[4:].to_excel(writer, sheet_name="Sep", index=False)
        pd.DataFrame({"Zone": ["East", "West"], "Target": [500, 600]}).to_excel(writer, sheet_name="Targets", index=False)
    return out.getvalue()
