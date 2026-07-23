from __future__ import annotations

import argparse
from collections.abc import Sequence
from pathlib import Path

from .ingest import ingest_file
from .report import generate_report


def _add_database_argument(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--database", required=True, help="Path to the local SQLite database.")


def _add_ingest_arguments(parser: argparse.ArgumentParser) -> None:
    _add_database_argument(parser)
    parser.add_argument("--input", required=True, help="Path to local .json or .jsonl input.")
    parser.add_argument("--profile", help="Optional local JSON ranking profile.")
    parser.add_argument(
        "--observed-at",
        help="Optional ISO-8601 timestamp for deterministic runs; defaults to current UTC time.",
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="locums-finder",
        description="Local-only locums opportunity ingestion and reporting.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    ingest_parser = subparsers.add_parser("ingest", help="Ingest local JSON or JSONL records.")
    _add_ingest_arguments(ingest_parser)

    report_parser = subparsers.add_parser("report", help="Generate a read-only Markdown report.")
    _add_database_argument(report_parser)
    report_parser.add_argument("--run-id", type=int, help="Run ID; defaults to the latest run.")
    report_parser.add_argument("--output", help="Optional Markdown output path; defaults to stdout.")

    run_parser = subparsers.add_parser("run", help="Ingest local records and generate a report.")
    _add_ingest_arguments(run_parser)
    run_parser.add_argument("--report", required=True, help="Markdown report output path.")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "ingest":
        result = ingest_file(
            args.database,
            args.input,
            profile_path=args.profile,
            observed_at=args.observed_at,
        )
        print(
            f"run_id={result.run_id} inserted={result.inserted} changed={result.changed} "
            f"duplicates={result.duplicates} blocked={result.blocked} rejected={result.rejected}"
        )
    elif args.command == "report":
        report = generate_report(args.database, run_id=args.run_id)
        if args.output:
            output_path = Path(args.output).expanduser()
            output_path.parent.mkdir(parents=True, exist_ok=True)
            output_path.write_text(report, encoding="utf-8")
            print(f"report={output_path}")
        else:
            print(report)
    elif args.command == "run":
        result = ingest_file(
            args.database,
            args.input,
            profile_path=args.profile,
            observed_at=args.observed_at,
        )
        report = generate_report(args.database, run_id=result.run_id)
        report_path = Path(args.report).expanduser()
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(report, encoding="utf-8")
        print(
            f"run_id={result.run_id} inserted={result.inserted} changed={result.changed} "
            f"duplicates={result.duplicates} blocked={result.blocked} rejected={result.rejected}"
        )
        print(f"report={report_path}")
    return 0
