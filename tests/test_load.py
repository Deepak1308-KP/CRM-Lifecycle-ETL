from datetime import date
import uuid

import pandas as pd
import pytest
from sqlalchemy import delete, func, insert, select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from src.config import load_settings
from src.database import create_mysql_engine
from src.load import load_warehouse
from src.schema import (
    activities,
    etl_runs,
    lead_crosswalk,
    lead_scores,
    leads,
    lifecycle_routing,
    metadata,
    opportunities,
    orders,
    quarantine_records,
    tickets,
    create_schema,
)


AS_OF = date(2026, 11, 16)


@pytest.fixture(scope="module")
def engine():
    settings = load_settings()
    if not (settings.mysql_user and settings.mysql_password and settings.mysql_database):
        pytest.skip("MySQL integration settings are not configured")
    db_engine = create_mysql_engine(settings)
    try:
        with db_engine.connect() as connection:
            connection.execute(select(1))
    except SQLAlchemyError as exc:
        db_engine.dispose()
        pytest.skip(f"Configured MySQL is not available for integration tests: {exc}")
    create_schema(db_engine)
    yield db_engine
    db_engine.dispose()


def bundle(prefix: str):
    lead_id = f"{prefix}_L1"
    return {
        "source_leads": pd.DataFrame(
            [{"lead_id": lead_id, "first_name": "Test", "last_name": "Lead", "email": f"{lead_id.lower()}@example.test", "company_size": 20, "created_date": "2026-01-01"}]
        ),
        "activities": pd.DataFrame([{"activity_id": f"{prefix}_A1", "lead_id": lead_id, "lead_id_original": lead_id, "activity_type": "call", "activity_date": "2026-11-10"}]),
        "opportunities": pd.DataFrame([{"opp_id": f"{prefix}_P1", "lead_id": lead_id, "lead_id_original": lead_id, "stage": "Proposal", "amount": 5000.0, "close_date": "2026-12-01"}]),
        "orders": pd.DataFrame([{"order_id": f"{prefix}_O1", "lead_id": lead_id, "lead_id_original": lead_id, "order_date": "2026-01-01", "amount": 5000.0, "contract_end_date": "2027-01-01"}]),
        "tickets": pd.DataFrame([{"ticket_id": f"{prefix}_T1", "lead_id": lead_id, "lead_id_original": lead_id, "opened_date": "2026-11-01", "status": "Open", "severity": "Low"}]),
        "lead_scores": pd.DataFrame([{"lead_id": lead_id, "lead_score": 30, "score_band": "Medium", "score_reason": "Test score", "missing_signals": ()}]),
        "routing": pd.DataFrame([{"lead_id": lead_id, "lifecycle_stage": "SQL", "assigned_team": "Inside Sales", "priority": "P1", "routing_reason": "Test route", "suppressed": False, "lead_score": 30, "routing_review_required": False, "routing_review_reason": ""}]),
    }


def invoke(engine, data, **kwargs):
    return load_warehouse(
        engine,
        **data,
        business_as_of_date=kwargs.pop("business_as_of_date", AS_OF),
        run_id=kwargs.pop("run_id", str(uuid.uuid4())),
        **kwargs,
    )


def cleanup(engine, data, run_ids):
    lead_ids = list(data["source_leads"]["lead_id"])
    with engine.begin() as connection:
        for table in (lifecycle_routing, lead_scores, activities, opportunities, orders, tickets):
            connection.execute(delete(table).where(table.c.lead_id.in_(lead_ids)))
        connection.execute(delete(lead_crosswalk).where(lead_crosswalk.c.source_lead_id.in_(lead_ids)))
        connection.execute(delete(lead_crosswalk).where(lead_crosswalk.c.canonical_lead_id.in_(lead_ids)))
        connection.execute(delete(leads).where(leads.c.source_lead_id.in_(lead_ids)))
        if run_ids:
            connection.execute(delete(quarantine_records).where(quarantine_records.c.run_id.in_(run_ids)))
            connection.execute(delete(etl_runs).where(etl_runs.c.run_id.in_(run_ids)))


def test_schema_creation_is_idempotent_and_tables_exist(engine):
    create_schema(engine)
    create_schema(engine)
    inspector = __import__("sqlalchemy").inspect(engine)
    assert {
        "leads", "activities", "opportunities", "orders", "tickets", "lead_scores",
        "lifecycle_routing", "quarantine_records", "etl_runs", "lead_crosswalk",
    }.issubset(set(inspector.get_table_names()))


def test_primary_key_foreign_key_and_unique_snapshot_constraints(engine):
    data = bundle("constraint_" + uuid.uuid4().hex[:10])
    result = invoke(engine, data)
    run_id = result["run_id"]
    lead_id = data["source_leads"].iloc[0]["lead_id"]
    try:
        with engine.begin() as connection:
            with pytest.raises(IntegrityError):
                connection.execute(insert(leads).values(source_lead_id=lead_id, raw_record={}))
        with engine.begin() as connection:
            with pytest.raises(IntegrityError):
                connection.execute(insert(activities).values(
                    activity_row_key=uuid.uuid4().hex,
                    activity_id="bad_fk",
                    lead_id="missing_parent",
                    source_lead_id="missing_parent",
                    raw_record={},
                ))
        with engine.begin() as connection:
            with pytest.raises(IntegrityError):
                connection.execute(insert(lead_scores).values(
                    lead_id=lead_id,
                    business_as_of_date=AS_OF,
                    scoring_version="scoring-v1",
                    lead_score=1,
                    score_band="Low",
                    score_reason="duplicate snapshot",
                ))
    finally:
        cleanup(engine, data, [run_id])


def test_idempotent_load_and_same_date_rerun_updates_same_snapshot(engine):
    data = bundle("idem_" + uuid.uuid4().hex[:10])
    runs = []
    try:
        first = invoke(engine, data)
        runs.append(first["run_id"])
        second_data = {**data, "lead_scores": data["lead_scores"].copy(), "routing": data["routing"].copy()}
        second_data["lead_scores"].loc[0, "lead_score"] = 35
        second_data["routing"].loc[0, "lead_score"] = 35
        second_data["routing"].loc[0, "routing_reason"] = "Updated same-day reason"
        second = invoke(engine, second_data)
        runs.append(second["run_id"])
        lead_id = data["source_leads"].iloc[0]["lead_id"]
        with engine.connect() as connection:
            assert connection.scalar(select(func.count()).select_from(leads).where(leads.c.source_lead_id == lead_id)) == 1
            assert connection.scalar(select(func.count()).select_from(activities).where(activities.c.activity_id == data["activities"].iloc[0]["activity_id"])) == 1
            assert connection.scalar(select(func.count()).select_from(lead_scores).where(
                lead_scores.c.lead_id == lead_id,
                lead_scores.c.business_as_of_date == AS_OF,
                lead_scores.c.scoring_version == "scoring-v1",
            )) == 1
            assert connection.scalar(select(lead_scores.c.lead_score).where(lead_scores.c.lead_id == lead_id)) == 35
            assert connection.scalar(select(func.count()).select_from(etl_runs).where(etl_runs.c.run_id.in_(runs))) == 2
        assert first["loaded_row_counts"]["leads"] == second["loaded_row_counts"]["leads"] == 1
    finally:
        cleanup(engine, data, runs)


def test_different_business_dates_preserve_classification_history(engine):
    data = bundle("history_" + uuid.uuid4().hex[:10])
    runs = []
    try:
        first = invoke(engine, data, run_id=str(uuid.uuid4()))
        runs.append(first["run_id"])
        second = invoke(engine, data, business_as_of_date=date(2026, 11, 17))
        runs.append(second["run_id"])
        lead_id = data["source_leads"].iloc[0]["lead_id"]
        with engine.connect() as connection:
            count = connection.scalar(select(func.count()).select_from(lifecycle_routing).where(lifecycle_routing.c.lead_id == lead_id))
            assert count == 2
    finally:
        cleanup(engine, data, runs)


def test_orphan_children_are_quarantined_without_foreign_key_failure(engine):
    data = bundle("orphan_" + uuid.uuid4().hex[:10])
    data["activities"] = pd.DataFrame([{"activity_id": "orphan_a", "lead_id": "absent", "activity_type": "call", "activity_date": "2026-11-01"}])
    runs = []
    try:
        result = invoke(engine, data)
        runs.append(result["run_id"])
        assert result["loaded_row_counts"]["activities"] == 0
        with engine.connect() as connection:
            assert connection.scalar(select(func.count()).select_from(activities).where(activities.c.activity_id == "orphan_a")) == 0
            assert connection.scalar(select(func.count()).select_from(quarantine_records).where(quarantine_records.c.run_id == result["run_id"])) == 1
    finally:
        cleanup(engine, data, runs)


def test_transaction_rolls_back_data_and_logs_failure(engine):
    data = bundle("rollback_" + uuid.uuid4().hex[:10])
    data["lead_scores"] = pd.DataFrame([{"lead_id": "missing_score_parent", "lead_score": 30, "score_band": "Medium", "score_reason": "bad FK"}])
    run_id = str(uuid.uuid4())
    try:
        with pytest.raises(RuntimeError, match="transaction rolled back"):
            invoke(engine, data, run_id=run_id)
        lead_id = data["source_leads"].iloc[0]["lead_id"]
        with engine.connect() as connection:
            assert connection.scalar(select(func.count()).select_from(leads).where(leads.c.source_lead_id == lead_id)) == 0
            failed_run = connection.execute(select(etl_runs).where(etl_runs.c.run_id == run_id)).mappings().one()
            assert failed_run["run_status"] == "FAILED"
            assert "IntegrityError" in failed_run["error_details"]
    finally:
        cleanup(engine, data, [run_id])


def test_loaded_row_counts_reconcile_to_transformed_input(engine):
    data = bundle("counts_" + uuid.uuid4().hex[:10])
    data["source_row_counts"] = {"leads.csv": 1, "activities.csv": 1, "opportunities.csv": 1, "orders.csv": 1, "tickets.csv": 1}
    runs = []
    try:
        result = invoke(engine, data)
        runs.append(result["run_id"])
        assert result["loaded_row_counts"]["leads"] == len(data["source_leads"])
        assert result["loaded_row_counts"]["activities"] == len(data["activities"])
        assert result["loaded_row_counts"]["opportunities"] == len(data["opportunities"])
        assert result["loaded_row_counts"]["orders"] == len(data["orders"])
        assert result["loaded_row_counts"]["tickets"] == len(data["tickets"])
        assert result["loaded_row_counts"]["lead_scores"] == len(data["lead_scores"])
        assert result["loaded_row_counts"]["lifecycle_routing"] == len(data["routing"])
    finally:
        cleanup(engine, data, runs)
