"""Field-level cleaning and validation for CRM CSV extracts."""

from datetime import date, datetime
import re
from typing import Mapping

import pandas as pd

from src.config import DEFAULT_BUSINESS_AS_OF_DATE, load_settings


REJECT_COLUMNS = [
    "source_file",
    "source_record_id",
    "field_name",
    "original_value",
    "rejection_reason",
]

ID_COLUMNS = {
    "leads.csv": "lead_id",
    "activities.csv": "activity_id",
    "opportunities.csv": "opp_id",
    "orders.csv": "order_id",
    "tickets.csv": "ticket_id",
}

DATE_COLUMNS = {
    "leads.csv": ("created_date",),
    "activities.csv": ("activity_date",),
    "opportunities.csv": ("close_date",),
    "orders.csv": ("order_date", "contract_end_date"),
    "tickets.csv": ("opened_date",),
}

CATEGORY_COLUMNS = {
    "leads.csv": ("source", "industry", "lead_status"),
    "activities.csv": ("activity_type",),
    "opportunities.csv": ("stage",),
    "tickets.csv": ("status", "severity"),
}

KNOWN_COUNTRIES = {
    "in": "India",
    "india": "India",
    "uk": "United Kingdom",
    "united kingdom": "United Kingdom",
    "us": "United States",
    "usa": "United States",
    "united states": "United States",
}

EMAIL_PATTERN = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")
CURRENCY_PATTERN = re.compile(
    r"^\$?[+-]?(?:\d+|\d{1,3}(?:,\d{3})+)(?:\.\d+)?$"
)
DATE_FORMATS = ("%Y-%m-%d", "%d/%m/%Y", "%d-%b-%Y")
ALLOWED_CATEGORIES = {
    "lead_status": {"new", "working", "qualified", "converted", "lost", "disqualified"},
    "activity_type": {"web_visit", "email_open", "form_submit", "call", "meeting", "demo_request"},
    "stage": {"qualification", "proposal", "negotiation", "closed won", "closed lost"},
    "status": {"open", "pending", "escalated", "closed"},
    "severity": {"low", "medium", "high"},
}


def _is_missing(value: object) -> bool:
    return value is None or pd.isna(value) or str(value).strip() == ""


def _reject(
    rejects: list[dict[str, str]],
    source_file: str,
    source_record_id: str,
    field_name: str,
    original_value: object,
    reason: str,
) -> None:
    rejects.append(
        {
            "source_file": source_file,
            "source_record_id": source_record_id,
            "field_name": field_name,
            "original_value": "" if original_value is None else str(original_value),
            "rejection_reason": reason,
        }
    )


def _record_id(row: pd.Series, id_column: str, row_number: int) -> str:
    value = row.get(id_column, "")
    return str(value).strip() if not _is_missing(value) else f"row:{row_number}"


def normalize_email(value: object) -> tuple[object, str | None]:
    """Trim/lowercase an email, preserving blank input as a nullable value."""
    if _is_missing(value):
        return pd.NA, None
    normalized = str(value).strip().lower()
    if not EMAIL_PATTERN.fullmatch(normalized):
        return pd.NA, "Invalid email format"
    return normalized, None


def normalize_phone(value: object) -> tuple[object, str | None]:
    """Normalize punctuation without inferring digits or a country prefix."""
    if _is_missing(value):
        return pd.NA, None
    original = str(value).strip()
    digits = re.sub(r"\D", "", original)
    if len(digits) < 7:
        return pd.NA, "Phone has fewer than 7 digits and is unusable"
    prefix = "+" if original.startswith("+") else ""
    return prefix + digits, None


def parse_date(value: object) -> tuple[object, str | None]:
    """Parse supported date forms; preserve invalid nonblank values as rejects."""
    if _is_missing(value):
        return pd.NaT, None
    text = str(value).strip()
    for fmt in DATE_FORMATS:
        try:
            return pd.Timestamp(datetime.strptime(text, fmt)), None
        except (ValueError, TypeError):
            continue
    return pd.NaT, "Invalid or unsupported date format"


def parse_amount(value: object) -> tuple[object, str | None]:
    """Parse a plain or dollar-formatted amount into a numeric value."""
    if _is_missing(value):
        return float("nan"), None
    original = str(value).strip()
    normalized = original.replace(" ", "")
    if not CURRENCY_PATTERN.fullmatch(normalized):
        return float("nan"), "Invalid currency amount"
    try:
        return float(normalized.replace("$", "").replace(",", "")), None
    except ValueError:
        return float("nan"), "Invalid currency amount"


def normalize_country(value: object) -> object:
    """Normalize the specified country aliases and trim other country values."""
    if _is_missing(value):
        return pd.NA
    trimmed = str(value).strip()
    return KNOWN_COUNTRIES.get(trimmed.casefold(), trimmed)


def _normalize_category(value: object, field_name: str) -> object:
    if _is_missing(value):
        return pd.NA
    trimmed = str(value).strip()
    if field_name == "activity_type":
        return trimmed.lower()
    return trimmed.title()


def _clean_integer(value: object) -> tuple[object, str | None]:
    if _is_missing(value):
        return pd.NA, None
    text = str(value).strip()
    if not re.fullmatch(r"[+-]?\d+", text):
        return pd.NA, "Invalid integer value"
    return int(text), None


def clean_tables(
    tables: Mapping[str, pd.DataFrame],
    as_of_date: date | None = None,
) -> tuple[dict[str, pd.DataFrame], pd.DataFrame]:
    """Return cleaned copies and field-level rejects; never drop source rows.

    `as_of_date` is accepted for downstream cleaning rules; parsing and
    validation in this phase retain future dates and do not reject them.
    """
    # Resolve through project configuration so callers use the shared business
    # default. Future-date policy is to retain/flag in a later transformation.
    effective_as_of_date = as_of_date or load_settings().business_as_of_date or DEFAULT_BUSINESS_AS_OF_DATE
    cleaned: dict[str, pd.DataFrame] = {}
    reject_rows: list[dict[str, str]] = []

    for source_file, source_df in tables.items():
        frame = source_df.astype(object).copy(deep=True).fillna("")
        # Capture original source text before any field is normalized or typed.
        for column in source_df.columns:
            frame[f"{column}_original"] = source_df[column].astype("string")

        id_column = ID_COLUMNS.get(source_file, "")
        for row_index, row in source_df.iterrows():
            row_id = _record_id(row, id_column, row_index + 1)

            if source_file == "leads.csv":
                if "email" in frame:
                    value, error = normalize_email(row.get("email", ""))
                    frame.at[row_index, "email"] = value
                    if error:
                        _reject(reject_rows, source_file, row_id, "email", row.get("email"), error)
                if "phone" in frame:
                    value, error = normalize_phone(row.get("phone", ""))
                    frame.at[row_index, "phone"] = value
                    if error:
                        _reject(reject_rows, source_file, row_id, "phone", row.get("phone"), error)
                if "country" in frame:
                    frame.at[row_index, "country"] = normalize_country(row.get("country", ""))
                if "company_size" in frame:
                    value, error = _clean_integer(row.get("company_size", ""))
                    frame.at[row_index, "company_size"] = value
                    if error:
                        _reject(reject_rows, source_file, row_id, "company_size", row.get("company_size"), error)

            for column in DATE_COLUMNS.get(source_file, ()):
                if column in frame:
                    value, error = parse_date(row.get(column, ""))
                    frame.at[row_index, column] = value
                    if error:
                        _reject(reject_rows, source_file, row_id, column, row.get(column), error)

            if "amount" in frame.columns:
                value, error = parse_amount(row.get("amount", ""))
                frame.at[row_index, "amount"] = value
                if error:
                    _reject(reject_rows, source_file, row_id, "amount", row.get("amount"), error)

            for column in CATEGORY_COLUMNS.get(source_file, ()):
                if column in frame:
                    original_value = row.get(column, "")
                    normalized = _normalize_category(original_value, column)
                    frame.at[row_index, column] = normalized
                    allowed = ALLOWED_CATEGORIES.get(column)
                    if (
                        allowed is not None
                        and not _is_missing(original_value)
                        and str(normalized).casefold() not in allowed
                    ):
                        frame.at[row_index, column] = pd.NA
                        _reject(
                            reject_rows,
                            source_file,
                            row_id,
                            column,
                            original_value,
                            "Unexpected categorical value",
                        )

        # Keep source identifiers as strings and make blank cells explicit nulls.
        for column in frame.columns:
            if column.endswith("_original"):
                continue
            if column in DATE_COLUMNS.get(source_file, ()):
                frame[column] = pd.to_datetime(frame[column], errors="coerce")
            elif column in ("amount",):
                frame[column] = pd.to_numeric(frame[column], errors="coerce")
            elif column == "company_size":
                frame[column] = pd.array(frame[column], dtype="Int64")
            else:
                frame[column] = frame[column].replace("", pd.NA)

        if source_file == "activities.csv" and "activity_date" in frame:
            # Future rows remain in the clean table but are explicitly marked;
            # downstream scoring must use completed activity as of this date.
            frame["is_future_as_of_date"] = frame["activity_date"].gt(
                pd.Timestamp(effective_as_of_date)
            )

        cleaned[source_file] = frame

    rejects = pd.DataFrame(reject_rows, columns=REJECT_COLUMNS)
    return cleaned, rejects


def report_cleaning_counts(
    input_tables: Mapping[str, pd.DataFrame],
    cleaned_tables: Mapping[str, pd.DataFrame],
    rejects: pd.DataFrame,
) -> pd.DataFrame:
    """Report input/retained rows and rejected-field counts per source file."""
    reject_counts = (
        rejects.groupby("source_file").size().to_dict()
        if not rejects.empty
        else {}
    )
    files = list(dict.fromkeys([*input_tables.keys(), *cleaned_tables.keys()]))
    return pd.DataFrame(
        [
            {
                "source_file": filename,
                "input_rows": len(input_tables.get(filename, [])),
                "cleaned_rows": len(cleaned_tables.get(filename, [])),
                "rejected_field_count": int(reject_counts.get(filename, 0)),
            }
            for filename in files
        ],
        columns=["source_file", "input_rows", "cleaned_rows", "rejected_field_count"],
    )
