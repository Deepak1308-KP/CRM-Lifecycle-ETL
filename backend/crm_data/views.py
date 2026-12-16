from datetime import date
from pathlib import Path
import re

from rest_framework import status
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.permissions import IsAdminRole
from crm_data import repository
from src.config import load_settings
from src.pipeline import PipelineFailure, run_pipeline


def snapshot_payload(snapshot):
    if snapshot is None:
        return None
    return {
        "run_id": snapshot["run_id"],
        "business_as_of_date": snapshot["business_as_of_date"].isoformat(),
        "routing_version": snapshot["rule_version"],
        "scoring_version": snapshot["scoring_version"],
    }


def pagination(request, *, default=25, maximum=100):
    try:
        page = int(request.query_params.get("page", 1))
        page_size = int(request.query_params.get("page_size", default))
    except (TypeError, ValueError) as exc:
        raise ValidationError({"page": "Page and page_size must be integers."}) from exc
    if page < 1 or page_size < 1 or page_size > maximum:
        raise ValidationError({"page": f"page must be positive and page_size must be between 1 and {maximum}."})
    return page, page_size


def _filters(request):
    return {key: request.query_params.get(key, "").strip() for key in (
        "search", "stage", "priority", "country", "source", "suppressed",
    )}


class DashboardView(APIView):
    permission_classes = (IsAdminRole,)

    def get(self, request):
        snapshot = repository.latest_successful_snapshot()
        data = repository.get_dashboard(snapshot)
        return Response({"snapshot": snapshot_payload(snapshot), "dashboard": data})


class LeadListView(APIView):
    permission_classes = (IsAuthenticated,)

    def get(self, request):
        snapshot = repository.latest_successful_snapshot()
        if snapshot is None:
            return Response({"snapshot": None, "count": 0, "page": 1, "page_size": 25,
                             "total_pages": 0, "results": []})
        page, page_size = pagination(request)
        total, rows = repository.get_leads_for_user(
            request.user, snapshot, filters=_filters(request), page=page, page_size=page_size,
            requested_team=request.query_params.get("team", "").strip() if request.user.is_admin_role else "",
        )
        return Response({"snapshot": snapshot_payload(snapshot), "count": total, "page": page,
                         "page_size": page_size, "total_pages": (total + page_size - 1) // page_size,
                         "results": rows})


class LeadDetailView(APIView):
    permission_classes = (IsAuthenticated,)

    def get(self, request, lead_id):
        snapshot = repository.latest_successful_snapshot()
        if snapshot is None:
            raise NotFound("No successful lifecycle snapshot is available.")
        row = repository.get_lead_detail(
            request.user, snapshot, lead_id,
            requested_team=request.query_params.get("team", "").strip() if request.user.is_admin_role else "",
        )
        if row is None:
            raise NotFound("Lead was not found in your authorized scope.")
        return Response({"snapshot": snapshot_payload(snapshot), "lead": row})


class TeamQueueSummaryView(APIView):
    permission_classes = (IsAuthenticated,)

    def get(self, request):
        snapshot = repository.latest_successful_snapshot()
        if snapshot is None:
            return Response({"snapshot": None, "count": 0, "summary": [], "results": [],
                             "page": 1, "page_size": 25, "total_pages": 0})
        page, page_size = pagination(request)
        total, rows, summary = repository.get_queue_data(
            request.user, snapshot, filters=_filters(request), page=page, page_size=page_size,
            requested_team=request.query_params.get("team", "").strip() if request.user.is_admin_role else "",
        )
        return Response({"snapshot": snapshot_payload(snapshot), "count": total, "summary": summary,
                         "page": page, "page_size": page_size,
                         "total_pages": (total + page_size - 1) // page_size, "results": rows})


class LeadSearchView(APIView):
    permission_classes = (IsAuthenticated,)

    def get(self, request):
        query = request.query_params.get("q", "").strip()
        if len(query) < 2:
            return Response({"results": []})
        snapshot = repository.latest_successful_snapshot()
        if snapshot is None:
            return Response({"snapshot": None, "results": []})
        results = repository.search_leads_for_user(request.user, snapshot, query)
        return Response({"snapshot": snapshot_payload(snapshot), "results": results})


class LifecycleSummaryView(APIView):
    permission_classes = (IsAdminRole,)

    def get(self, request):
        snapshot = repository.latest_successful_snapshot()
        rows = repository.get_lifecycle_summary(snapshot) if snapshot else []
        return Response({"snapshot": snapshot_payload(snapshot), "count": len(rows), "results": rows})


class EtlRunListView(APIView):
    permission_classes = (IsAdminRole,)

    def get(self, request):
        page, page_size = pagination(request, default=20)
        status_filter = request.query_params.get("status", "").strip().upper()
        if status_filter and status_filter not in {"STARTED", "SUCCESS", "FAILED"}:
            raise ValidationError({"status": "Use STARTED, SUCCESS, or FAILED."})
        total, rows = repository.get_etl_runs(page=page, page_size=page_size, status_filter=status_filter)
        return Response({"count": total, "page": page, "page_size": page_size,
                         "total_pages": (total + page_size - 1) // page_size, "results": rows})


class EtlRunDetailView(APIView):
    permission_classes = (IsAdminRole,)

    def get(self, request, run_id):
        row = repository.fetch_one(
            "SELECT run_id, started_at, finished_at, business_as_of_date, rule_version, scoring_version, "
            "source_row_counts, loaded_row_counts, rejected_row_counts, run_status, error_details, "
            "CASE WHEN finished_at IS NULL THEN NULL ELSE ROUND(TIMESTAMPDIFF(MICROSECOND, started_at, "
            "finished_at) / 1000000, 3) END AS duration_seconds FROM etl_runs WHERE run_id = %s", [run_id],
        )
        if row is None:
            raise NotFound("ETL run was not found.")
        return Response(row)


class EtlTriggerView(APIView):
    """Run the existing pipeline synchronously under its MySQL advisory lock."""
    permission_classes = (IsAdminRole,)

    def post(self, request):
        options = {}
        as_of = request.data.get("as_of_date")
        if as_of:
            try:
                options["as_of_date"] = date.fromisoformat(str(as_of))
            except ValueError as exc:
                raise ValidationError({"as_of_date": "Use YYYY-MM-DD."}) from exc
        routing_version = request.data.get("routing_version")
        scoring_version = request.data.get("scoring_version")
        if routing_version:
            options["routing_version"] = str(routing_version).strip()
        if scoring_version:
            options["scoring_version"] = str(scoring_version).strip()
        try:
            result = run_pipeline(settings=load_settings(as_of_date=options.pop("as_of_date", None)), **options)
        except PipelineFailure as exc:
            response_status = status.HTTP_409_CONFLICT if "already running" in exc.detail.lower() else status.HTTP_500_INTERNAL_SERVER_ERROR
            return Response({"run_id": exc.run_id, "run_status": "FAILED", "failed_stage": exc.stage,
                             "detail": exc.detail, "log_file": "logs/pipeline.log"}, status=response_status)
        return Response({"run_id": result["run_id"], "run_status": result["run_status"],
                         "business_as_of_date": result["business_as_of_date"],
                         "duration_seconds": result["duration_seconds"],
                         "row_counts": result["output_row_counts"],
                         "reconciliation": result["reconciliation"],
                         "log_file": "logs/pipeline.log"}, status=status.HTTP_200_OK)


class PipelineLogView(APIView):
    permission_classes = (IsAdminRole,)

    def get(self, request):
        path = Path(__file__).resolve().parents[2] / "logs" / "pipeline.log"
        if not path.exists():
            return Response({"lines": []})
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()[-300:]
        sanitized = [re.sub(r"(?i)(password\s*[=:]\s*)\S+", r"\1[REDACTED]", line) for line in lines]
        return Response({"lines": sanitized})


class DataQualityView(APIView):
    permission_classes = (IsAdminRole,)

    def get(self, request):
        snapshot = repository.latest_successful_snapshot()
        page, page_size = pagination(request, default=50)
        source = request.query_params.get("source", "").strip()[:128]
        reason = request.query_params.get("reason", "").strip()[:120]
        total, rows = repository.get_data_quality(snapshot, page=page, page_size=page_size,
                                                   source=source, reason=reason)
        facets = repository.get_quality_facets(snapshot)
        return Response({"snapshot": snapshot_payload(snapshot), "count": total, "page": page,
                         "page_size": page_size, "total_pages": (total + page_size - 1) // page_size,
                         "sources": facets["sources"], "reasons": facets["reasons"], "results": rows})


class AnalyticsSummaryView(APIView):
    permission_classes = (IsAdminRole,)

    def get(self, request):
        snapshot = repository.latest_successful_snapshot()
        analytics = repository.get_sql_analytics(snapshot)
        return Response({"snapshot": snapshot_payload(snapshot), **analytics})
