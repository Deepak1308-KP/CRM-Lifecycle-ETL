import pandas as pd

from src.deduplicate import (
    deduplicate_activities,
    deduplicate_leads,
    find_lead_duplicate_candidates,
)
from src.quarantine import remap_and_quarantine_children


def lead_rows():
    return pd.DataFrame(
        [
            {"lead_id": "L1", "first_name": "Alex", "last_name": "Smith", "email": " alex@example.com ", "company": "Acme Inc"},
            {"lead_id": "L2", "first_name": " ALEX ", "last_name": "Smith", "email": "ALEX@example.com", "company": " ACME INC "},
            {"lead_id": "L3", "first_name": "Alex", "last_name": "Jones", "email": "alex.jones@example.com", "company": "Other Co"},
            {"lead_id": "L4", "first_name": "Alex", "last_name": "Smith", "email": "different@example.com", "company": "Acme Inc"},
        ]
    )


def test_confirmed_duplicate_lead_merge_requires_explicit_approval():
    leads = lead_rows()
    canonical, crosswalk, candidates, merge_audit = deduplicate_leads(leads, {"L2": "L1"})

    assert set(canonical["lead_id"]) == {"L1", "L3", "L4"}
    assert crosswalk.loc[crosswalk["source_lead_id"] == "L2", "canonical_lead_id"].iloc[0] == "L1"
    assert bool(crosswalk.loc[crosswalk["source_lead_id"] == "L2", "merge_authorized"].iloc[0])
    assert len(candidates) == 1
    assert merge_audit.iloc[0]["source_record"]["email"] == "ALEX@example.com"
    assert "L2" in set(leads["lead_id"])  # input/source rows are not mutated or erased


def test_possible_duplicate_is_reviewed_and_not_merged_by_default():
    canonical, crosswalk, candidates, _ = deduplicate_leads(lead_rows())

    assert len(canonical) == 4
    assert len(candidates) == 1
    assert candidates.iloc[0]["review_status"] == "review_required"
    assert not crosswalk["merge_authorized"].any()
    assert len(find_lead_duplicate_candidates(lead_rows())) == 1


def test_similar_names_without_composite_identity_match_are_not_candidates():
    leads = lead_rows().iloc[[0, 3]].copy()
    assert find_lead_duplicate_candidates(leads).empty


def test_crosswalk_maps_every_source_id_and_keeps_source_identifier():
    canonical, crosswalk, _, _ = deduplicate_leads(lead_rows())
    assert set(crosswalk["source_lead_id"]) == {"L1", "L2", "L3", "L4"}
    assert set(crosswalk["canonical_lead_id"]) == {"L1", "L2", "L3", "L4"}
    assert set(canonical["lead_id"]) == {"L1", "L2", "L3", "L4"}


def test_activity_exact_repeated_id_is_removed_and_audited_distinct_activity_kept():
    activities = pd.DataFrame(
        [
            {"activity_id": "A1", "lead_id": "L1", "activity_type": "call", "activity_date": "2026-01-01"},
            {"activity_id": "A1", "lead_id": "L1", "activity_type": "call", "activity_date": "2026-01-01"},
            {"activity_id": "A2", "lead_id": "L1", "activity_type": "call", "activity_date": "2026-01-01"},
        ]
    )

    kept, audit, conflicts = deduplicate_activities(activities)
    assert len(kept) == 2
    assert kept["activity_id"].tolist() == ["A1", "A2"]
    assert len(audit) == 1
    assert audit.iloc[0]["source_record_id"] == "A1"
    assert "Exact repeated" in audit.iloc[0]["reason"]
    assert conflicts.empty


def test_conflicting_activity_id_rows_are_retained_for_review():
    activities = pd.DataFrame(
        [
            {"activity_id": "A1", "lead_id": "L1", "activity_type": "call"},
            {"activity_id": "A1", "lead_id": "L2", "activity_type": "meeting"},
        ]
    )
    kept, audit, conflicts = deduplicate_activities(activities)
    assert len(kept) == 2
    assert audit.empty
    assert len(conflicts) == 1


def test_orphan_activities_are_quarantined_and_valid_rows_remain_linked():
    children = {
        "activities.csv": pd.DataFrame(
            [
                {"activity_id": "A1", "lead_id": "L1"},
                {"activity_id": "A2", "lead_id": "MISSING"},
            ]
        )
    }
    valid, quarantine = remap_and_quarantine_children(children, {"L1"})
    assert valid["activities.csv"]["activity_id"].tolist() == ["A1"]
    assert len(quarantine) == 1
    assert quarantine.iloc[0]["source_file"] == "activities.csv"
    assert quarantine.iloc[0]["source_record_id"] == "A2"
    assert quarantine.iloc[0]["field_name"] == "lead_id"
    assert quarantine.iloc[0]["original_value"] == "MISSING"


def test_orphan_orders_and_tickets_are_quarantined():
    children = {
        "orders.csv": pd.DataFrame([{"order_id": "O1", "lead_id": "BAD-ORDER"}]),
        "tickets.csv": pd.DataFrame([{"ticket_id": "T1", "lead_id": "BAD-TICKET"}]),
    }
    valid, quarantine = remap_and_quarantine_children(children, {"L1"})
    assert valid["orders.csv"].empty
    assert valid["tickets.csv"].empty
    assert set(quarantine["source_file"]) == {"orders.csv", "tickets.csv"}
    assert set(quarantine["source_record_id"]) == {"O1", "T1"}
    assert quarantine["rejection_reason"].str.contains("does not resolve").all()


def test_children_remap_only_approved_aliases_and_keep_original_lead_id():
    leads = lead_rows()
    _, crosswalk, _, _ = deduplicate_leads(leads, {"L2": "L1"})
    children = {
        "orders.csv": pd.DataFrame(
            [
                {"order_id": "O1", "lead_id": "L2", "lead_id_original": "L2"},
                {"order_id": "O2", "lead_id": "L3", "lead_id_original": "L3"},
            ]
        )
    }
    valid, quarantine = remap_and_quarantine_children(children, {"L1", "L3", "L4"}, crosswalk)
    result = valid["orders.csv"]
    assert result["lead_id"].tolist() == ["L1", "L3"]
    assert result["lead_id_original"].tolist() == ["L2", "L3"]
    assert result["order_id"].tolist() == ["O1", "O2"]
    assert quarantine.empty


def test_no_unapproved_merge_leaves_child_lead_id_unchanged():
    _, crosswalk, _, _ = deduplicate_leads(lead_rows())
    children = {"tickets.csv": pd.DataFrame([{"ticket_id": "T1", "lead_id": "L2"}])}
    valid, quarantine = remap_and_quarantine_children(children, {"L1", "L2", "L3", "L4"}, crosswalk)
    assert valid["tickets.csv"].loc[0, "lead_id"] == "L2"
    assert valid["tickets.csv"].loc[0, "lead_id_original"] == "L2"
    assert quarantine.empty
