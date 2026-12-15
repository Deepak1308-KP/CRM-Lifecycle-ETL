"""MySQL warehouse schema for the CRM lifecycle pipeline."""

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    JSON,
    MetaData,
    String,
    Table,
    Text,
    UniqueConstraint,
)
from sqlalchemy.engine import Engine


metadata = MetaData()

etl_runs = Table(
    "etl_runs",
    metadata,
    Column("run_id", String(36), primary_key=True),
    Column("started_at", DateTime, nullable=False),
    Column("finished_at", DateTime),
    Column("business_as_of_date", Date, nullable=False),
    Column("rule_version", String(64), nullable=False),
    Column("scoring_version", String(64), nullable=False),
    Column("source_row_counts", JSON, nullable=False),
    Column("loaded_row_counts", JSON, nullable=False),
    Column("rejected_row_counts", JSON, nullable=False),
    Column("run_status", String(16), nullable=False),
    Column("error_details", Text),
    CheckConstraint("run_status IN ('STARTED', 'SUCCESS', 'FAILED')", name="ck_etl_runs_status"),
)

leads = Table(
    "leads",
    metadata,
    Column("source_lead_id", String(64), primary_key=True),
    Column("first_name", String(255)),
    Column("last_name", String(255)),
    Column("email", String(320), index=True),
    Column("phone", String(64)),
    Column("company", String(255), index=True),
    Column("company_size", Integer),
    Column("industry", String(128)),
    Column("country", String(128), index=True),
    Column("source", String(128), index=True),
    Column("lead_status", String(32), index=True),
    Column("created_date", Date, index=True),
    Column("owner", String(128)),
    Column("raw_record", JSON, nullable=False),
)

lead_crosswalk = Table(
    "lead_crosswalk",
    metadata,
    Column("source_lead_id", String(64), ForeignKey("leads.source_lead_id"), primary_key=True),
    Column("canonical_lead_id", String(64), ForeignKey("leads.source_lead_id"), nullable=False, index=True),
    Column("merge_authorized", Boolean, nullable=False),
    Column("decision", String(64), nullable=False),
)

duplicate_lead_candidates = Table(
    "duplicate_lead_candidates",
    metadata,
    Column("source_lead_id", String(64), ForeignKey("leads.source_lead_id"), primary_key=True),
    Column("candidate_lead_id", String(64), ForeignKey("leads.source_lead_id"), primary_key=True),
    Column("match_type", String(128), nullable=False),
    Column("review_status", String(32), nullable=False),
    CheckConstraint("source_lead_id < candidate_lead_id", name="ck_duplicate_pair_order"),
)

lead_merge_audit = Table(
    "lead_merge_audit",
    metadata,
    Column("source_lead_id", String(64), ForeignKey("leads.source_lead_id"), primary_key=True),
    Column("canonical_lead_id", String(64), ForeignKey("leads.source_lead_id"), nullable=False),
    Column("reason", Text, nullable=False),
    Column("source_record", JSON, nullable=False),
)

activities = Table(
    "activities",
    metadata,
    Column("activity_row_key", String(64), primary_key=True),
    Column("activity_id", String(64), nullable=False, index=True),
    Column("lead_id", String(64), ForeignKey("leads.source_lead_id"), nullable=False, index=True),
    Column("source_lead_id", String(64), nullable=False, index=True),
    Column("activity_type", String(64), index=True),
    Column("activity_date", Date, index=True),
    Column("raw_record", JSON, nullable=False),
)
Index("ix_activities_lead_date", activities.c.lead_id, activities.c.activity_date)

opportunities = Table(
    "opportunities",
    metadata,
    Column("opp_id", String(64), primary_key=True),
    Column("lead_id", String(64), ForeignKey("leads.source_lead_id"), nullable=False, index=True),
    Column("source_lead_id", String(64), nullable=False, index=True),
    Column("stage", String(64), index=True),
    Column("amount", Float),
    Column("close_date", Date, index=True),
    Column("raw_record", JSON, nullable=False),
)
Index("ix_opportunities_lead_stage", opportunities.c.lead_id, opportunities.c.stage)

orders = Table(
    "orders",
    metadata,
    Column("order_id", String(64), primary_key=True),
    Column("lead_id", String(64), ForeignKey("leads.source_lead_id"), nullable=False, index=True),
    Column("source_lead_id", String(64), nullable=False, index=True),
    Column("order_date", Date, index=True),
    Column("amount", Float),
    Column("contract_end_date", Date, index=True),
    Column("raw_record", JSON, nullable=False),
)
Index("ix_orders_lead_contract_end", orders.c.lead_id, orders.c.contract_end_date)

tickets = Table(
    "tickets",
    metadata,
    Column("ticket_id", String(64), primary_key=True),
    Column("lead_id", String(64), ForeignKey("leads.source_lead_id"), nullable=False, index=True),
    Column("source_lead_id", String(64), nullable=False, index=True),
    Column("opened_date", Date, index=True),
    Column("status", String(32), index=True),
    Column("severity", String(32), index=True),
    Column("raw_record", JSON, nullable=False),
)
Index("ix_tickets_severity_status", tickets.c.severity, tickets.c.status)

lead_scores = Table(
    "lead_scores",
    metadata,
    Column("lead_id", String(64), ForeignKey("leads.source_lead_id"), primary_key=True),
    Column("business_as_of_date", Date, primary_key=True),
    Column("scoring_version", String(64), primary_key=True),
    Column("lead_score", Integer, nullable=False),
    Column("score_band", String(32), nullable=False, index=True),
    Column("score_reason", Text, nullable=False),
    Column("missing_signals", JSON),
    CheckConstraint("lead_score >= 0 AND lead_score <= 100", name="ck_lead_scores_bounds"),
)
Index("ix_lead_scores_date_band", lead_scores.c.business_as_of_date, lead_scores.c.score_band)

lifecycle_routing = Table(
    "lifecycle_routing",
    metadata,
    Column("lead_id", String(64), ForeignKey("leads.source_lead_id"), primary_key=True),
    Column("business_as_of_date", Date, primary_key=True),
    Column("rule_version", String(64), primary_key=True),
    Column("lifecycle_stage", String(64), nullable=False, index=True),
    Column("assigned_team", String(128), nullable=False, index=True),
    Column("priority", String(8), nullable=False, index=True),
    Column("routing_reason", Text, nullable=False),
    Column("suppressed", Boolean, nullable=False, default=False),
    Column("lead_score", Integer, nullable=False),
    Column("routing_review_required", Boolean, nullable=False, default=False),
    Column("routing_review_reason", Text),
)
Index("ix_routing_date_team_priority", lifecycle_routing.c.business_as_of_date, lifecycle_routing.c.assigned_team, lifecycle_routing.c.priority)

quarantine_records = Table(
    "quarantine_records",
    metadata,
    Column("quarantine_key", String(64), primary_key=True),
    Column("run_id", String(36), ForeignKey("etl_runs.run_id"), nullable=False, index=True),
    Column("source_file", String(128), nullable=False, index=True),
    Column("source_record_id", String(128), nullable=False, index=True),
    Column("field_name", String(128), nullable=False),
    Column("original_value", Text),
    Column("rejection_reason", Text, nullable=False),
)

activity_dedup_audit = Table(
    "activity_dedup_audit",
    metadata,
    Column("audit_key", String(64), primary_key=True),
    Column("activity_id", String(64), nullable=False, index=True),
    Column("source_row_number", Integer, nullable=False),
    Column("reason", Text, nullable=False),
    Column("original_values", JSON, nullable=False),
)


ALL_TABLES = (
    etl_runs,
    leads,
    lead_crosswalk,
    duplicate_lead_candidates,
    lead_merge_audit,
    activities,
    opportunities,
    orders,
    tickets,
    lead_scores,
    lifecycle_routing,
    quarantine_records,
    activity_dedup_audit,
)


def create_schema(engine: Engine) -> None:
    """Create MySQL tables and indexes idempotently; never falls back to SQLite."""
    if engine.dialect.name != "mysql" or engine.dialect.driver != "pymysql":
        raise ValueError("CRM warehouse requires MySQL through the PyMySQL driver")
    metadata.create_all(engine, checkfirst=True)
