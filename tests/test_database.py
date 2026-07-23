from __future__ import annotations

import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from locums_finder.database import initialize_database


class InitializeDatabaseTests(unittest.TestCase):
    def test_initializes_durable_schema(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            database = Path(tmp) / "locums.sqlite3"

            initialize_database(database)

            self.assertTrue(database.exists())
            with sqlite3.connect(database) as connection:
                tables = {
                    row[0]
                    for row in connection.execute(
                        "SELECT name FROM sqlite_master WHERE type = 'table'"
                    )
                }
                version = connection.execute(
                    "SELECT version FROM schema_version"
                ).fetchone()[0]
                posting_columns = {
                    row[1] for row in connection.execute("PRAGMA table_info(postings)")
                }
            self.assertTrue(
                {"schema_version", "postings", "posting_history", "runs", "run_items", "source_events"}.issubset(tables)
            )
            self.assertTrue(
                {
                    "identity_key",
                    "fingerprint",
                    "quoted_compensation",
                    "modeled_income",
                    "facility_inference",
                    "facility_confidence",
                    "facility_evidence",
                    "ranking_score",
                }.issubset(posting_columns)
            )
            self.assertEqual(1, version)


if __name__ == "__main__":
    unittest.main()
