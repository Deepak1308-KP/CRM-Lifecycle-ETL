"""Explainable, configurable lead scoring from cleaned CRM tables."""

from dataclasses import dataclass, field
from datetime import date
import math
from typing import Mapping

import pandas as pd

from src.clean import parse_amount
from src.config import load_settings


@dataclass(frozen=True)
class ScoringConfig:
    """Provisional scoring rules; override fields to test/adjust policy."""

    activity_weights: Mapping[str, float] = field(
        default_factory=lambda: {
            "web_visit": 1.0,
            "email_open": 2.0,
            "form_submit": 8.0,
            "call": 5.0,
            "meeting": 10.0,
            "demo_request": 12.0,
        }
    )
    recency_days: int = 90
    recent_days: int = 30
    recent_multiplier: float = 1.0
    older_multiplier: float = 0.5
    max_activity_points: float = 75.0
    opportunity_stage_points: Mapping[str, float] = field(
        default_factory=lambda: {
            "qualification": 5.0,
            "proposal": 10.0,
            "negotiation": 15.0,
        }
    )
    opportunity_amount_bands: tuple[tuple[float, float], ...] = (
        (25_000.0, 1.0),
        (50_000.0, 2.0),
        (100_000.0, 4.0),
        (math.inf, 6.0),
    )
    company_size_bands: tuple[tuple[int, float], ...] = (
        (100, 3.0),
        (500, 6.0),
        (math.inf, 10.0),
    )
    existing_customer_points: float = 5.0
    low_band_max: int = 29
    sql_threshold: int = 60
    maximum_score: int = 100


def _missing(value: object) -> bool:
    return value is None or pd.isna(value) or str(value).strip() == ""


def _to_timestamp(value: object) -> pd.Timestamp | None:
    if _missing(value):
        return None
    parsed = pd.to_datetime(value, errors="coerce")
    if pd.isna(parsed):
        return None
    return pd.Timestamp(parsed).normalize()


def _amount(value: object) -> float | None:
    if _missing(value):
        return None
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value) if math.isfinite(float(value)) else None
    parsed, error = parse_amount(value)
    if error or pd.isna(parsed):
        return None
    return float(parsed)


def _band_points(value: float | int, bands: tuple[tuple[float, float], ...]) -> float:
    for upper_bound, points in bands:
        if value < upper_bound:
            return points
    return 0.0


def _fmt(points: float) -> str:
    return f"{points:g}"


def _score_band(score: int, config: ScoringConfig) -> str:
    if score >= config.sql_threshold:
        return "High"
    if score <= config.low_band_max:
        return "Low"
    return "Medium"


def score_leads(
    canonical_leads: pd.DataFrame,
    activities: pd.DataFrame | None = None,
    opportunities: pd.DataFrame | None = None,
    orders: pd.DataFrame | None = None,
    *,
    as_of_date: date | None = None,
    config: ScoringConfig | None = None,
) -> pd.DataFrame:
    """Score every canonical lead exactly once and explain each score.

    Inputs are the cleaned/canonical outputs from Phases 4 and 5. Dates after
    the configured as-of date never contribute. Missing or malformed signals
    contribute zero. For multiple opportunities, only the highest-scoring
    opportunity contributes, preventing accidental multiplication by row
    count. Customer points are a configurable provisional account signal.
    """
    if "lead_id" not in canonical_leads.columns:
        raise ValueError("canonical_leads must include lead_id")
    lead_ids = canonical_leads["lead_id"].astype("string")
    if lead_ids.isna().any() or lead_ids.duplicated().any():
        raise ValueError("canonical_leads must have one nonmissing row per canonical lead_id")

    effective_date = as_of_date or load_settings().business_as_of_date
    as_of = pd.Timestamp(effective_date).normalize()
    rules = config or ScoringConfig()
    activities = activities if activities is not None else pd.DataFrame()
    opportunities = opportunities if opportunities is not None else pd.DataFrame()
    orders = orders if orders is not None else pd.DataFrame()

    activity_by_lead: dict[str, list[dict[str, object]]] = {}
    if {"lead_id", "activity_type", "activity_date"}.issubset(activities.columns):
        for _, row in activities.iterrows():
            activity_by_lead.setdefault(str(row["lead_id"]), []).append(row.to_dict())

    opportunity_by_lead: dict[str, list[dict[str, object]]] = {}
    if {"lead_id", "stage"}.issubset(opportunities.columns):
        for _, row in opportunities.iterrows():
            opportunity_by_lead.setdefault(str(row["lead_id"]), []).append(row.to_dict())

    customer_ids: set[str] = set()
    if "lead_id" in orders.columns:
        customer_ids = {
            str(value)
            for value in orders["lead_id"].tolist()
            if not _missing(value)
        }

    score_rows: list[dict[str, object]] = []
    for _, lead in canonical_leads.iterrows():
        lead_id = str(lead["lead_id"])
        components: list[str] = []
        missing_signals: list[str] = []
        activity_points = 0.0
        valid_activity_count = 0
        activity_rows = activity_by_lead.get(lead_id, [])
        recency_counts = {"recent": 0, "older": 0}
        activity_details: dict[str, dict[str, float]] = {}

        for activity in activity_rows:
            event_date = _to_timestamp(activity.get("activity_date"))
            if event_date is None or event_date > as_of:
                continue
            age_days = (as_of - event_date).days
            if age_days > rules.recency_days:
                continue
            activity_type = str(activity.get("activity_type", "")).strip().casefold()
            base_points = rules.activity_weights.get(activity_type)
            if base_points is None:
                continue
            multiplier = (
                rules.recent_multiplier
                if age_days <= rules.recent_days
                else rules.older_multiplier
            )
            recency_counts["recent" if age_days <= rules.recent_days else "older"] += 1
            valid_activity_count += 1
            contribution = float(base_points) * float(multiplier)
            activity_points += contribution
            detail = activity_details.setdefault(activity_type, {"count": 0.0, "points": 0.0})
            detail["count"] += 1
            detail["points"] += contribution

        activity_points = min(activity_points, rules.max_activity_points)
        if valid_activity_count:
            by_type = ", ".join(
                f"{kind}={int(detail['count'])} (+{_fmt(detail['points'])})"
                for kind, detail in sorted(activity_details.items())
            )
            components.append(
                f"activities: {by_type}; {recency_counts['recent']} within {rules.recent_days} days/"
                f"{recency_counts['older']} older in {rules.recency_days}-day window "
                f"(+{_fmt(activity_points)} after activity cap)"
            )
        else:
            missing_signals.append("activity")

        scored_opportunities: list[tuple[float, float, str, str]] = []
        for opportunity in opportunity_by_lead.get(lead_id, []):
            stage_value = opportunity.get("stage")
            if _missing(stage_value):
                continue
            stage = str(stage_value).strip().casefold()
            if stage not in rules.opportunity_stage_points:
                continue
            stage_points = rules.opportunity_stage_points[stage]
            amount_value = _amount(opportunity.get("amount"))
            amount_points = (
                _band_points(amount_value, rules.opportunity_amount_bands)
                if amount_value is not None
                else 0.0
            )
            opp_id = str(opportunity.get("opp_id", "")).strip()
            scored_opportunities.append((stage_points + amount_points, amount_points, stage, opp_id))
        opportunity_points = 0.0
        if scored_opportunities:
            # Highest component score wins; stable tie-breakers make output
            # independent of child row order.
            best = sorted(scored_opportunities, key=lambda item: (-item[0], -item[1], item[2], item[3]))[0]
            opportunity_points = best[0]
            components.append(
                f"best opportunity {best[3] or '(no opp_id)'} stage {best[2]} "
                f"(+{_fmt(best[0])}; includes amount band +{_fmt(best[1])})"
            )
        else:
            missing_signals.append("opportunity")

        company_size = lead.get("company_size")
        company_points = 0.0
        if _missing(company_size):
            missing_signals.append("company_size")
        else:
            try:
                size_value = int(float(company_size))
                company_points = (
                    _band_points(size_value, rules.company_size_bands)
                    if size_value > 0
                    else 0.0
                )
                if company_points:
                    components.append(f"company size signal (+{_fmt(company_points)})")
            except (TypeError, ValueError, OverflowError):
                missing_signals.append("company_size")

        customer_points = rules.existing_customer_points if lead_id in customer_ids else 0.0
        if customer_points:
            components.append(f"existing order/customer signal (+{_fmt(customer_points)})")
        if lead_id not in customer_ids:
            missing_signals.append("order")

        raw_score = activity_points + opportunity_points + company_points + customer_points
        score = max(0, min(rules.maximum_score, int(round(raw_score))))
        band = _score_band(score, rules)
        if not components:
            reason = "No usable activity, opportunity, company-size, or customer signals; score is 0."
        else:
            reason = "; ".join(components) + f"; total score {score}/100 ({band})."

        score_rows.append(
            {
                "lead_id": lead_id,
                "lead_score": score,
                "score_band": band,
                "score_reason": reason,
                "score_calculated_at": as_of.date().isoformat(),
                "missing_signals": tuple(missing_signals),
            }
        )

    result = pd.DataFrame(score_rows)
    if len(result) != len(canonical_leads) or result["lead_id"].duplicated().any():
        raise RuntimeError("Scoring did not produce exactly one row per canonical lead")
    return result


def summarize_scores(scores: pd.DataFrame) -> dict[str, object]:
    """Summarize score volume, bands, mean, and per-signal missingness."""
    required = {"lead_id", "lead_score", "score_band"}
    missing_columns = required - set(scores.columns)
    if missing_columns:
        raise ValueError(f"Score DataFrame missing required columns: {sorted(missing_columns)}")

    band_counts = {
        band: int(scores["score_band"].eq(band).sum())
        for band in ("Low", "Medium", "High")
    }
    missing_counts = {signal: 0 for signal in ("activity", "opportunity", "company_size", "order")}
    if "missing_signals" in scores.columns:
        for signals in scores["missing_signals"]:
            for signal in signals:
                missing_counts[signal] = missing_counts.get(signal, 0) + 1

    return {
        "total_scored_leads": int(len(scores)),
        "score_band_counts": band_counts,
        "average_score": float(scores["lead_score"].mean()) if len(scores) else 0.0,
        "missing_signal_counts": missing_counts,
    }
