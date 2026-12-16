from django.urls import path

from crm_data.views import (
    AnalyticsSummaryView,
    DataQualityView,
    DashboardView,
    EtlRunDetailView,
    EtlRunListView,
    EtlTriggerView,
    LeadDetailView,
    LeadListView,
    LeadSearchView,
    LifecycleSummaryView,
    PipelineLogView,
    TeamQueueSummaryView,
)

urlpatterns = [
    path("dashboard/", DashboardView.as_view(), name="dashboard"),
    path("leads/", LeadListView.as_view(), name="lead-list"),
    path("search/", LeadSearchView.as_view(), name="lead-search"),
    path("leads/<str:lead_id>/", LeadDetailView.as_view(), name="lead-detail"),
    path("queues/", TeamQueueSummaryView.as_view(), name="team-queue-summary"),
    path("lifecycle/", LifecycleSummaryView.as_view(), name="lifecycle-summary"),
    path("etl-runs/", EtlRunListView.as_view(), name="etl-run-list"),
    path("etl-runs/trigger/", EtlTriggerView.as_view(), name="etl-run-trigger"),
    path("etl-runs/logs/", PipelineLogView.as_view(), name="etl-run-logs"),
    path("etl-runs/<str:run_id>/", EtlRunDetailView.as_view(), name="etl-run-detail"),
    path("data-quality/", DataQualityView.as_view(), name="data-quality"),
    path("analytics/summary/", AnalyticsSummaryView.as_view(), name="analytics-summary"),
]
