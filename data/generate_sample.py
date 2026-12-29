"""Creates data/sample_sales.csv: 12,480 synthetic orders for one year (same output every time).

The brief describes this dataset's columns and size but does not include the file, so these
rows are generated. Answers based on them will differ from the example figures in the brief.
"""

from pathlib import Path

import numpy as np
import pandas as pd

ROWS = 12_480
PRODUCTS = {  # product: (category, unit price in Rs, typical units per order, share of orders)
    "Earbuds X2": ("Electronics", 1999, 5, 0.13), "Smartwatch Lite": ("Electronics", 2999, 3, 0.10),
    "Power Bank 20K": ("Electronics", 1499, 3, 0.08), "Millet Mix 1kg": ("Grocery", 249, 22, 0.13),
    "Cold Pressed Oil 1L": ("Grocery", 389, 14, 0.11), "Cotton Kurta": ("Fashion", 899, 6, 0.12),
    "Denim Jacket": ("Fashion", 1799, 3, 0.07), "Steel Bottle 1L": ("Home", 549, 8, 0.14),
    "LED Desk Lamp": ("Home", 999, 4, 0.12),
}
REGIONS = {"North": 0.26, "South": 0.31, "East": 0.19, "West": 0.24}


def main() -> None:
    rng = np.random.default_rng(2026)
    names = list(PRODUCTS)
    days = pd.date_range("2025-12-01", "2026-11-30")
    df = pd.DataFrame({
        "order_date": rng.choice(days, ROWS),
        "region": rng.choice(list(REGIONS), ROWS, p=list(REGIONS.values())),
        "product": rng.choice(names, ROWS, p=[PRODUCTS[n][3] for n in names]),
    })
    df["category"] = df["product"].map(lambda n: PRODUCTS[n][0])
    df["units"] = rng.poisson(df["product"].map(lambda n: PRODUCTS[n][2])) + 1
    df["unit_price"] = df["product"].map(lambda n: PRODUCTS[n][1])
    df["discount"] = rng.choice([0, 0.05, 0.10, 0.15, 0.20], ROWS, p=[0.45, 0.2, 0.2, 0.1, 0.05])
    # The story in the data: two electronics products sell badly in the South in September 2026.
    slump = ((df["order_date"].dt.strftime("%Y-%m") == "2026-09") & (df["region"] == "South")
             & df["product"].isin(["Earbuds X2", "Smartwatch Lite"]))
    df.loc[slump, "units"] = (df.loc[slump, "units"] * 0.3).round().clip(lower=1).astype(int)
    df = df.sort_values("order_date", kind="stable")
    columns = ["order_date", "region", "category", "product", "units", "unit_price", "discount"]
    df[columns].to_csv(Path(__file__).with_name("sample_sales.csv"), index=False, date_format="%Y-%m-%d")


if __name__ == "__main__":
    main()
