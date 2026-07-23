from __future__ import annotations

import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from locums_finder.cli import build_parser, main
from tests.test_ingest import BASE_POSTING


class CliTests(unittest.TestCase):
    def test_parser_exposes_only_read_only_local_workflow_commands(self) -> None:
        parser = build_parser()
        subparsers = next(
            action for action in parser._actions if action.dest == "command"
        )

        self.assertEqual({"ingest", "report", "run"}, set(subparsers.choices))
        forbidden = {"send", "email", "submit", "upload", "outreach", "contact", "apply"}
        self.assertTrue(forbidden.isdisjoint(subparsers.choices))

    def test_package_module_is_a_cli_entry_point(self) -> None:
        environment = os.environ.copy()
        environment["PYTHONPATH"] = str(ROOT / "src")

        completed = subprocess.run(
            [sys.executable, "-m", "locums_finder", "--help"],
            cwd=ROOT,
            env=environment,
            check=False,
            capture_output=True,
            text=True,
        )

        self.assertEqual(0, completed.returncode)
        self.assertIn("{ingest,report,run}", completed.stdout)

    def test_run_ingests_and_writes_report(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            database = root / "locums.sqlite3"
            input_path = root / "postings.json"
            report_path = root / "report.md"
            input_path.write_text(json.dumps([BASE_POSTING]), encoding="utf-8")

            exit_code = main(
                [
                    "run",
                    "--database",
                    str(database),
                    "--input",
                    str(input_path),
                    "--report",
                    str(report_path),
                    "--observed-at",
                    "2030-01-01T12:00:00Z",
                ]
            )

            self.assertEqual(0, exit_code)
            self.assertTrue(report_path.exists())
            self.assertIn("# Locums Finder Report", report_path.read_text(encoding="utf-8"))
            with sqlite3.connect(database) as connection:
                self.assertEqual(1, connection.execute("SELECT COUNT(*) FROM postings").fetchone()[0])

    def test_ingest_command_persists_local_records(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            database = root / "locums.sqlite3"
            input_path = root / "postings.json"
            input_path.write_text(json.dumps([BASE_POSTING]), encoding="utf-8")

            exit_code = main(
                [
                    "ingest",
                    "--database",
                    str(database),
                    "--input",
                    str(input_path),
                    "--observed-at",
                    "2030-01-01T12:00:00Z",
                ]
            )

            self.assertEqual(0, exit_code)
            with sqlite3.connect(database) as connection:
                self.assertEqual(1, connection.execute("SELECT COUNT(*) FROM postings").fetchone()[0])

    def test_report_command_writes_latest_run_report(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            database = root / "locums.sqlite3"
            input_path = root / "postings.json"
            output_path = root / "latest.md"
            input_path.write_text(json.dumps([BASE_POSTING]), encoding="utf-8")
            main(
                [
                    "ingest",
                    "--database",
                    str(database),
                    "--input",
                    str(input_path),
                    "--observed-at",
                    "2030-01-01T12:00:00Z",
                ]
            )

            exit_code = main(
                [
                    "report",
                    "--database",
                    str(database),
                    "--output",
                    str(output_path),
                ]
            )

            self.assertEqual(0, exit_code)
            self.assertIn("# Locums Finder Report", output_path.read_text(encoding="utf-8"))

    def test_duplicate_only_run_writes_exact_no_opportunity_report(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            database = root / "locums.sqlite3"
            input_path = root / "postings.json"
            report_path = root / "report.md"
            input_path.write_text(json.dumps([BASE_POSTING]), encoding="utf-8")
            args = [
                "run",
                "--database",
                str(database),
                "--input",
                str(input_path),
                "--report",
                str(report_path),
                "--observed-at",
                "2030-01-01T12:00:00Z",
            ]
            main(args)
            args[-1] = "2030-01-02T12:00:00Z"

            main(args)

            self.assertEqual("No new opportunities.", report_path.read_text(encoding="utf-8"))
            with sqlite3.connect(database) as connection:
                counts = connection.execute(
                    "SELECT inserted_count, changed_count, duplicate_count FROM runs ORDER BY id DESC LIMIT 1"
                ).fetchone()
            self.assertEqual((0, 0, 1), counts)


if __name__ == "__main__":
    unittest.main()
