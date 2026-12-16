from datetime import date
import json

import pandas as pd
import pytest

from src import pipeline
from src.config import Settings
from src.extract import SOURCE_FILES


def sample_tables():
    return {
        "leads.csv": pd.DataFrame([{
            "lead_id": "L1", "first_name": "Ava", "last_name": "Stone", "email": "ava@example.com",
            "phone": "1234567890", "company": "Northwind", "company_size": "25", "industry": "Retail",
            "country": "India", "source": "Web", "lead_status": "New", "created_date": "2026-10-01",
            "owner": "Owner",
        }]),
        "activities.csv": pd.DataFrame([{
            "activity_id": "A1", "lead_id": "L1", "activity_type": "web_visit", "activity_date": "2026-11-01",
        }]),
        "opportunities.csv": pd.DataFrame([{
            "opp_id": "O1", "lead_id": "L1", "stage": "Qualification", "amount": "$100.00", "close_date": "2026-12-01",
        }]),
        "orders.csv": pd.DataFrame([{
            "order_id": "R1", "lead_id": "L1", "order_date": "2026-11-01", "amount": "100", "contract_end_date": "2027-11-01",
        }]),
        "tickets.csv": pd.DataFrame([{
            "ticket_id": "T1", "lead_id": "L1", "opened_date": "2026-11-01", "status": "Closed", "severity": "Low",
        }]),
    }


def settings(**overrides):
    base = dict(mysql_host="localhost", mysql_port=3306, mysql_user="u", mysql_password="p",
                mysql_database="crm", business_as_of_date=date(2026, 11, 16), routing_version="route-x",
                scoring_version="score-x", max_row_count_change_pct=0.5, max_rejection_rate=0.2)
    base.update(overrides)
    return Settings(**base)


class EngineStub:
    dialect = type("Dialect", (), {"name": "mysql", "driver": "pymysql"})()


@pytest.fixture(autouse=True)
def mock_mysql_advisory_lock(monkeypatch):
    monkeypatch.setattr(pipeline, "_acquire_pipeline_lock", lambda engine: object())
    monkeypatch.setattr(pipeline, "_release_pipeline_lock", lambda connection: None)


def test_full_pipeline_stage_order_and_rerun_snapshot_keys(monkeypatch, tmp_path):
    monkeypatch.setattr(pipeline, "verify_connection", lambda engine: None)
    monkeypatch.setattr(pipeline, "_previous_successful_counts", lambda engine: None)
    monkeypatch.setattr(pipeline, "extract_all", lambda directory=None: sample_tables())
    monkeypatch.setattr(pipeline, "create_schema", lambda engine: None)
    loads = []
    def load_stub(engine, **kwargs):
        loads.append((kwargs["business_as_of_date"], kwargs["rule_version"], kwargs["scoring_version"]))
        return {"loaded_row_counts": {"leads": 1}, "rejected_row_counts": {}}
    monkeypatch.setattr(pipeline, "load_warehouse", load_stub)
    finalized = []
    monkeypatch.setattr(pipeline, "finalize_run", lambda engine, run_id, **kwargs: finalized.append((run_id, kwargs["status"])))

    first = pipeline.run_pipeline(settings=settings(), engine=EngineStub(), output_dir=tmp_path / "out",
                                  project_root=tmp_path, routing_version="route-x", scoring_version="score-x")
    second = pipeline.run_pipeline(settings=settings(), engine=EngineStub(), output_dir=tmp_path / "out",
                                   project_root=tmp_path, routing_version="route-x", scoring_version="score-x")
    third = pipeline.run_pipeline(settings=settings(), engine=EngineStub(), output_dir=tmp_path / "out",
                                  project_root=tmp_path, routing_version="route-y", scoring_version="score-y")
    expected = [
        "configuration_and_connectivity", "extract_and_input_guardrails", "clean",
        "lead_duplicate_review_and_approved_merges", "activity_deduplication_and_orphan_quarantine",
        "scoring", "lifecycle_routing", "reconciliation_and_rejection_guardrails", "warehouse_schema",
        "transactional_warehouse_load", "queue_and_reject_exports", "final_reporting_and_reconciliation",
    ]
    assert [stage["stage"] for stage in first["stages"]] == expected
    assert first["run_status"] == second["run_status"] == third["run_status"] == "SUCCESS"
    assert loads == [(date(2026, 11, 16), "route-x", "score-x"),
                     (date(2026, 11, 16), "route-x", "score-x"),
                     (date(2026, 11, 16), "route-y", "score-y")]
    assert all(status == "SUCCESS" for _, status in finalized)
    records = [json.loads(line) for line in (tmp_path / "logs" / "pipeline_runs.jsonl").read_text(encoding="utf-8").splitlines()]
    assert len(records) == 3
    assert records[0]["run_status"] == "SUCCESS"
    assert records[0]["duration_seconds"] >= 0


def test_input_guardrails_detect_missing_zero_and_major_change():
    tables = sample_tables()
    with pytest.raises(ValueError, match="Missing source"):
        pipeline.validate_input_quality({"leads.csv": tables["leads.csv"]}, baseline=None, max_row_change=.5)
    tables["tickets.csv"] = tables["tickets.csv"].iloc[0:0]
    with pytest.raises(ValueError, match="zero-row"):
        pipeline.validate_input_quality(tables, baseline=None, max_row_change=.5)
    tables = sample_tables()
    baseline = {name: 1 for name in SOURCE_FILES}
    baseline["leads.csv"] = 4
    with pytest.raises(ValueError, match="row-count change"):
        pipeline.validate_input_quality(tables, baseline=baseline, max_row_change=.5)


def test_pipeline_records_missing_file_failure_and_failed_stage(monkeypatch, tmp_path):
    monkeypatch.setattr(pipeline, "verify_connection", lambda engine: None)
    monkeypatch.setattr(pipeline, "_previous_successful_counts", lambda engine: None)
    monkeypatch.setattr(pipeline, "record_failed_run", lambda *args, **kwargs: None)
    def missing(_directory=None):
        raise FileNotFoundError("orders.csv missing")
    monkeypatch.setattr(pipeline, "extract_all", missing)
    with pytest.raises(pipeline.PipelineFailure, match="extract_and_input_guardrails") as failure:
        pipeline.run_pipeline(settings=settings(), engine=EngineStub(), project_root=tmp_path)
    record = json.loads((tmp_path / "logs" / "pipeline_runs.jsonl").read_text(encoding="utf-8").splitlines()[0])
    assert record["run_status"] == "FAILED"
    assert record["failed_stage"] == "extract_and_input_guardrails"
    assert failure.value.run_id == record["run_id"]
    assert "orders.csv missing" in record["error"]


def test_pipeline_fails_on_zero_row_source_and_logs_failure(monkeypatch, tmp_path):
    monkeypatch.setattr(pipeline, "verify_connection", lambda engine: None)
    monkeypatch.setattr(pipeline, "_previous_successful_counts", lambda engine: None)
    monkeypatch.setattr(pipeline, "record_failed_run", lambda *args, **kwargs: None)
    tables = sample_tables()
    tables["activities.csv"] = tables["activities.csv"].iloc[0:0]
    monkeypatch.setattr(pipeline, "extract_all", lambda directory=None: tables)
    with pytest.raises(pipeline.PipelineFailure, match="zero-row"):
        pipeline.run_pipeline(settings=settings(), engine=EngineStub(), project_root=tmp_path)


def test_post_load_failure_finalizes_database_run_as_failed(monkeypatch, tmp_path):
    monkeypatch.setattr(pipeline, "verify_connection", lambda engine: None)
    monkeypatch.setattr(pipeline, "_previous_successful_counts", lambda engine: None)
    monkeypatch.setattr(pipeline, "extract_all", lambda directory=None: sample_tables())
    monkeypatch.setattr(pipeline, "create_schema", lambda engine: None)
    monkeypatch.setattr(pipeline, "load_warehouse", lambda engine, **kwargs: {"loaded_row_counts": {}, "rejected_row_counts": {}})
    statuses = []
    monkeypatch.setattr(pipeline, "finalize_run", lambda engine, run_id, **kwargs: statuses.append(kwargs["status"]))
    monkeypatch.setattr(pipeline, "export_queues", lambda *args, **kwargs: (_ for _ in ()).throw(OSError("disk unavailable")))
    with pytest.raises(pipeline.PipelineFailure, match="queue_and_reject_exports"):
        pipeline.run_pipeline(settings=settings(), engine=EngineStub(), project_root=tmp_path)
    assert statuses == ["FAILED"]
    run_record = json.loads((tmp_path / "logs" / "pipeline_runs.jsonl").read_text(encoding="utf-8").splitlines()[0])
    assert run_record["run_status"] == "FAILED"
    assert run_record["failed_stage"] == "queue_and_reject_exports"


def test_reconciliation_failure_is_detected():
    counts = {filename: 1 for filename in SOURCE_FILES}
    leads = pd.DataFrame([{"lead_id": "L1"}])
    children = {filename: pd.DataFrame([{"lead_id": "L1"}]) for filename in SOURCE_FILES[1:]}
    children["activities.csv"] = children["activities.csv"].iloc[0:0]
    empty = pd.DataFrame(columns=["source_file", "source_record_id", "field_name", "original_value", "rejection_reason"])
    scores = pd.DataFrame([{"lead_id": "L1"}])
    routes = pd.DataFrame([{"lead_id": "L1"}])
    with pytest.raises(ValueError, match="Reconciliation failed for activities.csv"):
        pipeline.validate_reconciliation(counts, leads, children, 0, empty, scores, routes)


def test_rejection_rate_threshold_is_enforced():
    assert pipeline.validate_rejection_rate(1, 10, .2) == .1
    with pytest.raises(ValueError, match="reject/orphan rate"):
        pipeline.validate_rejection_rate(3, 10, .2)


def test_mysql_advisory_lock_rejects_a_concurrent_pipeline(monkeypatch):
    monkeypatch.undo()
    class Result:
        def __init__(self, value): self.value = value
        def scalar(self): return self.value

    class Connection:
        def __init__(self, value): self.value = value; self.closed = False; self.commits = 0
        def execute(self, *args, **kwargs): return Result(self.value)
        def commit(self): self.commits += 1
        def close(self): self.closed = True

    class Engine:
        dialect = type("Dialect", (), {"name": "mysql", "driver": "pymysql"})()
        def __init__(self, value): self.connection = Connection(value)
        def connect(self): return self.connection

    acquired_engine = Engine(1)
    held = pipeline._acquire_pipeline_lock(acquired_engine)
    assert held is acquired_engine.connection
    pipeline._release_pipeline_lock(held)
    assert held.closed

    competing = Engine(0)
    with pytest.raises(pipeline.PipelineAlreadyRunning):
        pipeline._acquire_pipeline_lock(competing)
    assert competing.connection.closed
