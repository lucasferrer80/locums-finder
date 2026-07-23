from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from locums_finder.ingest import ingest_file
from locums_finder.report import generate_report
from tests.test_ingest import BASE_POSTING


class ReportTests(unittest.TestCase):
    def test_generates_decision_report_without_mutating_database(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            database = root / "locums.sqlite3"
            input_path = root / "postings.json"
            input_path.write_text(json.dumps([BASE_POSTING]), encoding="utf-8")
            result = ingest_file(
                database, input_path, observed_at="2030-01-01T12:00:00Z"
            )
            before = database.read_bytes()

            report = generate_report(database, run_id=result.run_id)

            after = database.read_bytes()
            self.assertEqual(before, after)
            self.assertIn("# Locums Finder Report", report)
            self.assertIn("Why shown: new", report)
            self.assertIn("Quoted compensation: $2,500 per 24-hour call day", report)
            self.assertIn("Modeled income: $17,500.00", report)
            self.assertIn("Model assumptions: 7 call days; No callback pay modeled", report)
            self.assertIn("Facility inference (68/100): Example Regional Medical Center", report)
            self.assertIn("facility is not named", report)
            self.assertIn("Missing information: Callback rate", report)
            self.assertIn("Recommended next decision: Review missing facts", report)

    def test_escapes_markdown_html_and_embedded_newlines_from_untrusted_fields(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            database = root / "locums.sqlite3"
            input_path = root / "postings.json"
            posting = dict(BASE_POSTING)
            posting.update(
                {
                    "title": "![remote pixel](https://attacker.invalid/pixel)",
                    "facility_evidence": "<img src=https://attacker.invalid/pixel>\n# deceptive heading",
                    "source": "[click](https://attacker.invalid)",
                    "facility_inference": "Example\n## injected heading",
                }
            )
            input_path.write_text(json.dumps([posting]), encoding="utf-8")
            result = ingest_file(database, input_path, observed_at="2030-01-01T12:00:00Z")

            report = generate_report(database, run_id=result.run_id)

            self.assertNotIn("![remote pixel]", report)
            self.assertNotIn("<img", report)
            self.assertNotIn("\n# deceptive heading", report)
            self.assertNotIn("\n## injected heading", report)
            self.assertIn(r"\!\[remote pixel\]\(https://attacker.invalid/pixel\)", report)
            self.assertIn("&lt;img", report)


if __name__ == "__main__":
    unittest.main()
