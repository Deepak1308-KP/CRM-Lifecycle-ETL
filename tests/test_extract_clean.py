from datetime import date

import pandas as pd

from src.clean import (
    clean_tables,
    normalize_country,
    normalize_email,
    normalize_phone,
    parse_amount,
    parse_date,
    report_cleaning_counts,
)
from src.extract import SOURCE_FILES, extract_all


def test_email_valid_invalid_and_missing():
    assert normalize_email("  Person@Example.COM ") == ("person@example.com", None)
    value, reason = normalize_email("bad@@example.com")
    assert pd.isna(value)
    assert reason == "Invalid email format"
    value, reason = normalize_email("  ")
    assert pd.isna(value)
    assert reason is None


def test_phone_normalization_and_invalid_phone():
    assert normalize_phone(" +91 (987) 654-3210 ") == ("+919876543210", None)
    value, reason = normalize_phone("12345")
    assert pd.isna(value)
    assert "fewer than 7 digits" in reason
    assert normalize_phone("") == (pd.NA, None)


def test_date_parsing_supported_formats_and_invalid_value():
    assert parse_date("2026-11-16")[0] == pd.Timestamp("2026-11-16")
    assert parse_date("16/11/2026")[0] == pd.Timestamp("2026-11-16")
    assert parse_date("16-Nov-2026")[0] == pd.Timestamp("2026-11-16")
    value, reason = parse_date("2026-02-30")
    assert pd.isna(value)
    assert reason == "Invalid or unsupported date format"


def test_amount_parsing_currency_commas_and_invalid_value():
    assert parse_amount("$120,000.50") == (120000.50, None)
    assert parse_amount("24000") == (24000.0, None)
    value, reason = parse_amount("$12x")
    assert pd.isna(value)
    assert reason == "Invalid currency amount"
    assert pd.isna(parse_amount("$12,3")[0])


def test_country_alias_normalization():
    assert normalize_country(" IN ") == "India"
    assert normalize_country("india") == "India"
    assert normalize_country("UK") == "United Kingdom"
    assert normalize_country("United Kingdom") == "United Kingdom"
    assert normalize_country("US") == "United States"
    assert normalize_country("USA") == "United States"
    assert normalize_country("Germany") == "Germany"
    assert pd.isna(normalize_country(" "))


def test_cleaning_preserves_source_id_original_values_and_missing_email():
    source = {
        "leads.csv": pd.DataFrame(
            [
                {
                    "lead_id": "L0001",
                    "email": " Person@Example.COM ",
                    "phone": "(123) 555-4567",
                    "country": "US",
                    "company_size": "25",
                    "created_date": "2026-11-01",
                },
                {
                    "lead_id": "L0002",
                    "email": " ",
                    "phone": "12345",
                    "country": "India",
                    "company_size": "",
                    "created_date": "2026-11-02",
                },
            ],
            dtype=str,
        )
    }

    cleaned, rejects = clean_tables(source, as_of_date=date(2026, 11, 16))
    leads = cleaned["leads.csv"]

    assert leads.loc[0, "lead_id"] == "L0001"
    assert leads.loc[0, "lead_id_original"] == "L0001"
    assert leads.loc[0, "email"] == "person@example.com"
    assert leads.loc[0, "email_original"] == " Person@Example.COM "
    assert leads.loc[0, "country"] == "United States"
    assert len(leads) == 2
    assert pd.isna(leads.loc[1, "email"])
    assert "L0002" in set(rejects["source_record_id"])
    assert set(rejects.loc[rejects["source_record_id"] == "L0002", "field_name"]) == {"phone"}
    assert set(rejects.columns) == {
        "source_file",
        "source_record_id",
        "field_name",
        "original_value",
        "rejection_reason",
    }


def test_extract_all_reads_every_source_as_text(tmp_path):
    for filename in SOURCE_FILES:
        (tmp_path / filename).write_text("source_id,value\n001,10\n", encoding="utf-8")

    tables = extract_all(tmp_path)
    assert list(tables) == list(SOURCE_FILES)
    assert all(frame.iloc[0, 0] == "001" for frame in tables.values())
    assert all(
        all(isinstance(value, str) for value in frame.iloc[0].tolist())
        for frame in tables.values()
    )


def test_count_report_keeps_rows_and_counts_rejected_fields():
    source = {"tickets.csv": pd.DataFrame([{"ticket_id": "T1", "opened_date": "bad-date"}])}
    cleaned, rejects = clean_tables(source)
    report = report_cleaning_counts(source, cleaned, rejects)
    assert report.loc[0, "input_rows"] == 1
    assert report.loc[0, "cleaned_rows"] == 1
    assert report.loc[0, "rejected_field_count"] == 1


def test_future_activity_is_retained_and_flagged_as_of_date():
    source = {
        "activities.csv": pd.DataFrame(
            [
                {"activity_id": "A1", "lead_id": "L1", "activity_type": "call", "activity_date": "2026-11-16"},
                {"activity_id": "A2", "lead_id": "L1", "activity_type": "call", "activity_date": "2026-11-17"},
            ],
            dtype=str,
        )
    }
    cleaned, rejects = clean_tables(source, as_of_date=date(2026, 11, 16))
    activities = cleaned["activities.csv"]
    assert len(activities) == 2
    assert activities["is_future_as_of_date"].tolist() == [False, True]
    assert rejects.empty
