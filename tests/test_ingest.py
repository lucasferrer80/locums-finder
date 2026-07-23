from __future__ import annotations

import json
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from locums_finder.ingest import ingest_file


BASE_POSTING = {
    "source": "sample-board",
    "source_url": "https://example.invalid/jobs/SAFE-001",
    "source_posting_id": "SAFE-001",
    "title": "General Surgery Locum Tenens",
    "specialty": "General Surgery",
    "city": "Example City",
    "state": "CO",
    "coverage_type": "call coverage",
    "start_date": "2030-01-10",
    "end_date": "2030-01-17",
    "schedule": "Seven consecutive 24-hour call days",
    "quoted_compensation": "$2,500 per 24-hour call day",
    "normalized_rate": {"amount": 2500, "unit": "24-hour call day"},
    "modeled_income": 17500,
    "model_assumptions": ["7 call days", "No callback pay modeled"],
    "evidence_excerpt": "Simulated posting for automated testing.",
    "facility_inference": "Example Regional Medical Center",
    "facility_confidence": 68,
    "facility_evidence": "City and service-line clues; facility is not named.",
    "facility_alternatives": ["Example Community Hospital"],
    "facility_missing_information": ["Official facility identifier"],
    "missing_information": ["Callback rate"],
}


class IngestTests(unittest.TestCase):
    def test_ingests_json_and_separates_quoted_from_modeled_compensation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            database = root / "locums.sqlite3"
            input_path = root / "postings.json"
            input_path.write_text(json.dumps([BASE_POSTING]), encoding="utf-8")

            result = ingest_file(database, input_path, observed_at="2030-01-01T12:00:00Z")

            self.assertEqual(1, result.inserted)
            with sqlite3.connect(database) as connection:
                row = connection.execute(
                    "SELECT quoted_compensation, modeled_income, facility_inference, "
                    "facility_confidence, facility_evidence FROM postings"
                ).fetchone()
            self.assertEqual("$2,500 per 24-hour call day", row[0])
            self.assertEqual(17500, row[1])
            self.assertEqual("Example Regional Medical Center", row[2])
            self.assertEqual(68, row[3])
            self.assertIn("not named", row[4])

    def test_suppresses_unchanged_posting_without_duplication(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            database = root / "locums.sqlite3"
            input_path = root / "postings.json"
            input_path.write_text(json.dumps([BASE_POSTING]), encoding="utf-8")

            first = ingest_file(database, input_path, observed_at="2030-01-01T12:00:00Z")
            second = ingest_file(database, input_path, observed_at="2030-01-02T12:00:00Z")

            self.assertEqual(1, first.inserted)
            self.assertEqual(0, second.inserted)
            self.assertEqual(1, second.duplicates)
            with sqlite3.connect(database) as connection:
                posting_count = connection.execute("SELECT COUNT(*) FROM postings").fetchone()[0]
                second_run_items = connection.execute(
                    "SELECT COUNT(*) FROM run_items WHERE run_id = ?", (second.run_id,)
                ).fetchone()[0]
                last_seen = connection.execute("SELECT last_seen FROM postings").fetchone()[0]
            self.assertEqual(1, posting_count)
            self.assertEqual(0, second_run_items)
            self.assertEqual("2030-01-02T12:00:00Z", last_seen)

    def test_material_change_resurfaces_posting_and_preserves_history(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            database = root / "locums.sqlite3"
            input_path = root / "postings.json"
            input_path.write_text(json.dumps([BASE_POSTING]), encoding="utf-8")
            ingest_file(database, input_path, observed_at="2030-01-01T12:00:00Z")
            changed_posting = dict(BASE_POSTING)
            changed_posting["quoted_compensation"] = "$2,800 per 24-hour call day"
            changed_posting["modeled_income"] = 19600
            input_path.write_text(json.dumps([changed_posting]), encoding="utf-8")

            result = ingest_file(database, input_path, observed_at="2030-01-03T12:00:00Z")

            self.assertEqual(0, result.inserted)
            self.assertEqual(1, result.changed)
            with sqlite3.connect(database) as connection:
                posting_count = connection.execute("SELECT COUNT(*) FROM postings").fetchone()[0]
                current_rate = connection.execute(
                    "SELECT quoted_compensation FROM postings"
                ).fetchone()[0]
                history = connection.execute(
                    "SELECT changed_fields_json, previous_payload_json, new_payload_json "
                    "FROM posting_history"
                ).fetchone()
                reason = connection.execute(
                    "SELECT appearance_reason FROM run_items WHERE run_id = ?", (result.run_id,)
                ).fetchone()[0]
            self.assertEqual(1, posting_count)
            self.assertEqual("$2,800 per 24-hour call day", current_rate)
            self.assertEqual("material_change", reason)
            self.assertEqual(
                ["modeled_income", "quoted_compensation"], json.loads(history[0])
            )
            self.assertEqual(
                "$2,500 per 24-hour call day",
                json.loads(history[1])["quoted_compensation"],
            )
            self.assertEqual(
                "$2,800 per 24-hour call day",
                json.loads(history[2])["quoted_compensation"],
            )

    def test_source_evidence_status_and_missing_information_changes_are_material(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            database = root / "locums.sqlite3"
            input_path = root / "postings.json"
            input_path.write_text(json.dumps([BASE_POSTING]), encoding="utf-8")
            ingest_file(database, input_path, observed_at="2030-01-01T12:00:00Z")
            changed_posting = dict(BASE_POSTING)
            changed_posting.update(
                {
                    "source_url": "https://example.invalid/jobs/SAFE-001-revised",
                    "evidence_excerpt": "Revised simulated evidence.",
                    "missing_information": ["Callback rate", "Travel terms"],
                    "status": "closed",
                }
            )
            input_path.write_text(json.dumps([changed_posting]), encoding="utf-8")

            result = ingest_file(database, input_path, observed_at="2030-01-02T12:00:00Z")

            self.assertEqual(1, result.changed)
            self.assertEqual(0, result.duplicates)
            with sqlite3.connect(database) as connection:
                current = connection.execute(
                    "SELECT source_url, evidence_excerpt, missing_information_json, status FROM postings"
                ).fetchone()
                changed_fields = json.loads(
                    connection.execute("SELECT changed_fields_json FROM posting_history").fetchone()[0]
                )
            self.assertEqual("https://example.invalid/jobs/SAFE-001-revised", current[0])
            self.assertEqual("Revised simulated evidence.", current[1])
            self.assertEqual(["Callback rate", "Travel terms"], json.loads(current[2]))
            self.assertEqual("closed", current[3])
            self.assertEqual(
                ["evidence_excerpt", "missing_information", "source_url", "status"],
                changed_fields,
            )

    def test_mixed_batch_preserves_valid_records_and_records_rejection(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            database = root / "locums.sqlite3"
            input_path = root / "postings.json"
            invalid = {"source": "sample-board", "specialty": "General Surgery"}
            input_path.write_text(json.dumps([BASE_POSTING, invalid]), encoding="utf-8")

            result = ingest_file(database, input_path, observed_at="2030-01-01T12:00:00Z")

            self.assertEqual(1, result.inserted)
            self.assertEqual(1, result.rejected)
            with sqlite3.connect(database) as connection:
                self.assertEqual(1, connection.execute("SELECT COUNT(*) FROM postings").fetchone()[0])
                rejected = connection.execute(
                    "SELECT reason, payload_json FROM rejected_records WHERE run_id = ?",
                    (result.run_id,),
                ).fetchone()
            self.assertIn("title", rejected[0])
            self.assertEqual(invalid, json.loads(rejected[1]))

    def test_ingests_jsonl_and_records_blocked_source_without_bypass(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            database = root / "locums.sqlite3"
            input_path = root / "postings.jsonl"
            blocked = {
                "record_type": "blocked_source",
                "source": "restricted-board",
                "source_url": "https://example.invalid/restricted",
                "reason": "Authentication required; access was not attempted.",
            }
            input_path.write_text(
                json.dumps(BASE_POSTING) + "\n\n" + json.dumps(blocked) + "\n",
                encoding="utf-8",
            )

            result = ingest_file(
                database, input_path, observed_at="2030-01-01T12:00:00Z"
            )

            self.assertEqual(1, result.inserted)
            self.assertEqual(1, result.blocked)
            with sqlite3.connect(database) as connection:
                event = connection.execute(
                    "SELECT source, status, reason FROM source_events WHERE run_id = ?",
                    (result.run_id,),
                ).fetchone()
            self.assertEqual("restricted-board", event[0])
            self.assertEqual("blocked", event[1])
            self.assertIn("not attempted", event[2])

    def test_requires_confidence_for_facility_inference(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            database = root / "locums.sqlite3"
            posting = dict(BASE_POSTING)
            posting.pop("facility_confidence")
            input_path = root / "postings.json"
            input_path.write_text(json.dumps([posting]), encoding="utf-8")

            result = ingest_file(database, input_path)

            self.assertEqual(0, result.inserted)
            self.assertEqual(1, result.rejected)
            with sqlite3.connect(database) as connection:
                reason = connection.execute(
                    "SELECT reason FROM rejected_records WHERE run_id = ?", (result.run_id,)
                ).fetchone()[0]
            self.assertIn("facility_confidence", reason)


if __name__ == "__main__":
    unittest.main()
