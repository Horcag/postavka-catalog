"""Public snapshot acceptance checks, independent of source availability."""

import json
import unittest
from collections import defaultdict
from datetime import date
from pathlib import Path
from urllib.parse import urlsplit

CATALOG = Path(__file__).resolve().parents[1] / "docs" / "data" / "catalog.json"


class CatalogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.catalog = json.loads(CATALOG.read_text(encoding="utf-8"))
        cls.rows = cls.catalog["suppliers"]

    def test_purchase_scenario_has_alternatives(self):
        choices = defaultdict(set)
        for row in self.rows:
            for category in row["categories"]:
                choices[(row["city"], category)].add(row["id"])
        self.assertTrue(any(len(ids) >= 2 for ids in choices.values()))
        self.assertGreaterEqual(len({row["city"] for row in self.rows}), 2)

    def test_id_dates_business_contacts_and_evidence(self):
        snapshot_date = date.fromisoformat(self.catalog["updatedAt"])
        ids = [row["id"] for row in self.rows]
        self.assertEqual(len(ids), len(set(ids)))
        for row in self.rows:
            with self.subTest(supplier=row["id"]):
                for key in ("id", "name", "city", "description"):
                    self.assertTrue(row[key].strip(), key)
                self.assertTrue(row["categories"])
                self.assertTrue(row["sources"])
                self.assertTrue(row["email"] or row["phone"] or row["website"])
                self.assertLessEqual(date.fromisoformat(row["checkedAt"]), snapshot_date)
                for url in [row["website"], *(s["url"] for s in row["sources"])]:
                    parts = urlsplit(url)
                    self.assertIn(parts.scheme, {"http", "https"})
                    self.assertTrue(parts.hostname)
                    self.assertIsNone(parts.username)
                for source in row["sources"]:
                    self.assertTrue(source["label"].strip())
                for key in ("minimum", "price", "delivery", "documents"):
                    if row[key] is not None:
                        self.assertTrue(row[key].strip(), key)


if __name__ == "__main__":
    unittest.main()
