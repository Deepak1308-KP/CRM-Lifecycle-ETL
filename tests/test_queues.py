import csv

import pandas as pd
import pytest

from src.queues import (
    QUEUE_FIELDS,
    REJECT_FIELDS,
    TEAM_FILES,
    export_queues,
)


def data_frames():
    leads = []
    routes = []
    team_stage = {
        "Inside Sales": "SQL",
        "Enterprise Sales": "Enterprise Opportunity",
        "Customer Success (Onboarding)": "Customer Onboarding",
        "Service": "Support Escalation",
        "Renewals": "Renewal Due",
        "Win-back": "Churned / Lost",
        "Account Management": "Active Customer",
        "Marketing Nurture": "New Lead / MQL",
        "Reactivation": "Dormant Lead",
    }
    for index, (team, stage) in enumerate(team_stage.items(), start=1):
        lead_id = f"L{index}"
        leads.append({
            "lead_id": lead_id,
            "first_name": f"First{index}",
            "last_name": f"Last{index}",
            "email": f"user{index}@example.com",
            "phone": "1234567890",
            "company": f"Company {index}",
            "country": "India",
        })
        routes.append({
            "lead_id": lead_id,
            "lifecycle_stage": stage,
            "assigned_team": team,
            "priority": "P1",
            "lead_score": 100 - index,
            "routing_reason": f"Reason for {lead_id}",
            "suppressed": False,
            "business_as_of_date": "2026-11-16",
        })
    leads.append({
        "lead_id": "L10", "first_name": "Suppressed", "last_name": "Lead", "email": None,
        "phone": None, "company": "Suppressed Co", "country": "United States",
    })
    routes.append({
        "lead_id": "L10", "lifecycle_stage": "New Lead / MQL", "assigned_team": "Marketing Nurture",
        "priority": "P3", "lead_score": 0, "routing_reason": "Disqualified", "suppressed": True,
        "business_as_of_date": "2026-11-16",
    })
    rejects = pd.DataFrame([{
        "source_file": "leads.csv", "source_record_id": "Lbad", "field_name": "email",
        "original_value": "not-an-email", "rejection_reason": "Invalid email format",
    }])
    return pd.DataFrame(leads), pd.DataFrame(routes), rejects


def test_correct_team_to_queue_mapping_and_suppression(tmp_path):
    leads, routing, rejects = data_frames()
    summary = export_queues(leads, routing, rejects, tmp_path)

    for team, filename in TEAM_FILES.items():
        frame = pd.read_csv(tmp_path / filename)
        assert frame["assigned_team"].eq(team).all()
        assert frame["lead_id"].tolist() == [f"L{list(TEAM_FILES).index(team)+1}"]
    suppressed = pd.read_csv(tmp_path / "suppressed_leads.csv")
    assert suppressed["lead_id"].tolist() == ["L10"]
    assert suppressed.loc[0, "assigned_team"] == "Marketing Nurture"
    assert suppressed.loc[0, "lifecycle_stage"] == "New Lead / MQL"
    assert bool(suppressed.loc[0, "suppressed"])
    assert summary["suppressed_leads"] == 1


def test_every_actionable_lead_appears_once_and_counts_reconcile(tmp_path):
    leads, routing, rejects = data_frames()
    summary = export_queues(leads, routing, rejects, tmp_path)
    actionable_ids = []
    for filename in TEAM_FILES.values():
        actionable_ids.extend(pd.read_csv(tmp_path / filename)["lead_id"].tolist())
    assert len(actionable_ids) == len(set(actionable_ids)) == 9
    assert set(actionable_ids) == set(routing.loc[~routing["suppressed"], "lead_id"])
    assert summary["total_canonical_leads"] == 10
    assert summary["total_queue_rows"] + summary["suppressed_leads"] == 10
    assert summary["records_reconciled"] == 10


def test_priority_then_score_sorting(tmp_path):
    leads, routing, rejects = data_frames()
    leads = pd.concat([leads, pd.DataFrame([
        {"lead_id": "L11", "first_name": "High", "last_name": "Priority", "company": "A"},
        {"lead_id": "L12", "first_name": "High", "last_name": "Score", "company": "B"},
        {"lead_id": "L13", "first_name": "Low", "last_name": "Priority", "company": "C"},
    ])], ignore_index=True)
    routing = pd.concat([routing, pd.DataFrame([
        {"lead_id": "L11", "lifecycle_stage": "Support Escalation", "assigned_team": "Service", "priority": "P0", "lead_score": 20, "routing_reason": "urgent", "suppressed": False},
        {"lead_id": "L12", "lifecycle_stage": "Support Escalation", "assigned_team": "Service", "priority": "P0", "lead_score": 80, "routing_reason": "urgent", "suppressed": False},
        {"lead_id": "L13", "lifecycle_stage": "Support Escalation", "assigned_team": "Service", "priority": "P1", "lead_score": 99, "routing_reason": "followup", "suppressed": False},
    ])], ignore_index=True)
    export_queues(leads, routing, rejects, tmp_path)
    service = pd.read_csv(tmp_path / "service.csv")
    assert service["lead_id"].tolist() == ["L12", "L11", "L13", "L4"]


def test_reject_export_preserves_rejection_reasons(tmp_path):
    leads, routing, rejects = data_frames()
    export_queues(leads, routing, rejects, tmp_path)
    with (tmp_path / "rejects.csv").open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    assert list(rows[0]) == REJECT_FIELDS
    assert rows[0]["source_record_id"] == "Lbad"
    assert rows[0]["original_value"] == "not-an-email"
    assert rows[0]["rejection_reason"] == "Invalid email format"


def test_empty_queues_still_include_headers(tmp_path):
    leads = pd.DataFrame([{"lead_id": "L1", "first_name": "Only", "last_name": "Lead"}])
    routing = pd.DataFrame([{
        "lead_id": "L1", "lifecycle_stage": "Dormant Lead", "assigned_team": "Reactivation",
        "priority": "P3", "lead_score": 0, "routing_reason": "Dormant", "suppressed": False,
        "business_as_of_date": "2026-11-16",
    }])
    summary = export_queues(leads, routing, pd.DataFrame(columns=REJECT_FIELDS), tmp_path)
    for team, filename in TEAM_FILES.items():
        with (tmp_path / filename).open(encoding="utf-8", newline="") as handle:
            reader = csv.reader(handle)
            header = next(reader)
            rows = list(reader)
        assert header == QUEUE_FIELDS
        assert len(rows) == (1 if team == "Reactivation" else 0)
    with (tmp_path / "rejects.csv").open(encoding="utf-8", newline="") as handle:
        assert next(csv.reader(handle)) == REJECT_FIELDS
        assert list(csv.reader(handle)) == []
    assert summary["queue_counts"]["reactivation.csv"] == 1


def test_queue_input_mismatch_fails_instead_of_silently_dropping(tmp_path):
    leads, routing, rejects = data_frames()
    with pytest.raises(ValueError, match="Canonical lead/routing mismatch"):
        export_queues(leads, routing.iloc[:-1], rejects, tmp_path)
