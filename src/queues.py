"""Team queue and reject CSV generation from canonical routing outputs."""

from pathlib import Path
from typing import Mapping

import pandas as pd
from sqlalchemy import select
from sqlalchemy.engine import Engine

from src import schema


QUEUE_FIELDS = [
    "lead_id",
    "first_name",
    "last_name",
    "email",
    "phone",
    "company",
    "country",
    "lifecycle_stage",
    "assigned_team",
    "priority",
    "lead_score",
    "routing_reason",
    "suppressed",
    "business_as_of_date",
]
REJECT_FIELDS = [
    "source_file",
    "source_record_id",
    "field_name",
    "original_value",
    "rejection_reason",
]
TEAM_FILES = {
    "Inside Sales": "inside_sales.csv",
    "Enterprise Sales": "enterprise_sales.csv",
    "Customer Success (Onboarding)": "customer_success_onboarding.csv",
    "Service": "service.csv",
    "Renewals": "renewals.csv",
    "Win-back": "win_back.csv",
    "Account Management": "account_management.csv",
    "Marketing Nurture": "marketing_nurture.csv",
    "Reactivation": "reactivation.csv",
}
PRIORITY_ORDER = {"P0": 0, "P1": 1, "P2": 2, "P3": 3}


def _as_bool(value: object) -> bool:
    if isinstance(value, str):
        return value.strip().casefold() in {"true", "1", "yes", "y"}
    return bool(value) if pd.notna(value) else False


def build_queue_frame(canonical_leads: pd.DataFrame, routing: pd.DataFrame) -> pd.DataFrame:
    """Join canonical lead contact fields to routing and validate one-to-one coverage."""
    lead_key = "lead_id" if "lead_id" in canonical_leads.columns else "source_lead_id"
    if lead_key not in canonical_leads.columns:
        raise ValueError("canonical_leads must contain lead_id or source_lead_id")
    if "lead_id" not in routing.columns:
        raise ValueError("routing must contain lead_id")
    if canonical_leads[lead_key].astype(str).duplicated().any():
        raise ValueError("canonical_leads must contain unique IDs")
    if routing["lead_id"].astype(str).duplicated().any():
        raise ValueError("routing must contain exactly one row per lead_id")

    contacts = canonical_leads.copy()
    if lead_key != "lead_id":
        contacts = contacts.rename(columns={lead_key: "lead_id"})
    joined = contacts.merge(routing, on="lead_id", how="outer", validate="one_to_one", indicator=True)
    unmatched = joined.loc[joined["_merge"] != "both", ["lead_id", "_merge"]]
    if not unmatched.empty:
        raise ValueError(f"Canonical lead/routing mismatch: {unmatched.to_dict('records')}")
    joined = joined.drop(columns="_merge")

    required_from_leads = ["first_name", "last_name", "email", "phone", "company", "country"]
    for column in required_from_leads:
        if column not in joined.columns:
            joined[column] = pd.NA
    missing_routing = set(QUEUE_FIELDS) - set(joined.columns)
    if missing_routing:
        raise ValueError(f"Queue data missing required fields: {sorted(missing_routing)}")
    joined["suppressed"] = joined["suppressed"].map(_as_bool)
    return joined[QUEUE_FIELDS].copy()


def export_queues(
    canonical_leads: pd.DataFrame,
    routing: pd.DataFrame,
    rejects: pd.DataFrame,
    output_dir: str | Path,
) -> dict[str, object]:
    """Write nine actionable team queues, suppressed leads, and reject rows."""
    output_path = Path(output_dir)
    output_path.mkdir(parents=True, exist_ok=True)
    queue_frame = build_queue_frame(canonical_leads, routing)
    unknown_teams = set(queue_frame["assigned_team"].dropna()) - set(TEAM_FILES)
    if unknown_teams:
        raise ValueError(f"Routing includes team(s) without an output file: {sorted(unknown_teams)}")
    if queue_frame["assigned_team"].isna().any():
        raise ValueError("A routed record has no assigned_team")

    queue_frame["_priority_sort"] = queue_frame["priority"].map(PRIORITY_ORDER)
    if queue_frame["_priority_sort"].isna().any():
        raise ValueError("Routing includes an invalid priority")
    actionable = queue_frame.loc[~queue_frame["suppressed"]].copy()
    suppressed = queue_frame.loc[queue_frame["suppressed"]].copy()

    queue_counts: dict[str, int] = {}
    emitted_ids: list[str] = []
    for team, filename in TEAM_FILES.items():
        team_rows = actionable.loc[actionable["assigned_team"] == team].copy()
        team_rows = team_rows.sort_values(
            ["_priority_sort", "lead_score", "lead_id"],
            ascending=[True, False, True],
            kind="mergesort",
        )
        team_rows[QUEUE_FIELDS].to_csv(output_path / filename, index=False, encoding="utf-8", lineterminator="\n")
        queue_counts[filename] = len(team_rows)
        emitted_ids.extend(team_rows["lead_id"].astype(str).tolist())

    suppressed = suppressed.sort_values(
        ["_priority_sort", "lead_score", "lead_id"],
        ascending=[True, False, True],
        kind="mergesort",
    )
    suppressed[QUEUE_FIELDS].to_csv(
        output_path / "suppressed_leads.csv", index=False, encoding="utf-8", lineterminator="\n"
    )

    if not rejects.empty:
        missing_reject_fields = set(REJECT_FIELDS) - set(rejects.columns)
        if missing_reject_fields:
            raise ValueError(f"Rejects DataFrame missing fields: {sorted(missing_reject_fields)}")
        reject_frame = rejects[REJECT_FIELDS].copy()
    else:
        reject_frame = pd.DataFrame(columns=REJECT_FIELDS)
    reject_frame.to_csv(output_path / "rejects.csv", index=False, encoding="utf-8", lineterminator="\n")

    all_ids = queue_frame["lead_id"].astype(str).tolist()
    if len(all_ids) != len(set(all_ids)):
        raise ValueError("Queue input contains duplicate lead assignments")
    if len(emitted_ids) != len(set(emitted_ids)):
        raise RuntimeError("An actionable lead was written to more than one team queue")
    if set(emitted_ids) & set(suppressed["lead_id"].astype(str)):
        raise RuntimeError("Suppressed lead appeared in an actionable queue")
    if set(emitted_ids) | set(suppressed["lead_id"].astype(str)) != set(all_ids):
        raise RuntimeError("Actionable and suppressed outputs do not reconcile to canonical leads")

    return {
        "total_canonical_leads": len(queue_frame),
        "actionable_leads": len(actionable),
        "suppressed_leads": len(suppressed),
        "queue_counts": queue_counts,
        "rejects_count": len(reject_frame),
        "total_queue_rows": sum(queue_counts.values()),
        "records_reconciled": sum(queue_counts.values()) + len(suppressed),
        "actionable_duplicate_count": len(emitted_ids) - len(set(emitted_ids)),
    }


def read_latest_warehouse_outputs(engine: Engine) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, dict[str, object]]:
    """Read canonical leads, latest successful scores/routes, and run rejects from MySQL."""
    if engine.dialect.name != "mysql" or engine.dialect.driver != "pymysql":
        raise ValueError("Queue generation expects the configured MySQL warehouse")

    with engine.connect() as connection:
        run = connection.execute(
            select(schema.etl_runs)
            .where(schema.etl_runs.c.run_status == "SUCCESS")
            .order_by(schema.etl_runs.c.started_at.desc())
            .limit(1)
        ).mappings().first()
        if run is None:
            raise ValueError("No successful ETL run exists in the warehouse")
        as_of = run["business_as_of_date"]
        rule_version = run["rule_version"]
        scoring_version = run["scoring_version"]

        canonical_query = (
            select(schema.leads)
            .join(schema.lead_crosswalk, schema.leads.c.source_lead_id == schema.lead_crosswalk.c.canonical_lead_id)
            .where(schema.lead_crosswalk.c.source_lead_id == schema.lead_crosswalk.c.canonical_lead_id)
        )
        canonical_leads = pd.DataFrame(connection.execute(canonical_query).mappings().all())
        if not canonical_leads.empty:
            canonical_leads = canonical_leads.rename(columns={"source_lead_id": "lead_id"})

        routing = pd.DataFrame(
            connection.execute(
                select(schema.lifecycle_routing).where(
                    schema.lifecycle_routing.c.business_as_of_date == as_of,
                    schema.lifecycle_routing.c.rule_version == rule_version,
                )
            ).mappings().all()
        )
        scores = pd.DataFrame(
            connection.execute(
                select(schema.lead_scores).where(
                    schema.lead_scores.c.business_as_of_date == as_of,
                    schema.lead_scores.c.scoring_version == scoring_version,
                )
            ).mappings().all()
        )
        quarantine = pd.DataFrame(
            connection.execute(
                select(
                    schema.quarantine_records.c.source_file,
                    schema.quarantine_records.c.source_record_id,
                    schema.quarantine_records.c.field_name,
                    schema.quarantine_records.c.original_value,
                    schema.quarantine_records.c.rejection_reason,
                ).where(schema.quarantine_records.c.run_id == run["run_id"])
            ).mappings().all()
        )

    if routing.empty or scores.empty:
        raise ValueError("Latest successful run has no routing or scoring rows")
    score_values = scores[["lead_id", "lead_score"]].rename(columns={"lead_score": "warehouse_lead_score"})
    routing = routing.merge(score_values, on="lead_id", how="left", validate="one_to_one")
    if routing["warehouse_lead_score"].isna().any():
        raise ValueError("Some routed leads do not have a score for the latest snapshot")
    if not routing["warehouse_lead_score"].astype(int).equals(routing["lead_score"].astype(int)):
        raise ValueError("Routing and score snapshots contain inconsistent lead scores")
    routing = routing.drop(columns="warehouse_lead_score")
    metadata = {
        "run_id": run["run_id"],
        "business_as_of_date": as_of.isoformat(),
        "rule_version": rule_version,
        "scoring_version": scoring_version,
    }
    return canonical_leads, routing, quarantine, metadata
