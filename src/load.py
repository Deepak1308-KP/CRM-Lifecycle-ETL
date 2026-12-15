"""Transactional, idempotent MySQL warehouse loading."""

from datetime import date, datetime, timezone
import hashlib
import json
import math
import numbers
import uuid
from typing import Mapping

import pandas as pd
from sqlalchemy import update
from sqlalchemy.dialects.mysql import insert as mysql_insert
from sqlalchemy.engine import Engine

from src.config import load_settings
from src import schema


SOURCE_TABLE_MAP = {
    "activities.csv": schema.activities,
    "opportunities.csv": schema.opportunities,
    "orders.csv": schema.orders,
    "tickets.csv": schema.tickets,
}


def _json_value(value: object) -> object:
    if value is None or value is pd.NA or value is pd.NaT:
        return None
    if isinstance(value, dict):
        return {str(key): _json_value(item) for key, item in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [_json_value(item) for item in value]
    if isinstance(value, (pd.Timestamp, datetime, date)):
        return value.isoformat()
    try:
        if pd.isna(value):
            return None
    except (TypeError, ValueError):
        pass
    if isinstance(value, numbers.Integral):
        return int(value)
    if isinstance(value, numbers.Real):
        numeric = float(value)
        return numeric if math.isfinite(numeric) else None
    if isinstance(value, (str, bool)):
        return value
    return str(value)


def _row_dict(row: pd.Series) -> dict[str, object]:
    return {str(key): _json_value(value) for key, value in row.items()}


def _date_value(value: object) -> date | None:
    if value is None or pd.isna(value) or str(value).strip() == "":
        return None
    parsed = pd.to_datetime(value, errors="coerce")
    if pd.isna(parsed):
        return None
    return pd.Timestamp(parsed).date()


def _stable_hash(value: object) -> str:
    payload = json.dumps(_json_value(value), sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _frame_records(frame: pd.DataFrame | None) -> list[dict[str, object]]:
    return [] if frame is None else [_row_dict(row) for _, row in frame.iterrows()]


def _ensure_mysql(engine: Engine) -> None:
    if engine.dialect.name != "mysql" or engine.dialect.driver != "pymysql":
        raise ValueError("CRM warehouse loading requires MySQL through the PyMySQL driver")


def _upsert(connection, table, rows: list[dict[str, object]]) -> int:
    if not rows:
        return 0
    statement = mysql_insert(table).values(rows)
    primary_keys = {column.name for column in table.primary_key.columns}
    updates = {
        column.name: statement.inserted[column.name]
        for column in table.columns
        if column.name not in primary_keys
    }
    connection.execute(statement.on_duplicate_key_update(**updates))
    return len(rows)


def _lead_records(source_leads: pd.DataFrame) -> list[dict[str, object]]:
    records = []
    for _, row in source_leads.iterrows():
        raw = _row_dict(row)
        records.append(
            {
                "source_lead_id": str(row["lead_id"]),
                "first_name": raw.get("first_name"),
                "last_name": raw.get("last_name"),
                "email": raw.get("email"),
                "phone": raw.get("phone"),
                "company": raw.get("company"),
                "company_size": raw.get("company_size"),
                "industry": raw.get("industry"),
                "country": raw.get("country"),
                "source": raw.get("source"),
                "lead_status": raw.get("lead_status"),
                "created_date": _date_value(row.get("created_date")),
                "owner": raw.get("owner"),
                "raw_record": raw,
            }
        )
    return records


def _child_records(source_file: str, frame: pd.DataFrame) -> list[dict[str, object]]:
    records: list[dict[str, object]] = []
    for _, row in frame.iterrows():
        raw = _row_dict(row)
        source_lead_id = raw.get("lead_id_original") or raw.get("lead_id")
        lead_id = str(raw.get("lead_id"))
        common = {
            "lead_id": lead_id,
            "source_lead_id": str(source_lead_id),
            "raw_record": raw,
        }
        if source_file == "activities.csv":
            records.append(
                {
                    "activity_row_key": _stable_hash(raw),
                    "activity_id": str(raw.get("activity_id", "")),
                    **common,
                    "activity_type": raw.get("activity_type"),
                    "activity_date": _date_value(row.get("activity_date")),
                }
            )
        elif source_file == "opportunities.csv":
            records.append(
                {
                    "opp_id": str(raw.get("opp_id", "")),
                    **common,
                    "stage": raw.get("stage"),
                    "amount": raw.get("amount"),
                    "close_date": _date_value(row.get("close_date")),
                }
            )
        elif source_file == "orders.csv":
            records.append(
                {
                    "order_id": str(raw.get("order_id", "")),
                    **common,
                    "order_date": _date_value(row.get("order_date")),
                    "amount": raw.get("amount"),
                    "contract_end_date": _date_value(row.get("contract_end_date")),
                }
            )
        elif source_file == "tickets.csv":
            records.append(
                {
                    "ticket_id": str(raw.get("ticket_id", "")),
                    **common,
                    "opened_date": _date_value(row.get("opened_date")),
                    "status": raw.get("status"),
                    "severity": raw.get("severity"),
                }
            )
    return records


def _crosswalk_records(source_leads: pd.DataFrame, crosswalk: pd.DataFrame | None) -> list[dict[str, object]]:
    if crosswalk is None:
        return [
            {
                "source_lead_id": str(lead_id),
                "canonical_lead_id": str(lead_id),
                "merge_authorized": False,
                "decision": "retain_source_record",
            }
            for lead_id in source_leads["lead_id"]
        ]
    return [
        {
            "source_lead_id": str(row["source_lead_id"]),
            "canonical_lead_id": str(row["canonical_lead_id"]),
            "merge_authorized": bool(row["merge_authorized"]),
            "decision": str(row["decision"]),
        }
        for _, row in crosswalk.iterrows()
    ]


def _quarantine_records(
    run_id: str,
    rejects: pd.DataFrame | None,
    orphan_records: pd.DataFrame | None,
) -> list[dict[str, object]]:
    frames = [frame for frame in (rejects, orphan_records) if frame is not None and not frame.empty]
    records: list[dict[str, object]] = []
    for frame in frames:
        for _, row in frame.iterrows():
            raw = _row_dict(row)
            stable_fields = {key: raw.get(key) for key in (
                "source_file", "source_record_id", "field_name", "original_value", "rejection_reason"
            )}
            records.append(
                {
                    "quarantine_key": _stable_hash(stable_fields),
                    "run_id": run_id,
                    **stable_fields,
                }
            )
    unique = {record["quarantine_key"]: record for record in records}
    return list(unique.values())


def _resolve_child_links(
    source_leads: pd.DataFrame,
    child_frames: Mapping[str, pd.DataFrame],
    crosswalk: pd.DataFrame | None,
) -> tuple[dict[str, pd.DataFrame], pd.DataFrame]:
    """Apply only approved aliases and split unresolved child rows to quarantine."""
    if crosswalk is None:
        mappings = {str(value): str(value) for value in source_leads["lead_id"]}
    else:
        mappings = {
            str(row["source_lead_id"]): str(row["canonical_lead_id"])
            if bool(row["merge_authorized"])
            else str(row["source_lead_id"])
            for _, row in crosswalk.iterrows()
        }
    valid_canonical_ids = set(mappings.values())
    valid_children: dict[str, pd.DataFrame] = {}
    orphan_rows: list[dict[str, str]] = []
    child_id_columns = {
        "activities.csv": "activity_id",
        "opportunities.csv": "opp_id",
        "orders.csv": "order_id",
        "tickets.csv": "ticket_id",
    }
    for filename, frame in child_frames.items():
        working = frame.copy(deep=True).reset_index(drop=True)
        if "lead_id_original" not in working.columns:
            working["lead_id_original"] = working.get("lead_id")
        working["lead_id"] = working["lead_id"].map(
            lambda value: mappings.get(str(value), str(value)) if pd.notna(value) else value
        )
        keep = []
        for index, row in working.iterrows():
            lead_id = "" if pd.isna(row.get("lead_id")) else str(row["lead_id"]).strip()
            if lead_id in valid_canonical_ids:
                keep.append(index)
            else:
                original_lead = row.get("lead_id_original", "")
                child_id = row.get(child_id_columns[filename], "")
                orphan_rows.append({
                    "source_file": filename,
                    "source_record_id": "" if pd.isna(child_id) else str(child_id),
                    "field_name": "lead_id",
                    "original_value": "" if pd.isna(original_lead) else str(original_lead),
                    "rejection_reason": "Child lead_id does not resolve to a valid canonical lead",
                })
        valid_children[filename] = working.iloc[keep].copy().reset_index(drop=True)
    return valid_children, pd.DataFrame(orphan_rows, columns=[
        "source_file", "source_record_id", "field_name", "original_value", "rejection_reason"
    ])


def _score_records(scores: pd.DataFrame, as_of: date, scoring_version: str) -> list[dict[str, object]]:
    return [
        {
            "lead_id": str(row["lead_id"]),
            "business_as_of_date": as_of,
            "scoring_version": scoring_version,
            "lead_score": int(row["lead_score"]),
            "score_band": str(row["score_band"]),
            "score_reason": str(row["score_reason"]),
            "missing_signals": _json_value(row.get("missing_signals")),
        }
        for _, row in scores.iterrows()
    ]


def _routing_records(routes: pd.DataFrame, as_of: date, rule_version: str) -> list[dict[str, object]]:
    return [
        {
            "lead_id": str(row["lead_id"]),
            "business_as_of_date": as_of,
            "rule_version": rule_version,
            "lifecycle_stage": str(row["lifecycle_stage"]),
            "assigned_team": str(row["assigned_team"]),
            "priority": str(row["priority"]),
            "routing_reason": str(row["routing_reason"]),
            "suppressed": bool(row["suppressed"]),
            "lead_score": int(row["lead_score"]),
            "routing_review_required": bool(row.get("routing_review_required", False)),
            "routing_review_reason": row.get("routing_review_reason") or None,
        }
        for _, row in routes.iterrows()
    ]


def load_warehouse(
    engine: Engine,
    *,
    source_leads: pd.DataFrame,
    activities: pd.DataFrame,
    opportunities: pd.DataFrame,
    orders: pd.DataFrame,
    tickets: pd.DataFrame,
    lead_scores: pd.DataFrame,
    routing: pd.DataFrame,
    business_as_of_date: date | None = None,
    rule_version: str = "routing-v1",
    scoring_version: str = "scoring-v1",
    lead_crosswalk: pd.DataFrame | None = None,
    duplicate_lead_candidates: pd.DataFrame | None = None,
    lead_merge_audit: pd.DataFrame | None = None,
    activity_dedup_audit: pd.DataFrame | None = None,
    rejects: pd.DataFrame | None = None,
    orphan_quarantine: pd.DataFrame | None = None,
    source_row_counts: Mapping[str, int] | None = None,
    run_id: str | None = None,
    defer_success_status: bool = False,
) -> dict[str, object]:
    """Load transformed tables in one MySQL transaction with dated snapshots.

    The same source/fact keys and same date/version keys are upserted on rerun.
    Different business dates or versions create separate score/classification
    history rows. A run-log STARTED row is committed first; data and status are
    atomic. Pipeline callers may defer SUCCESS until post-load exports pass.
    """
    _ensure_mysql(engine)
    run_id = run_id or str(uuid.uuid4())
    as_of = business_as_of_date or load_settings().business_as_of_date
    started_at = datetime.now(timezone.utc).replace(tzinfo=None)
    source_counts = dict(source_row_counts or {
        "leads.csv": len(source_leads),
        "activities.csv": len(activities),
        "opportunities.csv": len(opportunities),
        "orders.csv": len(orders),
        "tickets.csv": len(tickets),
    })
    zero_counts = {"leads": 0, "lead_crosswalk": 0, "activities": 0, "opportunities": 0,
                   "orders": 0, "tickets": 0, "lead_scores": 0, "lifecycle_routing": 0,
                   "quarantine_records": 0, "duplicate_lead_candidates": 0,
                   "lead_merge_audit": 0, "activity_dedup_audit": 0}
    rejected_counts = {}
    if rejects is not None and not rejects.empty:
        rejected_counts.update({str(key): int(value) for key, value in rejects.groupby("source_file").size().items()})
    if orphan_quarantine is not None and not orphan_quarantine.empty:
        for key, value in orphan_quarantine.groupby("source_file").size().items():
            rejected_counts[str(key)] = rejected_counts.get(str(key), 0) + int(value)

    schema.create_schema(engine)
    with engine.begin() as connection:
        connection.execute(
            schema.etl_runs.insert().values(
                run_id=run_id,
                started_at=started_at,
                business_as_of_date=as_of,
                rule_version=rule_version,
                scoring_version=scoring_version,
                source_row_counts=_json_value(source_counts),
                loaded_row_counts=zero_counts,
                rejected_row_counts=_json_value(rejected_counts),
                run_status="STARTED",
            )
        )

    try:
        leads_to_load = _lead_records(source_leads)
        crosswalk_rows = _crosswalk_records(source_leads, lead_crosswalk)
        child_frames = {
            "activities.csv": activities,
            "opportunities.csv": opportunities,
            "orders.csv": orders,
            "tickets.csv": tickets,
        }
        child_frames, detected_orphans = _resolve_child_links(
            source_leads, child_frames, lead_crosswalk
        )
        if orphan_quarantine is None or orphan_quarantine.empty:
            orphan_quarantine = detected_orphans
        elif not detected_orphans.empty:
            orphan_quarantine = pd.concat([orphan_quarantine, detected_orphans], ignore_index=True)
        children_to_load = {
            filename: _child_records(filename, frame)
            for filename, frame in child_frames.items()
        }
        scores_to_load = _score_records(lead_scores, as_of, scoring_version)
        routes_to_load = _routing_records(routing, as_of, rule_version)
        quarantine_to_load = _quarantine_records(run_id, rejects, orphan_quarantine)

        candidate_rows = []
        if duplicate_lead_candidates is not None:
            for _, row in duplicate_lead_candidates.iterrows():
                left, right = sorted((str(row["source_lead_id"]), str(row["candidate_lead_id"])))
                candidate_rows.append({
                    "source_lead_id": left,
                    "candidate_lead_id": right,
                    "match_type": str(row["match_type"]),
                    "review_status": str(row["review_status"]),
                })

        merge_rows = []
        if lead_merge_audit is not None:
            for _, row in lead_merge_audit.iterrows():
                merge_rows.append({
                    "source_lead_id": str(row["source_lead_id"]),
                    "canonical_lead_id": str(row["canonical_lead_id"]),
                    "reason": str(row["reason"]),
                    "source_record": _json_value(row["source_record"]),
                })

        activity_audit_rows = []
        if activity_dedup_audit is not None:
            for _, row in activity_dedup_audit.iterrows():
                original_values = _json_value(row["original_values"])
                audit_payload = {
                    "activity_id": row["activity_id"],
                    "source_row_number": row["source_row_number"],
                    "reason": row["reason"],
                    "original_values": original_values,
                }
                activity_audit_rows.append({
                    "audit_key": _stable_hash(audit_payload),
                    "activity_id": str(row["activity_id"]),
                    "source_row_number": int(row["source_row_number"]),
                    "reason": str(row["reason"]),
                    "original_values": original_values,
                })

        loaded_counts = zero_counts.copy()
        finish_at = datetime.now(timezone.utc).replace(tzinfo=None)
        with engine.begin() as connection:
            loaded_counts["leads"] = _upsert(connection, schema.leads, leads_to_load)
            loaded_counts["lead_crosswalk"] = _upsert(connection, schema.lead_crosswalk, crosswalk_rows)
            loaded_counts["duplicate_lead_candidates"] = _upsert(connection, schema.duplicate_lead_candidates, candidate_rows)
            loaded_counts["lead_merge_audit"] = _upsert(connection, schema.lead_merge_audit, merge_rows)
            loaded_counts["activities"] = _upsert(connection, schema.activities, children_to_load["activities.csv"])
            loaded_counts["opportunities"] = _upsert(connection, schema.opportunities, children_to_load["opportunities.csv"])
            loaded_counts["orders"] = _upsert(connection, schema.orders, children_to_load["orders.csv"])
            loaded_counts["tickets"] = _upsert(connection, schema.tickets, children_to_load["tickets.csv"])
            loaded_counts["lead_scores"] = _upsert(connection, schema.lead_scores, scores_to_load)
            loaded_counts["lifecycle_routing"] = _upsert(connection, schema.lifecycle_routing, routes_to_load)
            loaded_counts["quarantine_records"] = _upsert(connection, schema.quarantine_records, quarantine_to_load)
            loaded_counts["activity_dedup_audit"] = _upsert(connection, schema.activity_dedup_audit, activity_audit_rows)
            connection.execute(
                update(schema.etl_runs)
                .where(schema.etl_runs.c.run_id == run_id)
                .values(
                    finished_at=None if defer_success_status else finish_at,
                    loaded_row_counts=_json_value(loaded_counts),
                    run_status="STARTED" if defer_success_status else "SUCCESS",
                    error_details=None,
                )
            )
    except Exception as exc:
        error_text = f"{type(exc).__name__}: {exc}"[:8000]
        with engine.begin() as connection:
            connection.execute(
                update(schema.etl_runs)
                .where(schema.etl_runs.c.run_id == run_id)
                .values(
                    finished_at=datetime.now(timezone.utc).replace(tzinfo=None),
                    loaded_row_counts=_json_value(zero_counts),
                    run_status="FAILED",
                    error_details=error_text,
                )
            )
        raise RuntimeError(f"Warehouse load failed for run {run_id}; transaction rolled back. {error_text}") from exc

    return {
        "run_id": run_id,
        "run_status": "STARTED" if defer_success_status else "SUCCESS",
        "business_as_of_date": as_of.isoformat(),
        "rule_version": rule_version,
        "scoring_version": scoring_version,
        "source_row_counts": source_counts,
        "loaded_row_counts": loaded_counts,
        "rejected_row_counts": rejected_counts,
    }


def finalize_run(engine: Engine, run_id: str, *, status: str, error_details: str | None = None) -> None:
    """Set the final pipeline status after all post-load checks complete."""
    if status not in {"SUCCESS", "FAILED"}:
        raise ValueError("Final run status must be SUCCESS or FAILED")
    with engine.begin() as connection:
        result = connection.execute(
            update(schema.etl_runs)
            .where(schema.etl_runs.c.run_id == run_id)
            .values(
                finished_at=datetime.now(timezone.utc).replace(tzinfo=None),
                run_status=status,
                error_details=(error_details or None),
            )
        )
        if result.rowcount != 1:
            raise ValueError(f"ETL run ID was not found for finalization: {run_id}")


def record_failed_run(
    engine: Engine,
    *,
    run_id: str,
    business_as_of_date: date,
    rule_version: str,
    scoring_version: str,
    error_details: str,
    source_row_counts: Mapping[str, int] | None = None,
    started_at: datetime | None = None,
) -> None:
    """Persist failures that occur before the transactional load starts."""
    _ensure_mysql(engine)
    schema.create_schema(engine)
    with engine.begin() as connection:
        connection.execute(
            schema.etl_runs.insert().values(
                run_id=run_id,
                started_at=started_at or datetime.now(timezone.utc).replace(tzinfo=None),
                finished_at=datetime.now(timezone.utc).replace(tzinfo=None),
                business_as_of_date=business_as_of_date,
                rule_version=rule_version,
                scoring_version=scoring_version,
                source_row_counts=_json_value(dict(source_row_counts or {})),
                loaded_row_counts={},
                rejected_row_counts={},
                run_status="FAILED",
                error_details=error_details[:8000],
            )
        )
