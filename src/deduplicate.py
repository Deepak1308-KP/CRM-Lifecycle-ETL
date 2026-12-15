"""Deterministic duplicate candidate detection and safe deduplication helpers."""

from itertools import combinations
from typing import Mapping

import pandas as pd


CROSSWALK_COLUMNS = [
    "source_lead_id",
    "canonical_lead_id",
    "merge_authorized",
    "decision",
]
CANDIDATE_COLUMNS = [
    "source_lead_id",
    "candidate_lead_id",
    "match_type",
    "review_status",
]
ACTIVITY_AUDIT_COLUMNS = [
    "source_file",
    "source_record_id",
    "source_row_number",
    "activity_id",
    "reason",
    "original_values",
]
ACTIVITY_CONFLICT_COLUMNS = [
    "activity_id",
    "source_row_numbers",
    "reason",
]


def _norm(value: object) -> str:
    if pd.isna(value):
        return ""
    return " ".join(str(value).strip().casefold().split())


def find_lead_duplicate_candidates(leads: pd.DataFrame) -> pd.DataFrame:
    """Find exact composite identity matches; names alone never create a match.

    Email, first name, last name, and company must all be nonblank and match
    after trimming, case folding, and whitespace normalization. Candidates
    are review-only; this function never authorizes a merge.
    """
    required = {"lead_id", "email", "first_name", "last_name", "company"}
    missing = required - set(leads.columns)
    if missing:
        raise ValueError(f"Lead columns required for duplicate matching: {sorted(missing)}")

    grouped: dict[tuple[str, ...], list[str]] = {}
    for _, row in leads.iterrows():
        identity = tuple(_norm(row[column]) for column in ("email", "first_name", "last_name", "company"))
        lead_id = _norm(row["lead_id"])
        if lead_id and all(identity):
            grouped.setdefault(identity, []).append(str(row["lead_id"]))

    candidates: list[dict[str, str]] = []
    for lead_ids in grouped.values():
        distinct_ids = sorted(set(lead_ids))
        if len(distinct_ids) < 2:
            continue
        for left, right in combinations(distinct_ids, 2):
            candidates.append(
                {
                    "source_lead_id": left,
                    "candidate_lead_id": right,
                    "match_type": "normalized_email_name_company",
                    "review_status": "review_required",
                }
            )
    return pd.DataFrame(candidates, columns=CANDIDATE_COLUMNS)


def deduplicate_leads(
    leads: pd.DataFrame,
    approved_crosswalk: Mapping[str, str] | None = None,
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Return canonical leads, a full crosswalk, and candidates awaiting review.

    No merges occur by default. A supplied ``approved_crosswalk`` explicitly
    maps duplicate source IDs to existing canonical IDs, and is accepted only
    when each alias/canonical pair matches on the full composite identity.
    The source DataFrame is never modified.
    """
    candidates = find_lead_duplicate_candidates(leads)
    lead_ids = leads["lead_id"].astype(str).tolist()
    known_ids = set(lead_ids)
    candidate_pairs = {
        frozenset((row.source_lead_id, row.candidate_lead_id))
        for row in candidates.itertuples(index=False)
    }
    approved = dict(approved_crosswalk or {})

    identity_by_id: dict[str, tuple[str, ...]] = {}
    for _, row in leads.iterrows():
        identity_by_id[str(row["lead_id"])] = tuple(
            _norm(row[column]) for column in ("email", "first_name", "last_name", "company")
        )

    for source_id, canonical_id in approved.items():
        if source_id not in known_ids or canonical_id not in known_ids:
            raise ValueError(f"Approved crosswalk contains unknown lead ID: {source_id} -> {canonical_id}")
        if source_id == canonical_id:
            raise ValueError(f"Crosswalk source and canonical IDs must differ: {source_id}")
        if frozenset((source_id, canonical_id)) not in candidate_pairs:
            raise ValueError(
                f"Merge is not supported by a full identity match: {source_id} -> {canonical_id}"
            )
        if identity_by_id[source_id] != identity_by_id[canonical_id]:
            raise ValueError(f"Conflicting identity values for approved pair: {source_id}, {canonical_id}")

    # Do not permit chains (A -> B -> C) or cycles. Review/approval must name
    # the final canonical source ID directly.
    for source_id, canonical_id in approved.items():
        if canonical_id in approved:
            raise ValueError(f"Crosswalk must point directly to a canonical lead: {source_id} -> {canonical_id}")

    crosswalk_rows = []
    for lead_id in lead_ids:
        canonical_id = approved.get(lead_id, lead_id)
        crosswalk_rows.append(
            {
                "source_lead_id": lead_id,
                "canonical_lead_id": canonical_id,
                "merge_authorized": lead_id in approved,
                "decision": "approved_merge" if lead_id in approved else "retain_source_record",
            }
        )
    crosswalk = pd.DataFrame(crosswalk_rows, columns=CROSSWALK_COLUMNS)

    canonical_ids = set(crosswalk["canonical_lead_id"])
    canonical_leads = leads.loc[leads["lead_id"].astype(str).isin(canonical_ids)].copy()
    merge_audit_rows = []
    source_columns = list(leads.columns)
    for source_id, canonical_id in sorted(approved.items()):
        source_row = leads.loc[leads["lead_id"].astype(str) == source_id].iloc[0]
        merge_audit_rows.append(
            {
                "source_lead_id": source_id,
                "canonical_lead_id": canonical_id,
                "reason": "Explicitly approved composite-identity merge",
                "source_record": {column: source_row[column] for column in source_columns},
            }
        )
    merge_audit = pd.DataFrame(
        merge_audit_rows,
        columns=["source_lead_id", "canonical_lead_id", "reason", "source_record"],
    )
    return canonical_leads.reset_index(drop=True), crosswalk, candidates, merge_audit


def deduplicate_activities(
    activities: pd.DataFrame,
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Remove exact repeated activity rows, retain conflicting IDs for review.

    An identical row repeated under the same nonblank `activity_id` is removed
    after its first occurrence. If one ID has different field values, all
    distinct variants are retained and a conflict audit entry is emitted.
    Rows without an activity ID are retained and flagged for review.
    """
    if "activity_id" not in activities.columns:
        raise ValueError("activities DataFrame must include activity_id")

    work = activities.copy(deep=True).reset_index(drop=True)
    source_columns = list(activities.columns)
    kept_positions: list[int] = []
    seen_signatures: set[tuple[object, ...]] = set()
    seen_by_id: dict[str, list[tuple[int, tuple[object, ...]]]] = {}
    audit_rows: list[dict[str, object]] = []
    conflict_rows: list[dict[str, object]] = []

    for pos, row in work.iterrows():
        activity_id = "" if pd.isna(row["activity_id"]) else str(row["activity_id"]).strip()
        signature = tuple(None if pd.isna(row[c]) else str(row[c]) for c in source_columns)
        if not activity_id:
            kept_positions.append(pos)
            conflict_rows.append(
                {
                    "activity_id": "",
                    "source_row_numbers": str(pos + 1),
                    "reason": "Missing activity_id; row retained for review",
                }
            )
            continue

        if signature in seen_signatures:
            id_column = "activity_id"
            source_record_id = activity_id
            audit_rows.append(
                {
                    "source_file": "activities.csv",
                    "source_record_id": source_record_id,
                    "source_row_number": pos + 1,
                    "activity_id": activity_id,
                    "reason": "Exact repeated activity row; retained first occurrence",
                    "original_values": {c: row[c] for c in source_columns},
                }
            )
            continue

        previous = seen_by_id.setdefault(activity_id, [])
        if previous:
            row_numbers = [number for number, _ in previous] + [pos + 1]
            conflict_rows.append(
                {
                    "activity_id": activity_id,
                    "source_row_numbers": ",".join(map(str, row_numbers)),
                    "reason": "Repeated activity_id has differing values; all distinct rows retained",
                }
            )
        previous.append((pos + 1, signature))
        seen_signatures.add(signature)
        kept_positions.append(pos)

    kept = work.iloc[kept_positions].copy().reset_index(drop=True)
    audit = pd.DataFrame(audit_rows, columns=ACTIVITY_AUDIT_COLUMNS)
    conflicts = pd.DataFrame(conflict_rows, columns=ACTIVITY_CONFLICT_COLUMNS)
    return kept, audit, conflicts
