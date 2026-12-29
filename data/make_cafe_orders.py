"""Creates data/cafe_orders.csv, a second dataset that shares nothing with the sample:
different business, column names, currency, date style and number formats, plus a few bad values.
"""

from pathlib import Path

import numpy as np
import pandas as pd

ITEMS = {"Latte": ("Hot drinks", 4.5), "Cold Brew": ("Cold drinks", 5.0), "Iced Tea": ("Cold drinks", 3.5),
         "Croissant": ("Bakery", 3.25), "Bagel": ("Bakery", 2.75)}


def main() -> None:
    rng = np.random.default_rng(7)
    days = pd.date_range("2024-04-01", "2024-07-31")
    rows = 900
    items = rng.choice(list(ITEMS), rows)
    dates = pd.Series(rng.choice(days, rows)).sort_values(ignore_index=True)
    qty = rng.integers(1, 9, rows)
    # Cold drinks fall away at the Harbour branch in July.
    cold = np.array([ITEMS[i][0] == "Cold drinks" for i in items])
    branch = rng.choice(["Harbour", "Old Town", "Station"], rows, p=[0.45, 0.3, 0.25])
    qty = np.where(cold & (branch == "Harbour") & (dates.dt.month == 7), 1, qty)
    df = pd.DataFrame({
        "Invoice Date": dates.dt.strftime("%d/%m/%Y"), "Branch": branch,
        "Product Line": [ITEMS[i][0] for i in items], "Item Name": items, "Qty Sold": qty.astype(str),
        "Price Each": [f"${ITEMS[i][1]:.2f}" for i in items],
        "Disc %": rng.choice(["0%", "10%", "20%"], rows, p=[0.7, 0.2, 0.1]),
    })
    df.loc[10, "Invoice Date"] = "unknown"
    df.loc[20, "Qty Sold"] = "n/a (spilled)"
    df.loc[30, "Branch"] = None
    df.to_csv(Path(__file__).with_name("cafe_orders.csv"), index=False)


if __name__ == "__main__":
    main()
