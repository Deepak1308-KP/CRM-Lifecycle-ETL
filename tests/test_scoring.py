from datetime import date

import pandas as pd
import pytest

from src.scoring import ScoringConfig, score_leads, summarize_scores


AS_OF = date(2026, 11, 16)


def lead_frame(*ids, **extra):
    rows = [{"lead_id": lead_id, **extra} for lead_id in ids]
    return pd.DataFrame(rows)


def test_minimum_and_maximum_score_bounds():
    leads = lead_frame("L0", company_size=0)
    zero = score_leads(leads, as_of_date=AS_OF)
    assert zero.loc[0, "lead_score"] == 0
    assert zero.loc[0, "score_band"] == "Low"

    leads = lead_frame("L1", company_size=1000)
    activities = pd.DataFrame(
        [{"lead_id": "L1", "activity_type": "demo_request", "activity_date": "2026-11-15"} for _ in range(20)]
    )
    opportunities = pd.DataFrame(
        [{"lead_id": "L1", "opp_id": "P1", "stage": "Negotiation", "amount": 120000}]
    )
    orders = pd.DataFrame([{"lead_id": "L1", "order_id": "O1"}])
    maximum = score_leads(
        leads,
        activities,
        opportunities,
        orders,
        as_of_date=AS_OF,
    )
    assert maximum.loc[0, "lead_score"] == 100
    assert maximum.loc[0, "score_band"] == "High"


def test_future_activities_do_not_contribute():
    leads = lead_frame("L1")
    activities = pd.DataFrame(
        [
            {"lead_id": "L1", "activity_type": "meeting", "activity_date": "2026-11-17"},
            {"lead_id": "L1", "activity_type": "web_visit", "activity_date": "2026-11-16"},
        ]
    )
    scored = score_leads(leads, activities, as_of_date=AS_OF)
    assert scored.loc[0, "lead_score"] == 1
    assert "meeting" not in scored.loc[0, "score_reason"]


def test_activity_recency_changes_contribution():
    leads = lead_frame("recent", "older")
    activities = pd.DataFrame(
        [
            {"lead_id": "recent", "activity_type": "meeting", "activity_date": "2026-11-01"},
            {"lead_id": "older", "activity_type": "meeting", "activity_date": "2026-10-01"},
        ]
    )
    scored = score_leads(leads, activities, as_of_date=AS_OF).set_index("lead_id")
    assert scored.loc["recent", "lead_score"] == 10
    assert scored.loc["older", "lead_score"] == 5
    assert scored.loc["recent", "lead_score"] > scored.loc["older", "lead_score"]


def test_activity_types_use_different_configured_weights():
    leads = lead_frame("visit", "demo")
    activities = pd.DataFrame(
        [
            {"lead_id": "visit", "activity_type": "web_visit", "activity_date": "2026-11-15"},
            {"lead_id": "demo", "activity_type": "demo_request", "activity_date": "2026-11-15"},
        ]
    )
    scored = score_leads(leads, activities, as_of_date=AS_OF).set_index("lead_id")
    assert scored.loc["visit", "lead_score"] == 1
    assert scored.loc["demo", "lead_score"] == 12

    custom = ScoringConfig(activity_weights={"web_visit": 20}, sql_threshold=20)
    customized = score_leads(
        lead_frame("visit"),
        activities.iloc[[0]],
        as_of_date=AS_OF,
        config=custom,
    )
    assert customized.loc[0, "lead_score"] == 20
    assert customized.loc[0, "score_band"] == "High"


def test_missing_activity_and_other_signals_do_not_crash_or_inflate_score():
    scored = score_leads(lead_frame("L1", company_size=pd.NA), as_of_date=AS_OF)
    assert scored.loc[0, "lead_score"] == 0
    assert scored.loc[0, "score_band"] == "Low"
    assert set(scored.loc[0, "missing_signals"]) == {
        "activity",
        "opportunity",
        "company_size",
        "order",
    }
    summary = summarize_scores(scored)
    assert summary["missing_signal_counts"]["activity"] == 1
    assert summary["missing_signal_counts"]["opportunity"] == 1


def test_opportunity_stage_and_amount_affect_score_with_explanation():
    leads = lead_frame("qualification", "negotiation")
    opportunities = pd.DataFrame(
        [
            {"lead_id": "qualification", "opp_id": "P1", "stage": "Qualification", "amount": 5000},
            {"lead_id": "negotiation", "opp_id": "P2", "stage": "Negotiation", "amount": "$120,000"},
        ]
    )
    scored = score_leads(leads, opportunities=opportunities, as_of_date=AS_OF).set_index("lead_id")
    assert scored.loc["qualification", "lead_score"] == 6
    assert scored.loc["negotiation", "lead_score"] == 21
    assert "stage negotiation" in scored.loc["negotiation", "score_reason"]
    assert "amount band" in scored.loc["negotiation", "score_reason"]


def test_multiple_opportunities_use_best_signal_without_row_multiplication():
    leads = lead_frame("L1")
    opportunities = pd.DataFrame(
        [
            {"lead_id": "L1", "opp_id": "P1", "stage": "Proposal", "amount": 50000},
            {"lead_id": "L1", "opp_id": "P2", "stage": "Negotiation", "amount": 100000},
        ]
    )
    scored = score_leads(leads, opportunities=opportunities, as_of_date=AS_OF)
    assert scored.loc[0, "lead_score"] == 21
    assert "P2" in scored.loc[0, "score_reason"]


def test_scoring_is_deterministic_for_same_inputs_and_as_of_date():
    leads = lead_frame("L1", company_size=250)
    activities = pd.DataFrame(
        [
            {"lead_id": "L1", "activity_type": "call", "activity_date": "2026-11-14"},
            {"lead_id": "L1", "activity_type": "form_submit", "activity_date": "2026-10-01"},
        ]
    )
    first = score_leads(leads, activities, as_of_date=AS_OF)
    second = score_leads(leads, activities, as_of_date=AS_OF)
    pd.testing.assert_frame_equal(first, second)
    assert first.loc[0, "score_calculated_at"] == "2026-11-16"


def test_exactly_one_score_per_canonical_lead_and_summary():
    leads = lead_frame("L1", "L2", "L3")
    scored = score_leads(leads, as_of_date=AS_OF)
    assert len(scored) == 3
    assert scored["lead_id"].is_unique
    assert set(scored.columns).issuperset(
        {"lead_id", "lead_score", "score_band", "score_reason", "score_calculated_at"}
    )
    summary = summarize_scores(scored)
    assert summary["total_scored_leads"] == 3
    assert sum(summary["score_band_counts"].values()) == 3
    assert summary["average_score"] == 0.0


def test_duplicate_canonical_lead_ids_raise_clear_error():
    with pytest.raises(ValueError, match="one nonmissing row"):
        score_leads(lead_frame("L1", "L1"), as_of_date=AS_OF)
