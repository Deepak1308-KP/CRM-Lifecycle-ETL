"""Parameterized, read-only access to the ETL-owned MySQL warehouse."""

from pathlib import Path
import re

from django.db import connections
from rest_framework.exceptions import PermissionDenied


def fetch_all(sql, params=()):
    with connections["default"].cursor() as cursor:
        cursor.execute(sql, params)
        columns = [column[0] for column in cursor.description]
        return [dict(zip(columns, row)) for row in cursor.fetchall()]


def fetch_one(sql, params=()):
    with connections["default"].cursor() as cursor:
        cursor.execute(sql, params)
        row = cursor.fetchone()
        if row is None:
            return None
        columns = [column[0] for column in cursor.description]
        return dict(zip(columns, row))


def latest_successful_snapshot():
    return fetch_one(
        "SELECT run_id, business_as_of_date, rule_version, scoring_version, started_at, finished_at "
        "FROM etl_runs WHERE run_status = 'SUCCESS' ORDER BY started_at DESC LIMIT 1"
    )


def _snapshot_params(snapshot):
    return snapshot["business_as_of_date"], snapshot["rule_version"]


def _snapshot_filter(snapshot):
    return "r.business_as_of_date = %s AND r.rule_version = %s", list(_snapshot_params(snapshot))


def _lead_scope(user, snapshot, *, requested_team="", actionable_only=False):
    conditions = ["cw.source_lead_id = cw.canonical_lead_id"]
    snapshot_sql, params = _snapshot_filter(snapshot)
    conditions.append(snapshot_sql)
    if user.is_admin_role:
        if requested_team:
            conditions.append("r.assigned_team = %s")
            params.append(requested_team)
    else:
        if not user.team_id:
            raise PermissionDenied("Your account does not have an assigned team.")
        conditions.append("r.assigned_team = %s")
        params.append(user.team.name)
        conditions.append("r.suppressed = 0")
    if actionable_only:
        conditions.append("r.suppressed = 0")
    return conditions, params


def _lead_filters(conditions, params, filters):
    search = str(filters.get("search", "")).strip()[:100]
    if search:
        conditions.append(
            "(l.source_lead_id LIKE %s OR l.first_name LIKE %s OR l.last_name LIKE %s "
            "OR l.company LIKE %s OR l.email LIKE %s)"
        )
        params.extend([f"%{search}%"] * 5)
    for key, column in (("stage", "r.lifecycle_stage"), ("priority", "r.priority"),
                        ("country", "l.country"), ("source", "l.source")):
        value = str(filters.get(key, "")).strip()
        if value:
            conditions.append(f"{column} = %s")
            params.append(value)
    if filters.get("suppressed") in ("true", "false"):
        conditions.append("r.suppressed = %s")
        params.append(filters["suppressed"] == "true")


def _lead_select():
    return (
        "SELECT l.source_lead_id AS lead_id, l.first_name, l.last_name, l.email, l.phone, "
        "l.company, l.company_size, l.industry, l.country, l.source, l.lead_status, "
        "l.created_date, l.owner, r.lifecycle_stage, r.assigned_team, r.priority, "
        "r.lead_score, r.routing_reason, r.suppressed, r.routing_review_required, "
        "s.score_band, s.score_reason "
        "FROM leads AS l "
        "JOIN lead_crosswalk AS cw ON cw.source_lead_id = l.source_lead_id "
        "JOIN lifecycle_routing AS r ON r.lead_id = cw.canonical_lead_id "
        "LEFT JOIN lead_scores AS s ON s.lead_id = r.lead_id "
        "AND s.business_as_of_date = r.business_as_of_date "
        "AND s.scoring_version = (SELECT scoring_version FROM etl_runs "
        "WHERE run_id = %s) "
    )


def get_leads_for_user(user, snapshot, *, filters, page, page_size, requested_team=""):
    conditions, params = _lead_scope(user, snapshot, requested_team=requested_team)
    _lead_filters(conditions, params, filters)
    where = " AND ".join(conditions)
    count = fetch_one(
        "SELECT COUNT(*) AS total FROM leads AS l "
        "JOIN lead_crosswalk AS cw ON cw.source_lead_id = l.source_lead_id "
        "JOIN lifecycle_routing AS r ON r.lead_id = cw.canonical_lead_id "
        f"WHERE {where}", params,
    )["total"]
    offset = (page - 1) * page_size
    rows = fetch_all(
        _lead_select() + f"WHERE {where} ORDER BY FIELD(r.priority, 'P0','P1','P2','P3'), "
        "r.lead_score DESC, l.source_lead_id LIMIT %s OFFSET %s",
        [snapshot["run_id"], *params, page_size, offset],
    )
    return int(count), rows


def get_lead_detail(user, snapshot, lead_id, *, requested_team=""):
    conditions, params = _lead_scope(user, snapshot, requested_team=requested_team)
    conditions.append("l.source_lead_id = %s")
    params.append(str(lead_id))
    row = fetch_one(
        _lead_select() + "WHERE " + " AND ".join(conditions) + " LIMIT 1",
        [snapshot["run_id"], *params],
    )
    if not row:
        return None
    canonical_id = row["lead_id"]
    children = {
        "activities": fetch_all(
            "SELECT activity_id, activity_type, activity_date FROM activities "
            "WHERE lead_id = %s ORDER BY activity_date DESC LIMIT 100", [canonical_id]),
        "opportunities": fetch_all(
            "SELECT opp_id, stage, amount, close_date FROM opportunities "
            "WHERE lead_id = %s ORDER BY close_date DESC LIMIT 100", [canonical_id]),
        "orders": fetch_all(
            "SELECT order_id, order_date, amount, contract_end_date FROM orders "
            "WHERE lead_id = %s ORDER BY order_date DESC LIMIT 100", [canonical_id]),
        "tickets": fetch_all(
            "SELECT ticket_id, opened_date, status, severity FROM tickets "
            "WHERE lead_id = %s ORDER BY opened_date DESC LIMIT 100", [canonical_id]),
    }
    return {**row, **children}


def search_leads_for_user(user, snapshot, query, *, limit=8):
    """Search the latest canonical leads while reusing the API's team scope."""
    conditions, params = _lead_scope(user, snapshot)
    term = str(query).strip()[:100]
    if not term:
        return []
    like = f"%{term}%"
    conditions.append(
        "(l.source_lead_id LIKE %s OR l.first_name LIKE %s OR l.last_name LIKE %s "
        "OR CONCAT_WS(' ', l.first_name, l.last_name) LIKE %s OR l.email LIKE %s "
        "OR r.lifecycle_stage LIKE %s OR r.assigned_team LIKE %s)"
    )
    params.extend([like] * 7)
    where = " AND ".join(conditions)
    return fetch_all(
        "SELECT l.source_lead_id AS lead_id, l.first_name, l.last_name, l.email, l.company, "
        "r.lifecycle_stage, r.assigned_team, r.priority FROM leads l "
        "JOIN lead_crosswalk cw ON cw.source_lead_id = l.source_lead_id "
        "JOIN lifecycle_routing r ON r.lead_id = cw.canonical_lead_id "
        f"WHERE {where} ORDER BY FIELD(r.priority, 'P0','P1','P2','P3'), r.lead_score DESC "
        "LIMIT %s", [*params, min(max(int(limit), 1), 12)],
    )


def get_queue_data(user, snapshot, *, requested_team="", filters, page, page_size):
    conditions, params = _lead_scope(
        user, snapshot, requested_team=requested_team, actionable_only=True
    )
    _lead_filters(conditions, params, filters)
    where = " AND ".join(conditions)
    base = (
        "FROM lifecycle_routing AS r "
        "JOIN leads AS l ON l.source_lead_id = r.lead_id "
        "JOIN lead_crosswalk AS cw ON cw.source_lead_id = l.source_lead_id "
        f"WHERE {where}"
    )
    count = fetch_one("SELECT COUNT(*) AS total " + base, params)["total"]
    offset = (page - 1) * page_size
    rows = fetch_all(
        "SELECT l.source_lead_id AS lead_id, l.first_name, l.last_name, l.email, l.phone, "
        "l.company, l.country, r.lifecycle_stage, r.assigned_team, r.priority, r.lead_score, "
        "r.routing_reason, r.suppressed " + base +
        " ORDER BY FIELD(r.priority, 'P0','P1','P2','P3'), r.lead_score DESC, l.source_lead_id "
        "LIMIT %s OFFSET %s", [*params, page_size, offset],
    )
    summary_conditions, summary_params = _lead_scope(
        user, snapshot, requested_team=requested_team, actionable_only=True
    )
    summary_where = " AND ".join(summary_conditions)
    summary = fetch_all(
        "SELECT assigned_team, priority, lifecycle_stage, COUNT(*) AS lead_count "
        "FROM lifecycle_routing AS r JOIN leads AS l ON l.source_lead_id = r.lead_id "
        "JOIN lead_crosswalk AS cw ON cw.source_lead_id = l.source_lead_id "
        f"WHERE {summary_where} GROUP BY assigned_team, priority, lifecycle_stage "
        "ORDER BY FIELD(priority, 'P0','P1','P2','P3'), assigned_team, lifecycle_stage",
        summary_params,
    )
    return int(count), rows, summary


def get_lifecycle_summary(snapshot):
    sql, params = _snapshot_filter(snapshot)
    return fetch_all(
        "SELECT lifecycle_stage, assigned_team, priority, suppressed, COUNT(*) AS lead_count "
        f"FROM lifecycle_routing AS r WHERE {sql} "
        "GROUP BY lifecycle_stage, assigned_team, priority, suppressed "
        "ORDER BY lifecycle_stage, assigned_team, priority", params,
    )


def get_etl_runs(*, page, page_size, status_filter=""):
    conditions, params = [], []
    if status_filter:
        conditions.append("run_status = %s")
        params.append(status_filter)
    where = (" WHERE " + " AND ".join(conditions)) if conditions else ""
    count = fetch_one("SELECT COUNT(*) AS total FROM etl_runs" + where, params)["total"]
    rows = fetch_all(
        "SELECT run_id, started_at, finished_at, business_as_of_date, rule_version, "
        "scoring_version, source_row_counts, loaded_row_counts, rejected_row_counts, "
        "run_status, error_details, CASE WHEN finished_at IS NULL THEN NULL "
        "ELSE ROUND(TIMESTAMPDIFF(MICROSECOND, started_at, finished_at) / 1000000, 3) "
        "END AS duration_seconds FROM etl_runs" + where +
        " ORDER BY started_at DESC LIMIT %s OFFSET %s",
        [*params, page_size, (page - 1) * page_size],
    )
    return int(count), rows


def get_dashboard(snapshot):
    if snapshot is None:
        return None
    route_sql, route_params = _snapshot_filter(snapshot)
    metrics = fetch_one(
        "SELECT COUNT(*) AS total_leads, SUM(r.suppressed = 0) AS actionable_leads, "
        "SUM(r.suppressed = 1) AS suppressed_leads, "
        "SUM(r.priority = 'P0' AND r.suppressed = 0) AS high_priority_leads "
        f"FROM lifecycle_routing AS r WHERE {route_sql}", route_params,
    )
    lifecycle = fetch_all(
        "SELECT lifecycle_stage AS name, COUNT(*) AS value FROM lifecycle_routing AS r "
        f"WHERE {route_sql} GROUP BY lifecycle_stage ORDER BY lifecycle_stage", route_params,
    )
    teams = fetch_all(
        "SELECT assigned_team AS team, SUM(suppressed = 0) AS actionable, "
        "SUM(suppressed = 1) AS suppressed FROM lifecycle_routing AS r "
        f"WHERE {route_sql} GROUP BY assigned_team ORDER BY actionable DESC, assigned_team", route_params,
    )
    quality = fetch_one(
        "SELECT COUNT(*) AS reject_rows, "
        "SUM(rejection_reason = 'Child lead_id does not resolve to a valid canonical lead') AS orphan_rows "
        "FROM quarantine_records WHERE run_id = %s", [snapshot["run_id"]],
    )
    recent_count, recent_runs = get_etl_runs(page=1, page_size=5)
    activity = []
    for run in recent_runs[:5]:
        status_value = run["run_status"]
        activity.append({
            "id": run["run_id"],
            "title": {"SUCCESS": "ETL run completed", "FAILED": "ETL run failed", "STARTED": "ETL run in progress"}.get(status_value, "ETL run"),
            "detail": f"{run['business_as_of_date']} · {status_value}",
            "time": run["started_at"],
            "type": "run",
        })
    return {
        "metrics": metrics,
        "lifecycle_distribution": lifecycle,
        "team_workload": teams,
        "quality": {"reject_rows": quality["reject_rows"] or 0,
                    "orphan_rows": quality["orphan_rows"] or 0,
                    "field_rejects": (quality["reject_rows"] or 0) - (quality["orphan_rows"] or 0)},
        "recent_runs": recent_runs,
        "recent_activity": activity,
        "recent_run_count": recent_count,
    }


def get_data_quality(snapshot, *, page, page_size, source="", reason=""):
    if snapshot is None:
        return 0, []
    conditions, params = ["run_id = %s"], [snapshot["run_id"]]
    if source:
        conditions.append("source_file = %s")
        params.append(source)
    if reason:
        conditions.append("rejection_reason LIKE %s")
        params.append(f"%{reason[:120]}%")
    where = " AND ".join(conditions)
    count = fetch_one(f"SELECT COUNT(*) AS total FROM quarantine_records WHERE {where}", params)["total"]
    rows = fetch_all(
        "SELECT source_file, source_record_id, field_name, original_value, rejection_reason "
        f"FROM quarantine_records WHERE {where} ORDER BY source_file, source_record_id "
        "LIMIT %s OFFSET %s", [*params, page_size, (page - 1) * page_size],
    )
    return int(count), rows


def get_quality_facets(snapshot):
    if snapshot is None:
        return {"sources": [], "reasons": []}
    sources = fetch_all(
        "SELECT DISTINCT source_file FROM quarantine_records WHERE run_id = %s ORDER BY source_file",
        [snapshot["run_id"]],
    )
    reasons = fetch_all(
        "SELECT DISTINCT rejection_reason FROM quarantine_records WHERE run_id = %s ORDER BY rejection_reason",
        [snapshot["run_id"]],
    )
    return {"sources": [row["source_file"] for row in sources],
            "reasons": [row["rejection_reason"] for row in reasons]}


def _analytics_sql(query_number, snapshot):
    path = Path(__file__).resolve().parents[2] / "sql" / "analytics.sql"
    source = path.read_text(encoding="utf-8")
    match = re.search(rf"-- QUERY_{query_number}_BEGIN\s*(.*?)\s*-- QUERY_{query_number}_END",
                      source, flags=re.DOTALL)
    if not match:
        raise RuntimeError(f"Analytics SQL query {query_number} was not found in {path}")
    query = match.group(1).strip()
    replacements = {
        "'2026-11-16'": f"'{snapshot['business_as_of_date'].isoformat()}'",
        "'routing-v1'": "'" + str(snapshot["rule_version"]).replace("'", "''") + "'",
        "'scoring-v1'": "'" + str(snapshot["scoring_version"]).replace("'", "''") + "'",
    }
    for old, new in replacements.items():
        query = query.replace(old, new)
    return query


def get_sql_analytics(snapshot):
    if snapshot is None:
        return {f"query_{number}": [] for number in range(1, 6)}
    return {f"query_{number}": fetch_all(_analytics_sql(number, snapshot))
            for number in range(1, 6)}
