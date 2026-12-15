"""CLI entry point for the complete CRM Lifecycle ETL pipeline."""

import argparse
from datetime import date

from src.config import load_settings
from src.pipeline import PipelineFailure, run_pipeline


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run the CRM Lifecycle ETL pipeline")
    parser.add_argument(
        "--as-of-date", type=date.fromisoformat,
        help="Business date YYYY-MM-DD (overrides BUSINESS_AS_OF_DATE)",
    )
    parser.add_argument("--routing-version", help="Routing rules version; defaults to ROUTING_VERSION")
    parser.add_argument("--scoring-version", help="Scoring rules version; defaults to SCORING_VERSION")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        settings = load_settings(as_of_date=args.as_of_date)
        result = run_pipeline(
            settings=settings,
            routing_version=args.routing_version,
            scoring_version=args.scoring_version,
        )
    except (ValueError, ConnectionError, PipelineFailure) as exc:
        print(f"Pipeline failed: {exc}")
        return 1
    print(f"Pipeline status: {result['run_status']}")
    print(f"Run ID: {result['run_id']}")
    print(f"Business as-of date: {result['business_as_of_date']}")
    print(f"Duration: {result['duration_seconds']} seconds")
    print(f"Reconciliation: {result['reconciliation']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
