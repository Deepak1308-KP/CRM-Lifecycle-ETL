from datetime import date

import pandas as pd
import pytest

from src.routing import (
    RoutingConfig,
    route_leads,
    routing_reconciliation_report,
)


AS_OF = date(2026, 11, 16)
EMPTY_ACTIVITIES = pd.DataFrame(columns=["lead_id", "activity_type", "activity_date"])
EMPTY_OPPORTUNITIES = pd.DataFrame(columns=["lead_id", "opp_id", "stage", "amount", "close_date"])
EMPTY_ORDERS = pd.DataFrame(columns=["lead_id", "order_id", "order_date", "contract_end_date", "amount"])
EMPTY_TICKETS = pd.DataFrame(columns=["lead_id", "ticket_id", "status", "severity", "opened_date"])


def classify(
    *,
    lead_id="L1",
    lead_status="New",
    company_size=100,
    score=0,
    activities=None,
    opportunities=None,
    orders=None,
    tickets=None,
    as_of=AS_OF,
    config=None,
):
    leads = pd.DataFrame(
        [{"lead_id": lead_id, "lead_status": lead_status, "company_size": company_size}]
    )
    scores = pd.DataFrame([{"lead_id": lead_id, "lead_score": score}])
    return route_leads(
        leads,
        activities if activities is not None else EMPTY_ACTIVITIES,
        opportunities if opportunities is not None else EMPTY_OPPORTUNITIES,
        orders if orders is not None else EMPTY_ORDERS,
        tickets if tickets is not None else EMPTY_TICKETS,
        scores,
        as_of_date=as_of,
        config=config,
    ).iloc[0]


def test_each_stage_and_team_assignment():
    cases = [
        (dict(tickets=pd.DataFrame([{"lead_id": "L1", "ticket_id": "T1", "status": "Open", "severity": "High"}])), "Support Escalation", "Service", "P0"),
        (dict(orders=pd.DataFrame([{"lead_id": "L1", "order_id": "O1", "contract_end_date": "2026-12-01"}])), "Renewal Due", "Renewals", "P1"),
        (dict(orders=pd.DataFrame([{"lead_id": "L1", "order_id": "O1", "order_date": "2026-11-01", "contract_end_date": "2027-11-01"}])), "Customer Onboarding", "Customer Success (Onboarding)", "P1"),
        (dict(company_size=600, opportunities=pd.DataFrame([{"lead_id": "L1", "opp_id": "P1", "stage": "Proposal", "amount": 50000}])), "Enterprise Opportunity", "Enterprise Sales", "P1"),
        (dict(lead_status="Qualified"), "SQL", "Inside Sales", "P1"),
        (dict(orders=pd.DataFrame([{"lead_id": "L1", "order_id": "O1", "contract_end_date": "2027-11-01"}])), "Active Customer", "Account Management", "P2"),
        (dict(lead_status="Lost"), "Churned / Lost", "Win-back", "P2"),
        (dict(activities=pd.DataFrame([{"lead_id": "L1", "activity_type": "call", "activity_date": "2026-07-01"}])), "Dormant Lead", "Reactivation", "P3"),
        (dict(activities=pd.DataFrame([{"lead_id": "L1", "activity_type": "web_visit", "activity_date": "2026-11-15"}])), "New Lead / MQL", "Marketing Nurture", "P3"),
    ]
    for kwargs, stage, team, priority in cases:
        routed = classify(**kwargs)
        assert routed["lifecycle_stage"] == stage
        assert routed["assigned_team"] == team
        assert routed["priority"] == priority


def test_high_severity_unresolved_ticket_precedes_renewal():
    routed = classify(
        orders=pd.DataFrame([{"lead_id": "L1", "order_id": "O1", "contract_end_date": "2026-12-01"}]),
        tickets=pd.DataFrame([{"lead_id": "L1", "ticket_id": "T9", "status": "Pending", "severity": "High"}]),
    )
    assert routed["lifecycle_stage"] == "Support Escalation"
    assert "T9" in routed["routing_reason"]


def test_closed_or_low_severity_tickets_do_not_trigger_service():
    routed = classify(
        tickets=pd.DataFrame([{"lead_id": "L1", "ticket_id": "T1", "status": "Closed", "severity": "High"}]),
    )
    assert routed["lifecycle_stage"] == "Dormant Lead"


def test_renewal_precedes_onboarding():
    routed = classify(
        orders=pd.DataFrame(
            [
                {"lead_id": "L1", "order_id": "O1", "order_date": "2026-11-01", "contract_end_date": "2026-12-01"}
            ]
        )
    )
    assert routed["lifecycle_stage"] == "Renewal Due"
    assert routed["assigned_team"] == "Renewals"


def test_onboarding_precedes_enterprise_opportunity():
    routed = classify(
        company_size=1000,
        orders=pd.DataFrame([{"lead_id": "L1", "order_id": "O1", "order_date": "2026-11-10", "contract_end_date": "2027-11-10"}]),
        opportunities=pd.DataFrame([{"lead_id": "L1", "opp_id": "P1", "stage": "Proposal", "amount": 100000}]),
    )
    assert routed["lifecycle_stage"] == "Customer Onboarding"


def test_enterprise_opportunity_precedes_sql():
    routed = classify(
        company_size=500,
        score=90,
        opportunities=pd.DataFrame([{"lead_id": "L1", "opp_id": "P1", "stage": "Negotiation", "amount": 60000}]),
    )
    assert routed["lifecycle_stage"] == "Enterprise Opportunity"
    assert routed["assigned_team"] == "Enterprise Sales"


def test_sql_precedes_active_customer_and_active_customer_precedes_winback():
    open_customer = classify(
        orders=pd.DataFrame([{"lead_id": "L1", "order_id": "O1", "contract_end_date": "2027-11-01"}]),
        opportunities=pd.DataFrame([{"lead_id": "L1", "opp_id": "P1", "stage": "Qualification", "amount": 5000}]),
    )
    assert open_customer["lifecycle_stage"] == "SQL"

    current_customer = classify(
        lead_status="Lost",
        orders=pd.DataFrame([{"lead_id": "L1", "order_id": "O1", "contract_end_date": "2027-11-01"}]),
    )
    assert current_customer["lifecycle_stage"] == "Active Customer"


def test_expired_contract_is_not_active_or_renewal_and_lost_goes_winback():
    routed = classify(
        lead_status="Working",
        orders=pd.DataFrame([{"lead_id": "L1", "order_id": "O1", "contract_end_date": "2026-11-15"}]),
        opportunities=pd.DataFrame([{"lead_id": "L1", "opp_id": "P1", "stage": "Closed Lost", "close_date": "2026-10-01"}]),
    )
    assert routed["lifecycle_stage"] == "Churned / Lost"
    assert routed["assigned_team"] == "Win-back"


def test_disqualified_lead_is_suppressed_and_marketing_low_priority():
    routed = classify(lead_status="DISQUALIFIED", score=95)
    assert routed["lifecycle_stage"] == "New Lead / MQL"
    assert routed["assigned_team"] == "Marketing Nurture"
    assert routed["priority"] == "P3"
    assert bool(routed["suppressed"])
    assert "Disqualified" in routed["routing_reason"]


def test_disqualified_with_urgent_ticket_obeys_service_precedence():
    routed = classify(
        lead_status="Disqualified",
        tickets=pd.DataFrame([{"lead_id": "L1", "ticket_id": "T1", "status": "Escalated", "severity": "High"}]),
    )
    assert routed["lifecycle_stage"] == "Support Escalation"
    assert bool(routed["suppressed"])
    assert routed["priority"] == "P0"


def test_no_valid_recent_activity_routes_dormant_but_future_activity_is_ignored():
    routed = classify(
        activities=pd.DataFrame([{"lead_id": "L1", "activity_type": "meeting", "activity_date": "2026-12-01"}])
    )
    assert routed["lifecycle_stage"] == "Dormant Lead"


def test_historical_expired_customer_without_lost_signal_is_assigned_and_flagged():
    routed = classify(
        lead_status="Working",
        orders=pd.DataFrame([{"lead_id": "L1", "order_id": "O1", "contract_end_date": "2026-10-01"}]),
        activities=pd.DataFrame([{"lead_id": "L1", "activity_type": "call", "activity_date": "2026-11-10"}]),
    )
    assert routed["lifecycle_stage"] == "New Lead / MQL"
    assert bool(routed["routing_review_required"])
    assert "Historical order exists" in routed["routing_review_reason"]


def test_renewal_window_is_inclusive_at_90_days_and_excludes_day_91():
    at_90 = classify(
        orders=pd.DataFrame([{"lead_id": "L1", "order_id": "O1", "contract_end_date": "2027-02-14"}])
    )
    at_91 = classify(
        orders=pd.DataFrame([{"lead_id": "L1", "order_id": "O1", "contract_end_date": "2027-02-15"}])
    )
    assert at_90["lifecycle_stage"] == "Renewal Due"
    assert at_91["lifecycle_stage"] == "Active Customer"


def test_every_canonical_lead_gets_exactly_one_valid_assignment():
    leads = pd.DataFrame([{"lead_id": "L1", "lead_status": "New", "company_size": 10}, {"lead_id": "L2", "lead_status": "Lost", "company_size": 20}])
    scores = pd.DataFrame([{"lead_id": "L1", "lead_score": 0}, {"lead_id": "L2", "lead_score": 40}])
    routes = route_leads(leads, EMPTY_ACTIVITIES, EMPTY_OPPORTUNITIES, EMPTY_ORDERS, EMPTY_TICKETS, scores, as_of_date=AS_OF)
    assert routes["lead_id"].is_unique
    assert set(routes["lead_id"]) == {"L1", "L2"}
    assert routes["lifecycle_stage"].notna().all()
    assert routes["assigned_team"].notna().all()
    assert routes["routing_reason"].str.len().gt(0).all()


def test_routing_is_deterministic_for_identical_inputs_and_date():
    leads = pd.DataFrame([{"lead_id": "L1", "lead_status": "New", "company_size": 500}])
    opps = pd.DataFrame([{"lead_id": "L1", "opp_id": "P1", "stage": "Proposal", "amount": 30000}])
    scores = pd.DataFrame([{"lead_id": "L1", "lead_score": 20}])
    first = route_leads(leads, EMPTY_ACTIVITIES, opps, EMPTY_ORDERS, EMPTY_TICKETS, scores, as_of_date=AS_OF)
    second = route_leads(leads, EMPTY_ACTIVITIES, opps, EMPTY_ORDERS, EMPTY_TICKETS, scores, as_of_date=AS_OF)
    pd.testing.assert_frame_equal(first, second)
    assert first.loc[0, "business_as_of_date"] == "2026-11-16"


def test_missing_or_duplicate_scores_fail_instead_of_silently_assigning():
    leads = pd.DataFrame([{"lead_id": "L1", "lead_status": "New", "company_size": 10}])
    with pytest.raises(ValueError, match="Score coverage"):
        route_leads(leads, EMPTY_ACTIVITIES, EMPTY_OPPORTUNITIES, EMPTY_ORDERS, EMPTY_TICKETS, pd.DataFrame(columns=["lead_id", "lead_score"]), as_of_date=AS_OF)
    with pytest.raises(ValueError, match="one score per"):
        route_leads(leads, EMPTY_ACTIVITIES, EMPTY_OPPORTUNITIES, EMPTY_ORDERS, EMPTY_TICKETS, pd.DataFrame([{"lead_id": "L1", "lead_score": 1}, {"lead_id": "L1", "lead_score": 2}]), as_of_date=AS_OF)


def test_routing_reconciliation_report_counts_all_dimensions():
    leads = pd.DataFrame([{"lead_id": "L1", "lead_status": "Disqualified", "company_size": 1}])
    scores = pd.DataFrame([{"lead_id": "L1", "lead_score": 0}])
    routes = route_leads(leads, EMPTY_ACTIVITIES, EMPTY_OPPORTUNITIES, EMPTY_ORDERS, EMPTY_TICKETS, scores, as_of_date=AS_OF)
    report = routing_reconciliation_report(leads, routes)
    assert report["total_canonical_leads"] == 1
    assert report["total_routed_leads"] == 1
    assert report["suppressed_lead_count"] == 1
    assert report["unassigned_lead_count"] == 0
    assert report["duplicate_routing_count"] == 0
    assert report["leads_per_team"]["Marketing Nurture"] == 1


def test_custom_routing_config_changes_sql_threshold():
    routed = classify(score=45, config=RoutingConfig(sql_threshold=40))
    assert routed["lifecycle_stage"] == "SQL"
