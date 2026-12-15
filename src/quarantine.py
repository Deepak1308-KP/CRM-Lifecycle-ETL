"""Child lead-ID remapping, orphan quarantine, and reconciliation reports."""

from typing import Mapping

import pandas as pd


QUARANTINE_COLUMNS = [
    "source_file",
    "source_record_id",
    "field_name",
    "original_value",
    "rejection_reason",
]
CHILD_ID_COLUMNS = {
    "activities.csv": "activity_id",
    "opportunities.csv": "opp_id",
    "orders.csv": "order_id",
    "tickets.csv": "ticket_id",
}


def _authorized_mapping(crosswalk: pd.DataFrame | Mapping[str, str] | None) -> dict[str, str]:
    if crosswalk is None:
        return {}
    if isinstance(crosswalk, pd.DataFrame):
        required = {"source_lead_id", "canonical_lead_id", "merge_authorized"}
        if not required.issubset(crosswalk.columns):
            raise ValueError(f"Crosswalk DataFrame must include {sorted(required)}")
        approved_rows = crosswalk.loc[crosswalk["merge_authorized"].astype(bool)]
        return dict(zip(approved_rows["source_lead_id"].astype(str), approved_rows["canonical_lead_id"].astype(str)))
    return {str(source): str(canonical) for source, canonical in crosswalk.items()}


def remap_and_quarantine_children(
    children: Mapping[str, pd.DataFrame],
    valid_canonical_lead_ids: set[str],
    crosswalk: pd.DataFrame | Mapping[str, str] | None = None,
) -> tuple[dict[str, pd.DataFrame], pd.DataFrame]:
    """Apply approved lead merges, then quarantine unresolved child references.

    Every child row is either returned in the corresponding valid DataFrame or
    preserved in quarantine. Its incoming lead reference remains in
    ``lead_id_original`` even when an approved merge remaps ``lead_id``.
    """
    mapping = _authorized_mapping(crosswalk)
    valid_ids = {str(value) for value in valid_canonical_lead_ids}
    valid_children: dict[str, pd.DataFrame] = {}
    quarantine_rows: list[dict[str, str]] = []

    for source_file, source_df in children.items():
        if source_file not in CHILD_ID_COLUMNS:
            raise ValueError(f"Unsupported child source file: {source_file}")
        if "lead_id" not in source_df.columns:
            raise ValueError(f"{source_file} is missing lead_id")
        frame = source_df.copy(deep=True).reset_index(drop=True)
        if "lead_id_original" not in frame.columns:
            frame["lead_id_original"] = frame["lead_id"]
        else:
            frame["lead_id_original"] = frame["lead_id_original"].where(
                frame["lead_id_original"].notna(), frame["lead_id"]
            )

        frame["lead_id"] = frame["lead_id"].map(
            lambda value: mapping.get(str(value), str(value)) if pd.notna(value) else value
        )
        child_id_column = CHILD_ID_COLUMNS[source_file]
        keep_positions: list[int] = []
        for position, row in frame.iterrows():
            lead_id = "" if pd.isna(row["lead_id"]) else str(row["lead_id"]).strip()
            if lead_id in valid_ids:
                keep_positions.append(position)
                continue
            child_id = row.get(child_id_column, "")
            original_lead_id = row.get("lead_id_original", row.get("lead_id", ""))
            quarantine_rows.append(
                {
                    "source_file": source_file,
                    "source_record_id": "" if pd.isna(child_id) else str(child_id),
                    "field_name": "lead_id",
                    "original_value": "" if pd.isna(original_lead_id) else str(original_lead_id),
                    "rejection_reason": "Child lead_id does not resolve to a valid canonical lead",
                }
            )
        valid_children[source_file] = frame.iloc[keep_positions].copy().reset_index(drop=True)

    quarantine = pd.DataFrame(quarantine_rows, columns=QUARANTINE_COLUMNS)
    return valid_children, quarantine


def build_reconciliation_report(
    input_tables: Mapping[str, pd.DataFrame],
    canonical_tables: Mapping[str, pd.DataFrame],
    lead_candidates: pd.DataFrame,
    lead_crosswalk: pd.DataFrame,
    activity_duplicate_audit: pd.DataFrame,
    activity_conflicts: pd.DataFrame,
    quarantine: pd.DataFrame,
) -> pd.DataFrame:
    """Summarize original, canonical, duplicate, review, orphan, and quarantine counts."""
    rows = []
    for source_file, source_df in input_tables.items():
        original_count = len(source_df)
        canonical_count = len(canonical_tables.get(source_file, []))
        if source_file == "leads.csv":
            duplicate_count = int(lead_crosswalk["merge_authorized"].sum()) if not lead_crosswalk.empty else 0
            review_count = len(lead_candidates)
        elif source_file == "activities.csv":
            duplicate_count = len(activity_duplicate_audit)
            review_count = len(activity_conflicts)
        else:
            duplicate_count = 0
            review_count = 0

        orphan_count = int((quarantine["source_file"] == source_file).sum()) if not quarantine.empty else 0
        rows.append(
            {
                "source_file": source_file,
                "original_row_count": original_count,
                "canonical_row_count": canonical_count,
                "duplicate_count": duplicate_count,
                "review_count": review_count,
                "orphan_count": orphan_count,
                "quarantined_count": orphan_count,
            }
        )
    return pd.DataFrame(
        rows,
        columns=[
            "source_file",
            "original_row_count",
            "canonical_row_count",
            "duplicate_count",
            "review_count",
            "orphan_count",
            "quarantined_count",
        ],
    )
