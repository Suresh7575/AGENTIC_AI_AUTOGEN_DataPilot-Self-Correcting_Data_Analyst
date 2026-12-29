from core.data_loader import load_csv
from core.data_validator import validate


def test_clean_dataset_has_no_errors(dataset):
    report = validate(dataset)
    assert report.can_analyse and not report.missing_columns and report.can_compute_revenue


def test_missing_columns_are_explained():
    report = validate(load_csv(b"order_date,units\n2025-08-01,1\n", "d.csv"))
    assert "unit_price" in report.missing_columns
    assert not report.can_compute_revenue
    assert any("revenue" in w.lower() for w in report.warnings)


def test_existing_revenue_column_is_enough():
    report = validate(load_csv(b"order_date,Total Sales\n2025-08-01,100\n", "d.csv"))
    assert report.can_compute_revenue


def test_no_numeric_column_blocks_analysis():
    report = validate(load_csv(b"region,product\nEast,Hose\n", "d.csv"))
    assert not report.can_analyse and report.errors


def test_quality_counts():
    raw = (b"order_date,region,units,unit_price\n2025-08-01,East,1,10\n2025-08-01,East,1,10\n"
           b"oops,,-2,10\n")
    report = validate(load_csv(raw, "d.csv"))
    assert report.duplicate_rows == 1
    assert report.missing_values["region"] == 1
    text = " ".join(report.warnings)
    assert "date" in text and "negative" in text
