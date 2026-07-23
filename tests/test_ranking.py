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
from tests.test_ingest import BASE_POSTING


class RankingTests(unittest.TestCase):
    def test_ranks_postings_with_configurable_explicit_criteria(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            database = root / "locums.sqlite3"
            input_path = root / "postings.json"
            profile_path = root / "profile.json"
            lower_fit = dict(BASE_POSTING)
            higher_income = dict(BASE_POSTING)
            higher_income.update(
                {
                    "source_posting_id": "SAFE-002",
                    "city": "Sample Town",
                    "state": "WY",
                    "schedule": "Alternating weekends",
                    "modeled_income": 20000,
                }
            )
            input_path.write_text(json.dumps([lower_fit, higher_income]), encoding="utf-8")
            profile_path.write_text(
                json.dumps(
                    {
                        "criteria": [
                            {
                                "field": "state",
                                "operator": "in",
                                "value": ["CO"],
                                "weight": 20,
                                "label": "licensed-state match",
                            },
                            {
                                "field": "schedule",
                                "operator": "contains",
                                "value": "consecutive",
                                "weight": 15,
                                "label": "block-schedule fit",
                            },
                            {
                                "field": "modeled_income",
                                "operator": "gte",
                                "value": 18000,
                                "weight": 25,
                                "label": "income threshold",
                            },
                        ]
                    }
                ),
                encoding="utf-8",
            )

            ingest_file(
                database,
                input_path,
                profile_path=profile_path,
                observed_at="2030-01-01T12:00:00Z",
            )

            with sqlite3.connect(database) as connection:
                rows = connection.execute(
                    "SELECT source_posting_id, ranking_score, ranking_explanation "
                    "FROM postings ORDER BY ranking_score DESC"
                ).fetchall()
            self.assertEqual("SAFE-001", rows[0][0])
            self.assertEqual(35, rows[0][1])
            self.assertIn("licensed-state match (+20)", rows[0][2])
            self.assertEqual(25, rows[1][1])
            self.assertIn("income threshold (+25)", rows[1][2])


if __name__ == "__main__":
    unittest.main()
