"""Deterministic lifecycle classification and team routing."""

from dataclasses import dataclass
from datetime import date
from typing import Mapping

import pandas as pd

from src.config import load_settings
from src.scoring import ScoringConfig


STAGE_TEAM_PRIORITY = {
    "Support Escalation": ("Service", "P0"),
    "Renewal Due": ("Renewals", "P1"),
    "Customer Onboarding": ("Customer Success (Onboarding)", "P1"),
    "Enterprise Opportunity": ("Enterprise Sales", "P1"),
    "SQL": ("Inside Sales", "P1"),
    "Active Customer": ("Account Management", "P2"),
    "Churned / Lost": ("Win-back", "P2"),
    "Dormant Lead": ("Reactivation", "P3"),
    "New Lead / MQL": ("Marketing Nurture", "P3"),
}
VALID_STAGES = set(STAGE_TEAM_PRIORITY)
VALID_TEAMS = {team for team, _ in STAGE_TEAM_PRIORITY.values()}
OPEN_OPPORTUNITY_STAGES = {"qualification", "proposal", "negotiation"}
UNRESOLVED_TICKET_STATUSES = {"open", "pending", "escalated"}


@dataclass(frozen=True)
class RoutingConfig:
    """Provisional routing cutoffs, matching the current written design."""

    renewal_window_days: int = 90
    onboarding_days: int = 30
    enterprise_min_company_size: int = 500
    sql_threshold: int = 60
    dormant_days: int = 90


def _missing(value: object) -> bool:
    return value is None or pd.isna(value) or str(value).strip() == ""


def _normalized(value: object) -> str:
    return "" if _missing(value) else str(value).strip().casefold()


def _timestamp(value: object) -> pd.Timestamp | None:
    if _missing(value):
        return None
    parsed = pd.to_datetime(value, errors="coerce")
    if pd.isna(parsed):
        return None
    return pd.Timestamp(parsed).normalize()


def _record_map(frame: pd.DataFrame | None) -> dict[str, list[dict[str, object]]]:
    result: dict[str, list[dict[str, object]]] = {}
    if frame is None or "lead_id" not in frame.columns:
        return result
    for _, row in frame.iterrows():
        if not _missing(row["lead_id"]):
            result.setdefault(str(row["lead_id"]), []).append(row.to_dict())
    return result


def _latest_lost_opportunity(opps: list[dict[str, object]]) -> tuple[dict[str, object] | None, bool]:
    """Return latest closed opportunity and whether its ordering is ambiguous."""
    closed = [
        row for row in opps
        if _normalized(row.get("stage")) in {"closed won", "closed lost"}
    ]
    if not closed:
        return None, False
    dated = [(row, _timestamp(row.get("close_date"))) for row in closed]
    if any(parsed is None for _, parsed in dated):
        return None, True
    dated.sort(key=lambda item: (item[1], str(item[0].get("opp_id", ""))))
    return dated[-1][0], False


def _best_open_opportunity(opps: list[dict[str, object]]) -> dict[str, object] | None:
    current = [row for row in opps if _normalized(row.get("stage")) in OPEN_OPPORTUNITY_STAGES]
    if not current:
        return None
    current.sort(
        key=lambda row: (
            -float(row.get("amount") or 0) if not _missing(row.get("amount")) else 0,
            _normalized(row.get("stage")),
            str(row.get("opp_id", "")),
        )
    )
    return current[0]


def _order_dates(rows: list[dict[str, object]]) -> list[tuple[dict[str, object], pd.Timestamp | None]]:
    return [(row, _timestamp(row.get("contract_end_date"))) for row in rows]


def route_leads(
    canonical_leads: pd.DataFrame,
    activities: pd.DataFrame,
    opportunities: pd.DataFrame,
    orders: pd.DataFrame,
    tickets: pd.DataFrame,
    scores: pd.DataFrame,
    *,
    as_of_date: date | None = None,
    config: RoutingConfig | None = None,
) -> pd.DataFrame:
    """Assign one documented lifecycle stage/team/priority to each lead.

    Child DataFrames must already be deduplicated/remapped/quarantined. A score
    row is required for every canonical lead. Anything outside the documented
    rules falls back to MQL/Nurture with an explicit review flag and reason.
    """
    required_lead_columns = {"lead_id", "lead_status", "company_size"}
    if not required_lead_columns.issubset(canonical_leads.columns):
        raise ValueError(f"canonical_leads must include {sorted(required_lead_columns)}")
    lead_ids = canonical_leads["lead_id"].astype("string")
    if lead_ids.isna().any() or lead_ids.duplicated().any():
        raise ValueError("canonical_leads must have unique, nonmissing canonical lead_id values")
    score_columns = {"lead_id", "lead_score"}
    if not score_columns.issubset(scores.columns):
        raise ValueError("scores must include lead_id and lead_score")
    if scores["lead_id"].astype("string").duplicated().any():
        raise ValueError("scores must contain exactly one score per canonical lead")

    lead_id_set = set(lead_ids.astype(str))
    score_map = {str(row.lead_id): row.lead_score for row in scores.itertuples(index=False)}
    missing_scores = lead_id_set - set(score_map)
    extra_scores = set(score_map) - lead_id_set
    if missing_scores or extra_scores:
        raise ValueError(
            "Score coverage must exactly match canonical leads; "
            f"missing={sorted(missing_scores)}, extra={sorted(extra_scores)}"
        )

    effective_date = as_of_date or load_settings().business_as_of_date
    as_of = pd.Timestamp(effective_date).normalize()
    rules = config or RoutingConfig()
    activity_map = _record_map(activities)
    opportunity_map = _record_map(opportunities)
    order_map = _record_map(orders)
    ticket_map = _record_map(tickets)
    output: list[dict[str, object]] = []

    for _, lead in canonical_leads.iterrows():
        lead_id = str(lead["lead_id"])
        lead_score = int(float(score_map[lead_id]))
        lead_status = _normalized(lead.get("lead_status"))
        lead_activities = activity_map.get(lead_id, [])
        lead_opps = opportunity_map.get(lead_id, [])
        lead_orders = order_map.get(lead_id, [])
        lead_tickets = ticket_map.get(lead_id, [])
        route_review = False
        review_reason = ""

        # 1. Support Escalation has absolute precedence, including for leads.
        qualifying_tickets = [
            row for row in lead_tickets
            if _normalized(row.get("severity")) == "high"
            and _normalized(row.get("status")) in UNRESOLVED_TICKET_STATUSES
        ]
        if qualifying_tickets:
            qualifying_tickets.sort(key=lambda row: str(row.get("ticket_id", "")))
            ticket = qualifying_tickets[0]
            stage = "Support Escalation"
            reason = (
                f"High-severity unresolved ticket {ticket.get('ticket_id', '(unknown ID)')} "
                f"is {str(ticket.get('status', '')).strip()}; Service takes precedence."
            )
        elif lead_status == "disqualified":
            # Assignment-required suppression path; no lifecycle action is sent.
            stage = "New Lead / MQL"
            reason = "Lead status is Disqualified; assigned to Marketing Nurture with suppression enabled."
        else:
            order_date_rows = _order_dates(lead_orders)
            customer = bool(lead_orders)
            active_contracts = [
                (row, end_date) for row, end_date in order_date_rows
                if end_date is not None and end_date >= as_of
            ]
            renewal_cutoff = as_of + pd.Timedelta(days=rules.renewal_window_days)
            renewals = [
                (row, end_date) for row, end_date in active_contracts
                if as_of <= end_date <= renewal_cutoff
            ]

            # 2. Renewal due.
            if renewals:
                renewals.sort(key=lambda item: (item[1], str(item[0].get("order_id", ""))))
                order, end_date = renewals[0]
                days = (end_date - as_of).days
                stage = "Renewal Due"
                reason = (
                    f"Contract on order {order.get('order_id', '(unknown ID)')} ends "
                    f"{end_date.date().isoformat()} ({days} days); renewal outreach is due."
                )
            else:
                # 3. Customer onboarding, based on the latest order date within 30 days.
                recent_orders = []
                for row in lead_orders:
                    order_date = _timestamp(row.get("order_date"))
                    if order_date is not None and as_of - pd.Timedelta(days=rules.onboarding_days) <= order_date <= as_of:
                        recent_orders.append((row, order_date))
                if recent_orders:
                    recent_orders.sort(key=lambda item: (item[1], str(item[0].get("order_id", ""))), reverse=True)
                    order, order_date = recent_orders[0]
                    stage = "Customer Onboarding"
                    reason = (
                        f"Recent order {order.get('order_id', '(unknown ID)')} dated "
                        f"{order_date.date().isoformat()}; Customer Success onboarding follow-up is due."
                    )
                else:
                    open_opp = _best_open_opportunity(lead_opps)
                    try:
                        company_size = int(float(lead.get("company_size"))) if not _missing(lead.get("company_size")) else None
                    except (TypeError, ValueError, OverflowError):
                        company_size = None

                    # 4. Enterprise opportunity.
                    if open_opp is not None and company_size is not None and company_size >= rules.enterprise_min_company_size:
                        stage = "Enterprise Opportunity"
                        amount = open_opp.get("amount")
                        amount_text = f" valued at {amount}" if not _missing(amount) else ""
                        reason = (
                            f"Open {open_opp.get('stage')} opportunity {open_opp.get('opp_id', '(unknown ID)')}"
                            f"{amount_text} for an enterprise-size account."
                        )
                    # 5. SQL, including current opportunity, Qualified status, or score cutline.
                    elif (
                        open_opp is not None
                        or lead_status == "qualified"
                        or lead_score >= rules.sql_threshold
                    ):
                        stage = "SQL"
                        if open_opp is not None:
                            signal = f"open opportunity {open_opp.get('opp_id', '(unknown ID)')}"
                        elif lead_status == "qualified":
                            signal = "normalized lead_status Qualified"
                        else:
                            signal = f"lead score {lead_score} meets the {rules.sql_threshold} SQL threshold"
                        reason = f"Lead meets SQL criteria through {signal}; Inside Sales follow-up."
                    # 6. Active customer/account management.
                    elif active_contracts:
                        active_contracts.sort(key=lambda item: (item[1], str(item[0].get("order_id", ""))))
                        order, end_date = active_contracts[-1]
                        stage = "Active Customer"
                        reason = (
                            f"Active contract on order {order.get('order_id', '(unknown ID)')} runs through "
                            f"{end_date.date().isoformat()}; Account Management owns the relationship."
                        )
                    else:
                        # 7. Win-back from lead status or latest closed opportunity.
                        latest_closed, ambiguous_closed_dates = _latest_lost_opportunity(lead_opps)
                        is_lost = lead_status == "lost" or (
                            latest_closed is not None
                            and _normalized(latest_closed.get("stage")) == "closed lost"
                        )
                        if is_lost:
                            stage = "Churned / Lost"
                            reason = (
                                "Lead is marked Lost; consider win-back."
                                if lead_status == "lost"
                                else f"Latest closed opportunity {latest_closed.get('opp_id', '(unknown ID)')} is Closed Lost; consider win-back."
                            )
                        else:
                            # A historical order means customer identity, but an
                            # expired/unknown contract with no loss signal is not
                            # defined by the current lifecycle policy.
                            if customer:
                                route_review = True
                                review_reason = (
                                    "Historical order exists but no apparently active contract or explicit Lost signal; "
                                    "fallback stage requires business review."
                                )
                            if ambiguous_closed_dates:
                                route_review = True
                                review_reason = (
                                    (review_reason + " " if review_reason else "")
                                    + "Closed opportunity ordering is ambiguous because a close_date is missing/invalid."
                                )

                            # 8. Dormancy: only non-customers, non-lost, no open opp.
                            valid_activity_dates = [
                                parsed for row in lead_activities
                                if (parsed := _timestamp(row.get("activity_date"))) is not None and parsed <= as_of
                            ]
                            last_activity = max(valid_activity_dates) if valid_activity_dates else None
                            any_open_opp = open_opp is not None
                            if (
                                not customer
                                and lead_status not in {"lost", "disqualified"}
                                and not any_open_opp
                                and (last_activity is None or (as_of - last_activity).days > rules.dormant_days)
                            ):
                                stage = "Dormant Lead"
                                last_text = last_activity.date().isoformat() if last_activity is not None else "no recorded activity"
                                reason = f"No valid activity within {rules.dormant_days} days; last activity: {last_text}."
                            else:
                                # 9. Nurture catch-all; preserves an assignment
                                # for records whose lifecycle state needs review.
                                stage = "New Lead / MQL"
                                reason = "No higher-precedence lifecycle condition matched; Marketing Nurture owns follow-up."
                                if route_review:
                                    reason += f" Review required: {review_reason}"

        team, priority = STAGE_TEAM_PRIORITY[stage]
        suppressed = lead_status == "disqualified"
        if suppressed and stage == "New Lead / MQL":
            priority = "P3"
        output.append(
            {
                "lead_id": lead_id,
                "lifecycle_stage": stage,
                "assigned_team": team,
                "priority": priority,
                "routing_reason": reason,
                "suppressed": suppressed,
                "lead_score": lead_score,
                "business_as_of_date": as_of.date().isoformat(),
                "routing_review_required": route_review,
                "routing_review_reason": review_reason,
            }
        )

    result = pd.DataFrame(output)
    validate_routing(result, canonical_leads)
    return result


def validate_routing(routes: pd.DataFrame, canonical_leads: pd.DataFrame) -> None:
    """Raise an error if routing is incomplete, duplicated, or out of policy."""
    required = {
        "lead_id", "lifecycle_stage", "assigned_team", "priority", "routing_reason",
        "suppressed", "lead_score", "business_as_of_date",
    }
    missing_columns = required - set(routes.columns)
    if missing_columns:
        raise ValueError(f"Routing output missing required columns: {sorted(missing_columns)}")
    ids = routes["lead_id"].astype("string")
    if ids.isna().any() or ids.duplicated().any():
        raise ValueError("Routing must contain exactly one nonmissing record per lead_id")
    expected = set(canonical_leads["lead_id"].astype(str))
    actual = set(ids.astype(str))
    if expected != actual:
        raise ValueError(f"Routing coverage mismatch: unassigned={sorted(expected-actual)}, unexpected={sorted(actual-expected)}")
    if not routes["lifecycle_stage"].isin(VALID_STAGES).all():
        raise ValueError("Routing contains an invalid lifecycle_stage")
    if not routes["assigned_team"].isin(VALID_TEAMS).all():
        raise ValueError("Routing contains an invalid assigned_team")
    if not routes["priority"].isin({"P0", "P1", "P2", "P3"}).all():
        raise ValueError("Routing contains an invalid priority")
    if routes["routing_reason"].isna().any() or routes["routing_reason"].astype(str).str.strip().eq("").any():
        raise ValueError("Every route must include a human-readable routing_reason")


def routing_reconciliation_report(
    canonical_leads: pd.DataFrame,
    routes: pd.DataFrame,
) -> dict[str, object]:
    """Summarize routing completeness, stage/team/priority counts, and suppression."""
    canonical_ids = canonical_leads["lead_id"].astype(str)
    route_ids = routes["lead_id"].astype(str)
    return {
        "total_canonical_leads": int(len(canonical_leads)),
        "total_routed_leads": int(len(routes)),
        "leads_per_lifecycle_stage": {
            stage: int(routes["lifecycle_stage"].eq(stage).sum())
            for stage in sorted(VALID_STAGES)
        },
        "leads_per_team": {
            team: int(routes["assigned_team"].eq(team).sum())
            for team in sorted(VALID_TEAMS)
        },
        "leads_per_priority": {
            priority: int(routes["priority"].eq(priority).sum())
            for priority in ("P0", "P1", "P2", "P3")
        },
        "suppressed_lead_count": int(routes["suppressed"].astype(bool).sum()),
        "unassigned_lead_count": int(len(set(canonical_ids) - set(route_ids))),
        "duplicate_routing_count": int(routes["lead_id"].duplicated().sum()),
        "review_required_count": int(routes.get("routing_review_required", pd.Series(dtype=bool)).astype(bool).sum()),
    }
