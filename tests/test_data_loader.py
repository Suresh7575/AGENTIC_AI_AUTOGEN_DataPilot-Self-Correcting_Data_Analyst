import pandas as pd
import pytest

from core.data_loader import DataLoadError, load_csv


def test_valid_csv_maps_unfamiliar_columns(dataset):
    assert len(dataset.df) == 8
    assert dataset.mapping == {
        "order_date": "Txn Date", "region": "Zone", "category": "Dept",
        "product": "Item Name", "units": "Qty", "unit_price": "Rate", "discount": "Disc %",
    }


def test_currency_and_percent_text_become_numbers(dataset):
    assert dataset.df["unit_price"].tolist()[:2] == [100.0, 100.0]
    assert dataset.df["discount"].tolist()[1] == 0.25
    assert dataset.currency == "$"


def test_brief_column_names_map_to_themselves():
    ds = load_csv(b"order_date,region,category,product,units,unit_price,discount\n"
                  b"2026-08-02,South,Electronics,Earbuds X2,14,1999,0.10\n", "a.csv")
    assert all(k == v for k, v in ds.mapping.items()) and len(ds.mapping) == 7


@pytest.mark.parametrize("raw", [b"", b"   \n", b"\x89PNG\r\n\x1a\n\x00\x00\x00", b"just one line of prose\nand another\n"])
def test_invalid_files_are_rejected(raw):
    with pytest.raises(DataLoadError):
        load_csv(raw, "bad.csv")


def test_non_csv_extension_is_rejected(store_csv):
    with pytest.raises(DataLoadError, match="CSV"):
        load_csv(store_csv, "sales.pdf")


def test_header_only_file_is_empty_dataset():
    with pytest.raises(DataLoadError, match="no data rows"):
        load_csv(b"order_date,region,units\n", "empty.csv")


def test_day_first_dates_are_detected():
    ds = load_csv(b"date,units\n25/08/2025,1\n03/09/2025,2\n", "d.csv")
    assert ds.df["order_date"].dt.strftime("%Y-%m-%d").tolist() == ["2025-08-25", "2025-09-03"]


def test_month_first_dates_are_detected():
    ds = load_csv(b"date,units\n08/25/2025,1\n09/03/2025,2\n", "d.csv")
    assert ds.df["order_date"].dt.strftime("%Y-%m-%d").tolist() == ["2025-08-25", "2025-09-03"]


def test_ambiguous_dates_are_reported():
    ds = load_csv(b"date,units\n01/02/2025,1\n03/04/2025,2\n", "d.csv")
    assert any("day/month" in n for n in ds.notes)


def test_bad_dates_and_numbers_become_missing_not_crashes():
    ds = load_csv(b"order_date,units,unit_price\n2025-08-01,3,10\nnot a date,abc,20\n", "d.csv")
    assert pd.isna(ds.df["order_date"][1]) and pd.isna(ds.df["units"][1])
    assert ds.df["unit_price"].tolist() == [10, 20]
    assert ds.invalid_counts == {"order_date": 1, "units": 1}


def test_thousands_separators_and_negative_parentheses():
    ds = load_csv(b'order_date,units,unit_price\n2025-08-01,1,"Rs 1,999.50"\n2025-08-02,1,"(50)"\n', "d.csv")
    assert ds.df["unit_price"].tolist() == [1999.5, -50.0]
    assert ds.currency == "Rs"


def test_whole_number_discounts_are_scaled_to_fractions():
    ds = load_csv(b"order_date,units,unit_price,discount\n2025-08-01,1,10,15\n2025-08-01,1,10,0\n", "d.csv")
    assert ds.df["discount"].tolist() == [0.15, 0.0]
    assert any("discount" in n.lower() for n in ds.notes)


def test_semicolon_delimiter_and_cp1252():
    ds = load_csv("date;product;units\n2025-08-01;Café;3\n".encode("cp1252"), "d.csv")
    assert ds.df["product"][0] == "Café"


def test_unknown_columns_are_kept_with_clean_names():
    ds = load_csv(b"order_date,units,Sales Rep (Name)\n2025-08-01,1,Asha\n", "d.csv")
    assert "sales_rep_name" in ds.df.columns
