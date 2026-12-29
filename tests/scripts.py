"""Model replies used by the tests. Only the model's text is scripted: AutoGen's team,
the sandbox run, the errors, the charts and the numbers are all real."""

PLAN = "1. Compute revenue.\n2. Compare August and September by category.\n3. Break the drop down by region."

# Genuinely broken: the dataset has no 'revenue' column, so pandas raises KeyError.
BROKEN = '''Here is the analysis.
```python
import pandas as pd
df = pd.read_csv("sales_data.csv", parse_dates=["order_date"])
print("ANSWER: " + df.groupby("category")["revenue"].sum().idxmax())
```'''

_BODY = '''
import pandas as pd
import matplotlib.pyplot as plt
df = pd.read_csv("sales_data.csv", parse_dates=["order_date"])
df["revenue"] = df["units"] * df["unit_price"] * (1 - df["discount"].fillna(0))
df["month"] = df["order_date"].dt.strftime("%Y-%m")
prev, last = sorted(df["month"].unique())[-2:]
cat = df.pivot_table(index="category", columns="month", values="revenue", aggfunc="sum", fill_value=0)
drop = cat[prev] - cat[last]
worst = drop.idxmax()
reg = df[df["category"] == worst].pivot_table(index="region", columns="month", values="revenue", aggfunc="sum", fill_value=0)
reg_drop = (reg[prev] - reg[last]).sort_values(ascending=False)
fig, ax = plt.subplots()
cat[[prev, last]].plot.bar(ax=ax, rot=0)
ax.set(title="Revenue by category", xlabel="Category", ylabel="Revenue ($)")
fig.savefig("category_trend.png")
fig, ax = plt.subplots()
ax.bar(reg_drop.index, reg_drop.values)
ax.set_title(f"{worst}: revenue drop by region")
LABELS
fig.savefig("region_breakdown.png")
print("ANSWER:")
print(f"{worst} had the biggest drop: {money(cat.loc[worst, prev])} to {money(cat.loc[worst, last])}.")
print("WHERE IT CAME FROM:")
print(f"{reg_drop.index[0]} caused {money(reg_drop.iloc[0])} of the {money(drop[worst])} drop ({reg_drop.iloc[0] / drop[worst]:.0%}).")
print("SUGGESTED NEXT QUESTION:")
print(f"Did discounts on {worst} change?")
'''
NO_LABELS = "FIXED: revenue is now created first.\n```python" + _BODY.replace("LABELS", "") + "```"
GOOD = ("FIXED: axis labels and units added.\n```python"
        + _BODY.replace("LABELS", 'ax.set_xlabel("Region")\nax.set_ylabel("Revenue drop ($)")') + "```")

SIMPLE = '''```python
import pandas as pd
df = pd.read_csv("sales_data.csv")
df["revenue"] = df["units"] * df["unit_price"] * (1 - df["discount"])
top = df.groupby("region")["revenue"].sum()
print("ANSWER:")
print(f"{top.idxmax()} contributed most: {money(top.max())}.")
```'''
