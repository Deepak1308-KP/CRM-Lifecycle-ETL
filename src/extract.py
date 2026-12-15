"""Read the five CRM CSV extracts without altering their source values."""

from pathlib import Path
from typing import Mapping

import pandas as pd


SOURCE_FILES: tuple[str, ...] = (
    "leads.csv",
    "activities.csv",
    "opportunities.csv",
    "orders.csv",
    "tickets.csv",
)

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_RAW_DIR = PROJECT_ROOT / "data" / "raw"


def extract_all(data_dir: str | Path | None = None) -> dict[str, pd.DataFrame]:
    """Read all expected CSVs with every source column initially treated as text.

    Keys in the returned mapping are source file names. Empty CSV cells remain
    empty strings here so extraction does not discard the source representation.
    """
    raw_dir = Path(data_dir) if data_dir is not None else DEFAULT_RAW_DIR
    extracted: dict[str, pd.DataFrame] = {}

    for filename in SOURCE_FILES:
        path = raw_dir / filename
        if not path.is_file():
            raise FileNotFoundError(f"Required source CSV was not found: {path}")
        extracted[filename] = pd.read_csv(
            path,
            dtype=str,
            keep_default_na=False,
            encoding="utf-8-sig",
        )

    return extracted


def input_row_counts(tables: Mapping[str, pd.DataFrame]) -> dict[str, int]:
    """Return row counts keyed by source filename."""
    return {filename: len(frame) for filename, frame in tables.items()}
