"""Materialize user notifications from real warehouse ETL events."""

import json
import logging
from datetime import datetime

from django.db import connections, transaction
from django.db.models import Q
from django.utils import timezone

from accounts.models import Notification, NotificationSystemState, User, UserPreference

logger = logging.getLogger(__name__)


def _as_mapping(value):
    if isinstance(value, dict):
        return value
    if isinstance(value, str):
        try:
            parsed = json.loads(value)
            return parsed if isinstance(parsed, dict) else {}
        except (TypeError, ValueError):
            return {}
    return {}


def _number_total(value):
    if isinstance(value, dict):
        return sum(_number_total(item) for item in value.values())
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return max(0, int(value))
    return 0


def _eligible_recipients(*, team=None, preference):
    users = User.objects.filter(is_active=True)
    if team is None:
        users = users.filter(Q(role=User.Role.ADMIN) | Q(is_superuser=True))
    else:
        users = users.filter(Q(role=User.Role.ADMIN) | Q(is_superuser=True) | Q(role=User.Role.TEAM_USER, team=team))
    users = users.distinct().select_related("team")
    accepted = []
    for user in users:
        prefs, _ = UserPreference.objects.get_or_create(user=user)
        if getattr(prefs, preference):
            accepted.append(user)
    return accepted


def _create_event(*, event_key, event_type, title, description, run_id, created_at, team=None, preference):
    for user in _eligible_recipients(team=team, preference=preference):
        Notification.objects.get_or_create(
            recipient=user,
            event_key=event_key,
            defaults={
                "event_type": event_type,
                "title": title,
                "description": description[:500],
                "related_run_id": run_id,
                "team": team,
                "created_at": _aware_warehouse_datetime(created_at),
            },
        )


def _team_counts(snapshot):
    if not snapshot:
        return {}
    with connections["default"].cursor() as cursor:
        cursor.execute(
            "SELECT assigned_team, COUNT(*) FROM lifecycle_routing "
            "WHERE business_as_of_date = %s AND rule_version = %s AND suppressed = 0 "
            "GROUP BY assigned_team",
            [snapshot["business_as_of_date"], snapshot["rule_version"]],
        )
        return {name: int(count) for name, count in cursor.fetchall()}


def _aware_warehouse_datetime(value):
    if not isinstance(value, datetime):
        return timezone.now()
    if timezone.is_naive(value):
        return timezone.make_aware(value, timezone.get_current_timezone())
    return value


@transaction.atomic
def sync_warehouse_notifications():
    """Create idempotent notifications for real ETL runs since feature rollout.

    Warehouse run history predates this feature, so the migration-seeded watermark
    intentionally prevents old runs from arriving as new unread notifications.
    """
    state = NotificationSystemState.objects.filter(pk=1).first()
    if state is None:
        return 0
    with connections["default"].cursor() as cursor:
        cursor.execute(
            "SELECT run_id, started_at, finished_at, business_as_of_date, rule_version, "
            "scoring_version, rejected_row_counts, run_status FROM etl_runs "
            "WHERE started_at >= %s AND run_status IN ('SUCCESS', 'FAILED') "
            "ORDER BY started_at, run_id",
            [timezone.make_naive(state.enabled_from, timezone.get_current_timezone())],
        )
        columns = [col[0] for col in cursor.description]
        runs = [dict(zip(columns, row)) for row in cursor.fetchall()]

    created_before = Notification.objects.count()
    for run_index, run in enumerate(runs):
        run_id = str(run["run_id"])
        status = str(run["run_status"]).upper()
        event_type = Notification.EventType.ETL_SUCCESS if status == "SUCCESS" else Notification.EventType.ETL_FAILURE
        title = "ETL pipeline completed" if status == "SUCCESS" else "ETL pipeline failed"
        date_label = run["business_as_of_date"].isoformat() if run.get("business_as_of_date") else "unknown date"
        description = (
            f"Run {run_id} completed successfully for {date_label}."
            if status == "SUCCESS" else f"Run {run_id} failed for {date_label}. Review the ETL run details."
        )
        _create_event(
            event_key=f"etl:{run_id}:{status.lower()}", event_type=event_type, title=title,
            description=description, run_id=run_id, created_at=run.get("finished_at") or run.get("started_at"),
            preference="notify_etl",
        )

        if status != "SUCCESS":
            continue
        rejects = _number_total(_as_mapping(run.get("rejected_row_counts")))
        if rejects:
            _create_event(
                event_key=f"quality:{run_id}", event_type=Notification.EventType.DATA_QUALITY,
                title="Data quality findings recorded",
                description=f"Run {run_id} recorded {rejects:,} rejected or quarantined input fields/records.",
                run_id=run_id, created_at=run.get("finished_at") or run.get("started_at"),
                preference="notify_quality",
            )

        # Compare the successful snapshot to the prior successful run. Routing
        # snapshots are keyed by date/version, so same-version reruns are stable.
        prior = next((candidate for candidate in reversed(runs[:run_index])
                      if str(candidate["run_status"]).upper() == "SUCCESS"), None)
        if prior is None:
            continue
        current_snapshot = {"business_as_of_date": run["business_as_of_date"], "rule_version": run["rule_version"]}
        prior_snapshot = {"business_as_of_date": prior["business_as_of_date"], "rule_version": prior["rule_version"]}
        current_counts, prior_counts = _team_counts(current_snapshot), _team_counts(prior_snapshot)
        changed = set(current_counts) | set(prior_counts)
        for team_name in sorted(changed):
            before, after = prior_counts.get(team_name, 0), current_counts.get(team_name, 0)
            if before == after:
                continue
            from accounts.models import Team
            team = Team.objects.filter(name=team_name).first()
            if team is None:
                continue
            delta = after - before
            detail = f"Actionable queue changed from {before:,} to {after:,} leads ({delta:+,}) in run {run_id}."
            _create_event(
                event_key=f"queue:{run_id}:{team.pk}", event_type=Notification.EventType.QUEUE_UPDATE,
                title=f"{team.name} queue updated", description=detail,
                run_id=run_id, created_at=run.get("finished_at") or run.get("started_at"), team=team,
                preference="notify_queue",
            )

    return Notification.objects.count() - created_before
