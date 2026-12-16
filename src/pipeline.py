"""End-to-end orchestration for the CRM lifecycle ETL."""

from __future__ import annotations

from contextlib import contextmanager
from datetime import date, datetime, timezone
import json
import logging
from pathlib import Path
import time
import uuid
from typing import Iterator, Mapping

import pandas as pd
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.engine import Engine

from src.clean import clean_tables
from src.config import PROJECT_ROOT, Settings, load_settings
from src.database import create_mysql_engine, verify_connection
from src.deduplicate import deduplicate_activities, deduplicate_leads
from src.extract import SOURCE_FILES, extract_all, input_row_counts
from src.load import finalize_run, load_warehouse, record_failed_run
from src.queues import export_queues
from src.quarantine import remap_and_quarantine_children
from src.routing import route_leads, routing_reconciliation_report, validate_routing
from src.schema import create_schema
from src.scoring import score_leads, summarize_scores


LOGGER = logging.getLogger("crm_lifecycle_pipeline")
REJECT_COLUMNS = ["source_file", "source_record_id", "field_name", "original_value", "rejection_reason"]
CHILD_FILES = SOURCE_FILES[1:]


class PipelineFailure(RuntimeError):
    """A pipeline failure annotated with run and stage information."""

    def __init__(self, run_id: str, stage: str, detail: str):
        self.run_id = run_id
        self.stage = stage
        self.detail = detail
        super().__init__(f"Pipeline run {run_id} failed during {stage}: {detail}")


class PipelineAlreadyRunning(RuntimeError):
    """Raised when another ETL invocation holds the warehouse advisory lock."""


PIPELINE_LOCK_NAME = "crm_lifecycle_etl_pipeline"


def _acquire_pipeline_lock(engine: Engine):
    """Hold a MySQL named lock for the complete CLI or API pipeline invocation."""
    connection = engine.connect()
    try:
        acquired = connection.execute(
            text("SELECT GET_LOCK(:lock_name, 0)"), {"lock_name": PIPELINE_LOCK_NAME}
        ).scalar()
        if acquired != 1:
            raise PipelineAlreadyRunning("An ETL pipeline run is already running")
        connection.commit()
        return connection
    except Exception:
        connection.close()
        raise


def _release_pipeline_lock(connection) -> None:
    if connection is None:
        return
    try:
        connection.execute(
            text("SELECT RELEASE_LOCK(:lock_name)"), {"lock_name": PIPELINE_LOCK_NAME}
        )
        connection.commit()
    finally:
        connection.close()


def configure_logging(project_root: Path = PROJECT_ROOT) -> Path:
    log_dir = project_root / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    log_path = log_dir / "pipeline.log"
    if not any(getattr(handler, "baseFilename", None) == str(log_path) for handler in LOGGER.handlers):
        handler = logging.FileHandler(log_path, encoding="utf-8")
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
        LOGGER.addHandler(handler)
    if not any(isinstance(handler, logging.StreamHandler) for handler in LOGGER.handlers):
        LOGGER.addHandler(logging.StreamHandler())
    LOGGER.setLevel(logging.INFO)
    return log_path


def _append_run_record(project_root: Path, record: dict[str, object]) -> None:
    logs = project_root / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    with (logs / "pipeline_runs.jsonl").open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record, ensure_ascii=False, default=str) + "\n")


def _previous_successful_counts(engine: Engine) -> dict[str, int] | None:
    """Get the latest baseline; an uninitialized warehouse has no baseline."""
    try:
        with engine.connect() as connection:
            row = connection.execute(text(
                "SELECT source_row_counts FROM etl_runs "
                "WHERE run_status = 'SUCCESS' ORDER BY started_at DESC LIMIT 1"
            )).first()
    except SQLAlchemyError:
        return None
    if not row or not row[0]:
        return None
    payload = row[0]
    if isinstance(payload, str):
        payload = json.loads(payload)
    return {str(key): int(value) for key, value in payload.items()}


def validate_input_quality(
    tables: Mapping[str, pd.DataFrame],
    *,
    baseline: Mapping[str, int] | None,
    max_row_change: float,
) -> dict[str, int]:
    """Fail safely on missing/zero inputs and unusually large count changes."""
    missing = [filename for filename in SOURCE_FILES if filename not in tables]
    if missing:
        raise ValueError(f"Missing source input(s): {', '.join(missing)}")
    counts = input_row_counts(tables)
    zero = [filename for filename, count in counts.items() if count == 0]
    if zero:
        raise ValueError(f"Unexpected zero-row source input(s): {', '.join(zero)}")
    if baseline:
        changes = []
        for filename, current in counts.items():
            previous = baseline.get(filename)
            if previous is not None and previous > 0:
                change = abs(current - previous) / previous
                if change > max_row_change:
                    changes.append(f"{filename}: {previous} -> {current} ({change:.1%})")
        if changes:
            raise ValueError(
                f"Source row-count change exceeds configured limit {max_row_change:.1%}: "
                + "; ".join(changes)
            )
    return counts


def validate_reconciliation(
    source_counts: Mapping[str, int],
    canonical_leads: pd.DataFrame,
    children: Mapping[str, pd.DataFrame],
    duplicate_count: int,
    orphan_quarantine: pd.DataFrame,
    scores: pd.DataFrame,
    routing: pd.DataFrame,
) -> dict[str, object]:
    """Assert source records are accounted for and every lead is scored/routed."""
    orphan_counts = (
        orphan_quarantine.groupby("source_file").size().to_dict()
        if not orphan_quarantine.empty else {}
    )
    child_report = {}
    for filename in CHILD_FILES:
        accounted = len(children[filename]) + int(orphan_counts.get(filename, 0))
        if filename == "activities.csv":
            accounted += duplicate_count
        if accounted != source_counts[filename]:
            raise ValueError(
                f"Reconciliation failed for {filename}: source={source_counts[filename]}, "
                f"valid={len(children[filename])}, duplicate={duplicate_count if filename == 'activities.csv' else 0}, "
                f"orphan={orphan_counts.get(filename, 0)}"
            )
        child_report[filename] = {
            "source_rows": source_counts[filename],
            "valid_rows": len(children[filename]),
            "duplicate_rows": duplicate_count if filename == "activities.csv" else 0,
            "orphan_rows": int(orphan_counts.get(filename, 0)),
            "reconciled": accounted,
        }
    if len(canonical_leads) > source_counts["leads.csv"]:
        raise ValueError("Canonical lead count exceeds source leads")
    lead_ids = set(canonical_leads["lead_id"].astype(str))
    if set(scores["lead_id"].astype(str)) != lead_ids or scores["lead_id"].astype(str).duplicated().any():
        raise ValueError("Scoring reconciliation failed: expected exactly one score per canonical lead")
    if set(routing["lead_id"].astype(str)) != lead_ids or routing["lead_id"].astype(str).duplicated().any():
        raise ValueError("Routing reconciliation failed: expected exactly one route per canonical lead")
    return {
        "source_leads": source_counts["leads.csv"],
        "canonical_leads": len(canonical_leads),
        "authorized_lead_merges": source_counts["leads.csv"] - len(canonical_leads),
        "scored_leads": len(scores),
        "routed_leads": len(routing),
        "children": child_report,
        "orphan_rows": len(orphan_quarantine),
    }


def validate_rejection_rate(reject_count: int, input_count: int, maximum_rate: float) -> float:
    rate = reject_count / input_count if input_count else 0.0
    if rate > maximum_rate:
        raise ValueError(
            f"Combined reject/orphan rate {rate:.1%} exceeds configured limit {maximum_rate:.1%}"
        )
    return rate


@contextmanager
def _stage(stage: str, stages: list[dict[str, object]]) -> Iterator[None]:
    started = datetime.now(timezone.utc)
    tick = time.perf_counter()
    LOGGER.info("stage_start=%s", stage)
    try:
        yield
    except Exception as exc:
        duration = round(time.perf_counter() - tick, 3)
        stages.append({"stage": stage, "status": "FAILED", "started_at": started.isoformat(),
                       "finished_at": datetime.now(timezone.utc).isoformat(), "duration_seconds": duration,
                       "error": f"{type(exc).__name__}: {exc}"})
        LOGGER.exception("stage_failed=%s duration_seconds=%.3f", stage, duration)
        raise
    else:
        duration = round(time.perf_counter() - tick, 3)
        stages.append({"stage": stage, "status": "SUCCESS", "started_at": started.isoformat(),
                       "finished_at": datetime.now(timezone.utc).isoformat(), "duration_seconds": duration})
        LOGGER.info("stage_success=%s duration_seconds=%.3f", stage, duration)


def run_pipeline(
    *,
    settings: Settings | None = None,
    as_of_date: date | None = None,
    routing_version: str | None = None,
    scoring_version: str | None = None,
    data_dir: str | Path | None = None,
    output_dir: str | Path | None = None,
    engine: Engine | None = None,
    project_root: Path = PROJECT_ROOT,
) -> dict[str, object]:
    """Run extraction through warehouse load and operational CSV publication."""
    run_id = str(uuid.uuid4())
    started_utc = datetime.now(timezone.utc)
    start_tick = time.perf_counter()
    effective = settings or load_settings(as_of_date=as_of_date)
    if as_of_date is not None and effective.business_as_of_date != as_of_date:
        effective = load_settings(as_of_date=as_of_date)
    as_of = effective.business_as_of_date
    route_version = routing_version or effective.routing_version
    score_version = scoring_version or effective.scoring_version
    if not route_version.strip() or not score_version.strip():
        raise ValueError("Routing and scoring versions must be non-empty")
    configure_logging(project_root)
    stages: list[dict[str, object]] = []
    active_stage = "configuration"
    own_engine = engine is None
    db_engine = engine
    loaded = False
    load_started = False
    source_counts: dict[str, int] | None = None
    lock_connection = None
    try:
        with _stage("configuration_and_connectivity", stages):
            if db_engine is None:
                db_engine = create_mysql_engine(effective)
            verify_connection(db_engine)
            lock_connection = _acquire_pipeline_lock(db_engine)
        active_stage = "extract_and_input_guardrails"
        with _stage(active_stage, stages):
            raw = extract_all(data_dir)
            source_counts = validate_input_quality(
                raw,
                baseline=_previous_successful_counts(db_engine),
                max_row_change=effective.max_row_count_change_pct,
            )
        active_stage = "clean"
        with _stage(active_stage, stages):
            cleaned, rejects = clean_tables(raw, as_of_date=as_of)
        active_stage = "lead_duplicate_review_and_approved_merges"
        with _stage(active_stage, stages):
            canonical_leads, crosswalk, candidates, merge_audit = deduplicate_leads(cleaned["leads.csv"])
        active_stage = "activity_deduplication_and_orphan_quarantine"
        with _stage(active_stage, stages):
            activities, activity_audit, activity_conflicts = deduplicate_activities(cleaned["activities.csv"])
            children = {
                "activities.csv": activities,
                "opportunities.csv": cleaned["opportunities.csv"],
                "orders.csv": cleaned["orders.csv"],
                "tickets.csv": cleaned["tickets.csv"],
            }
            children, orphan_quarantine = remap_and_quarantine_children(
                children, set(canonical_leads["lead_id"].astype(str)), crosswalk
            )
        active_stage = "scoring"
        with _stage(active_stage, stages):
            scores = score_leads(
                canonical_leads, children["activities.csv"], children["opportunities.csv"],
                children["orders.csv"], as_of_date=as_of,
            )
        active_stage = "lifecycle_routing"
        with _stage(active_stage, stages):
            routing = route_leads(
                canonical_leads, children["activities.csv"], children["opportunities.csv"],
                children["orders.csv"], children["tickets.csv"], scores, as_of_date=as_of,
            )
            validate_routing(routing, canonical_leads)
        active_stage = "reconciliation_and_rejection_guardrails"
        with _stage(active_stage, stages):
            reconciliation = validate_reconciliation(
                source_counts, canonical_leads, children, len(activity_audit),
                orphan_quarantine, scores, routing,
            )
            rejected_total = len(rejects) + len(orphan_quarantine)
            total_input = sum(source_counts.values())
            rejection_rate = validate_rejection_rate(rejected_total, total_input, effective.max_rejection_rate)
            reconciliation["field_reject_rows"] = len(rejects)
            reconciliation["orphan_quarantine_rows"] = len(orphan_quarantine)
            reconciliation["combined_rejection_rate"] = round(rejection_rate, 6)
        active_stage = "warehouse_schema"
        with _stage(active_stage, stages):
            create_schema(db_engine)
        active_stage = "transactional_warehouse_load"
        with _stage(active_stage, stages):
            load_started = True
            load_result = load_warehouse(
                db_engine,
                source_leads=cleaned["leads.csv"],
                activities=children["activities.csv"],
                opportunities=children["opportunities.csv"],
                orders=children["orders.csv"],
                tickets=children["tickets.csv"],
                lead_scores=scores,
                routing=routing,
                business_as_of_date=as_of,
                rule_version=route_version,
                scoring_version=score_version,
                lead_crosswalk=crosswalk,
                duplicate_lead_candidates=candidates,
                lead_merge_audit=merge_audit,
                activity_dedup_audit=activity_audit,
                rejects=rejects,
                orphan_quarantine=orphan_quarantine,
                source_row_counts=source_counts,
                run_id=run_id,
                defer_success_status=True,
            )
            loaded = True
        active_stage = "queue_and_reject_exports"
        with _stage(active_stage, stages):
            output = Path(output_dir) if output_dir is not None else project_root / "output"
            all_rejects = pd.concat([rejects, orphan_quarantine], ignore_index=True)
            queue_report = export_queues(canonical_leads, routing, all_rejects, output)
        active_stage = "final_reporting_and_reconciliation"
        with _stage(active_stage, stages):
            if queue_report["records_reconciled"] != len(canonical_leads):
                raise ValueError("Queue output reconciliation did not match canonical lead count")
            if queue_report["total_queue_rows"] + queue_report["suppressed_leads"] != len(canonical_leads):
                raise ValueError("Actionable queue and suppressed output counts do not reconcile")
            route_report = routing_reconciliation_report(canonical_leads, routing)
            reconciliation["queue_records_reconciled"] = queue_report["records_reconciled"]
            reconciliation["queue_counts"] = queue_report["queue_counts"]
            reconciliation["suppressed_leads"] = queue_report["suppressed_leads"]
            reconciliation["rejects_exported"] = queue_report["rejects_count"]
            reconciliation["routing"] = route_report
            reconciliation["scores"] = summarize_scores(scores)
            report_path = output / "pipeline_reconciliation.json"
            report_path.write_text(json.dumps(reconciliation, indent=2, default=str), encoding="utf-8")
        finalize_run(db_engine, run_id, status="SUCCESS")
        finished = datetime.now(timezone.utc)
        result = {
            "run_id": run_id,
            "run_status": "SUCCESS",
            "business_as_of_date": as_of.isoformat(),
            "routing_version": route_version,
            "scoring_version": score_version,
            "started_at": started_utc.isoformat(),
            "finished_at": finished.isoformat(),
            "duration_seconds": round(time.perf_counter() - start_tick, 3),
            "input_row_counts": source_counts,
            "output_row_counts": {
                "canonical_leads": len(canonical_leads),
                "activities": len(children["activities.csv"]),
                "opportunities": len(children["opportunities.csv"]),
                "orders": len(children["orders.csv"]),
                "tickets": len(children["tickets.csv"]),
                "lead_scores": len(scores),
                "lifecycle_routing": len(routing),
                "actionable_queue_records": queue_report["total_queue_rows"],
                "suppressed_leads": queue_report["suppressed_leads"],
                "rejects_exported": queue_report["rejects_count"],
            },
            "loaded_row_counts": load_result["loaded_row_counts"],
            "rejected_row_counts": load_result["rejected_row_counts"],
            "reconciliation": reconciliation,
            "queue_report": queue_report,
            "stages": stages,
            "failed_stage": None,
            "error": None,
        }
        _append_run_record(project_root, result)
        LOGGER.info("pipeline_run=%s status=SUCCESS duration_seconds=%.3f", run_id, result["duration_seconds"])
        return result
    except Exception as exc:
        if loaded and db_engine is not None:
            try:
                finalize_run(db_engine, run_id, status="FAILED", error_details=f"stage={active_stage}: {exc}")
            except Exception:
                LOGGER.exception("Could not mark warehouse run %s as FAILED", run_id)
        elif not load_started and db_engine is not None:
            try:
                record_failed_run(
                    db_engine,
                    run_id=run_id,
                    business_as_of_date=as_of,
                    rule_version=route_version,
                    scoring_version=score_version,
                    error_details=f"stage={active_stage}: {type(exc).__name__}: {exc}",
                    source_row_counts=source_counts,
                    started_at=started_utc.replace(tzinfo=None),
                )
            except Exception:
                LOGGER.exception("Could not persist pre-load failure for run %s", run_id)
        finished = datetime.now(timezone.utc)
        record = {
            "run_id": run_id,
            "run_status": "FAILED",
            "business_as_of_date": as_of.isoformat(),
            "routing_version": route_version,
            "scoring_version": score_version,
            "started_at": started_utc.isoformat(),
            "finished_at": finished.isoformat(),
            "duration_seconds": round(time.perf_counter() - start_tick, 3),
            "stages": stages,
            "failed_stage": active_stage,
            "error": f"{type(exc).__name__}: {exc}",
        }
        _append_run_record(project_root, record)
        LOGGER.exception("pipeline_run=%s status=FAILED stage=%s", run_id, active_stage)
        raise PipelineFailure(run_id, active_stage, f"{type(exc).__name__}: {exc}") from exc
    finally:
        if lock_connection is not None:
            try:
                _release_pipeline_lock(lock_connection)
            except Exception:
                LOGGER.exception("Could not cleanly release ETL advisory lock")
        if own_engine and db_engine is not None:
            db_engine.dispose()
