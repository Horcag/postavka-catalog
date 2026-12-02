import copy
import hashlib
import json
import stat
import tempfile
import unittest
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from typing import Any
from unittest.mock import patch

from scripts import collect

VAGR = next(source for source in collect.SOURCES if source.id == "vagr")
SIGMA = next(source for source in collect.SOURCES if source.id == "tk-sigma")


def old_record(source):
    return {
        "id": source.id,
        "name": source.name,
        "checkedAt": "2025-01-03",
        "sourceStatus": "verified",
        "sources": [{"url": source.url, "label": "Поставка"}],
        "phone": "+7 (495) 000-00-01",
        "evidence": {"phone": {"quote": "8 495 000-00-01", "url": source.url, "checkedAt": "2025-01-03"}},
    }


class RefreshTests(unittest.TestCase):
    def test_partial_refresh_keeps_the_old_date_and_field_evidence(self):
        before = old_record(VAGR)
        original = copy.deepcopy(before)
        fresh = {**old_record(SIGMA), "checkedAt": "2026-02-10", **dict.fromkeys(SIGMA.terms)}
        with (
            patch.object(collect, "fetch_supplier", side_effect=[collect.SourceError("HTTP 503"), fresh]),
            patch("sys.stderr"),
        ):
            result = collect.collect([VAGR, SIGMA], {"suppliers": [before]})
        older, newer = result["suppliers"]
        self.assertEqual(older["checkedAt"], "2025-01-03")
        self.assertNotIn("checkedAtTime", older)
        self.assertEqual(older["collectionMethod"], "rule")
        self.assertEqual(older["evidence"], original["evidence"])
        self.assertEqual(before, original)
        self.assertEqual(older["sourceStatus"], "stale")
        self.assertEqual(older["sourceError"], "HTTP 503")
        self.assertEqual(
            older["lastAttemptedAt"], datetime.fromisoformat(older["lastAttemptedAtTime"]).date().isoformat()
        )
        self.assertEqual(newer, fresh)
        self.assertEqual(result["quality"]["verified"], 1)
        self.assertEqual(result["quality"]["stale"], 1)
        self.assertEqual(result["quality"]["status"], "partial")

    def test_failed_attempt_retains_precise_receipt_and_reports_its_own_start(self):
        old = {**old_record(VAGR), "checkedAtTime": "2025-01-03T08:13:59+00:00"}
        first = datetime.fromisoformat("2026-01-10T00:00:20+00:00")
        second = datetime.fromisoformat("2026-01-10T00:00:51+00:00")
        with (
            patch.object(collect, "datetime") as clock,
            patch.object(collect, "fetch_supplier", side_effect=[TimeoutError(), old_record(SIGMA)]),
            patch("sys.stderr"),
        ):
            clock.now.side_effect = [first, second, second]
            result = collect.collect([VAGR, SIGMA], {"suppliers": [old]})
        stale, fresh = result["suppliers"]
        self.assertEqual(stale["checkedAtTime"], old["checkedAtTime"])
        self.assertEqual(stale["lastAttemptedAtTime"], first.isoformat())
        self.assertEqual(result["quality"]["failures"][0]["lastAttemptedAtTime"], first.isoformat())
        self.assertEqual(fresh["lastAttemptedAtTime"], second.isoformat())

    def test_previously_present_field_disappears_then_returns_without_stale_value(self):
        old: dict[str, object] = {**old_record(VAGR), "minimum": "От 20 000 ₽"}
        evidence = old["evidence"]
        assert isinstance(evidence, dict)
        evidence["minimum"] = {"checkedAt": "2025-01-02"}
        found = {**old_record(VAGR), "checkedAt": "2026-01-10", "minimum": None}
        with patch.object(collect, "fetch_supplier", return_value=found.copy()), patch("sys.stderr"):
            changed = collect.collect([VAGR], {"suppliers": [old]})
        expected = {"field": "minimum", "lastSeenAt": "2025-01-02"}
        card = changed["suppliers"][0]
        self.assertIsNone(card["minimum"])
        self.assertEqual(card["fieldWarnings"], [expected])
        self.assertEqual(changed["quality"]["fieldWarnings"], [{"id": VAGR.id, **expected}])
        self.assertEqual(changed["quality"]["status"], "partial")
        with patch.object(collect, "fetch_supplier", return_value=found.copy()), patch("sys.stderr"):
            repeated = collect.collect([VAGR], changed)
        self.assertEqual(repeated["suppliers"][0]["fieldWarnings"], [expected])
        with (
            patch.object(collect, "fetch_supplier", return_value={**found, "minimum": "От 30 000 ₽"}),
            patch("sys.stderr"),
        ):
            restored = collect.collect([VAGR], repeated)
        self.assertEqual(restored["quality"]["fieldWarnings"], [])
        self.assertEqual(restored["quality"]["status"], "complete")
        self.assertEqual(restored["suppliers"][0]["minimum"], "От 30 000 ₽")

    def test_initially_missing_optional_field_has_no_warning(self):
        initial = {**old_record(VAGR), "minimum": None}
        with patch.object(collect, "fetch_supplier", return_value=initial), patch("sys.stderr"):
            result = collect.collect([VAGR])
        self.assertEqual(result["quality"]["status"], "complete")
        self.assertEqual(result["quality"]["fieldWarnings"], [])

    def test_no_spurious_card_for_unseen_source_or_changed_url(self):
        wrong = old_record(VAGR)
        wrong["sources"][0]["url"] = SIGMA.url
        fresh = {**old_record(SIGMA), **dict.fromkeys(SIGMA.terms)}
        with (
            patch.object(collect, "fetch_supplier", side_effect=[TimeoutError(), fresh]),
            patch("sys.stderr"),
        ):
            result = collect.collect([VAGR, SIGMA], {"suppliers": [wrong]})
        self.assertEqual([row["id"] for row in result["suppliers"]], [SIGMA.id])
        self.assertEqual(result["quality"]["missing"], 1)
        self.assertEqual(result["quality"]["failures"][0]["id"], VAGR.id)

    def test_total_outage_preserves_exact_bytes_on_disk(self):
        with tempfile.TemporaryDirectory() as folder:
            output = Path(folder) / "catalog.json"
            original = json.dumps({"suppliers": [old_record(VAGR)]}).encode()
            output.write_bytes(original)
            with (
                patch.object(collect, "fetch_supplier", side_effect=TimeoutError("timeout")),
                patch("sys.argv", ["collect", "--output", str(output)]),
                patch("sys.stderr"),
                self.assertRaises(SystemExit) as failure,
            ):
                collect.main()
            self.assertEqual(failure.exception.code, 1)
            self.assertEqual(output.read_bytes(), original)
            self.assertEqual(sorted(Path(folder).iterdir()), [output])

    def test_published_json_is_readable_by_a_web_server_after_atomic_replace(self):
        with tempfile.TemporaryDirectory() as folder:
            output = Path(folder) / "catalog.json"
            output.write_text("{}")
            output.chmod(0o600)
            collect.write_catalog({"suppliers": []}, output)
            self.assertEqual(stat.S_IMODE(output.stat().st_mode), 0o644)
            self.assertEqual(json.loads(output.read_text()), {"suppliers": []})


class DocumentTests(unittest.TestCase):
    def setUp(self):
        self.payload = b"%PDF-1.6\nReviewed fixture, supplier sample"
        assert SIGMA.document is not None
        self.spec = replace(SIGMA.document, sha256=hashlib.sha256(self.payload).hexdigest())
        self.first = '<a href="/klientam/">Условия</a>'
        self.index = f'<a href="{self.spec.url}">Образец договора</a>'

    def test_document_link_requires_reviewed_bytes_and_supplier_index(self):
        record: dict[str, Any] = {"sources": [], "evidence": {}, "checkedAt": "2026-01-02"}
        with patch.object(collect, "fetch_checked", side_effect=[self.index, self.payload]):
            collect.verify_document(self.spec, SIGMA, self.first, "", record)
        self.assertEqual(record["documentLinks"][0]["url"], self.spec.url)
        self.assertEqual(record["evidence"]["documentLinks"]["checkedAt"], "2026-01-02")

    def test_a_replacement_policy_file_is_not_accepted_as_a_contract(self):
        record = {"sources": [], "evidence": {}, "documentLinks": []}
        with (
            patch.object(collect, "fetch_checked", side_effect=[self.index, b"%PDF-1.6 changed policy"]),
            self.assertRaises(collect.SourceError),
        ):
            collect.verify_document(self.spec, SIGMA, self.first, "", record)
        self.assertFalse(record["documentLinks"])

    def test_an_icon_or_policy_link_is_not_a_published_document(self):
        record = {"documentLinks": []}
        with (
            patch.object(collect, "fetch_checked", return_value='<a href="/privacy">Договор</a>') as fetch,
            self.assertRaises(collect.SourceError),
        ):
            collect.verify_document(self.spec, SIGMA, self.first, "", record)
        self.assertEqual(fetch.call_count, 1)
        self.assertFalse(record["documentLinks"])
