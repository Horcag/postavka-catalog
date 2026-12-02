import subprocess
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

from scripts import promote
from server import refresh, state

EDITION = "https://icatalog.expocentr.ru/ru/exhibitions/12345678-abcd-ef01-2345-123456789abc"
WHEN = "2026-03-20T12:00:00+00:00"


def candidate(number, name="Агрофирма"):
    return {
        "id": f"prodexpo-{number}",
        "name": name + str(number),
        "city": "Казань",
        "sourceId": "prodexpo",
        "sourceUrl": f"{EDITION}/exhibitors/{number}",
        "country": "Россия",
        "level": "profile",
        "profileStatus": "verified",
        "profileCheckedAt": WHEN[:10],
        "categories": ["Напитки"],
        "regions": [],
        "products": ["Квас"],
        "rubrics": ["Квас"],
        "website": f"https://sites.example/tenant-{number}",
    }


def admission(profile, renew=False):
    row = {
        **profile,
        "id": "auto-" + profile["id"],
        "discoveryId": profile["id"],
        "acquisition": "discovery",
        "sourceStatus": "verified",
        "checkedAt": WHEN[:10],
        "checkedAtTime": WHEN,
    }
    return {
        "status": "accepted",
        "profile": profile,
        "row": row,
        "pages": 2,
        "model": {"status": "not_needed", "attempted": False},
    }


def ready():
    curated = {
        "id": "manual",
        "name": "Проверенная пекарня",
        "city": "Уфа",
        "regions": [],
        "categories": ["Хлеб"],
        "products": ["Батон"],
    }
    return {
        "version": 1,
        "attempts": [],
        "lastSuccessfulAt": None,
        "catalog": {"updatedAt": WHEN[:10], "suppliers": [curated]},
        "discovery": {
            "updatedAt": WHEN[:10],
            "sources": [{"id": "prodexpo"}],
            "candidates": [candidate(i) for i in range(1, 5)],
        },
    }


class PromotionTests(unittest.TestCase):
    def setUp(self):
        self.data = ready()
        self.patches = patch.object(promote, "now", return_value=WHEN)
        self.patches.start()
        self.addCleanup(self.patches.stop)

    def batch(self, probe=admission, preferred=None):
        return promote.run_batch(self.data, lambda stage: None, preferred=preferred, probe=probe)

    def test_curated_refresh_keeps_admissions_and_discovery_receives_only_reviewed_catalog(self):
        self.assertEqual(self.batch()["accepted"], 2)
        original = deepcopy(self.data["catalog"])
        filtered = promote.reviewed_catalog(original)
        self.assertEqual([row["id"] for row in filtered["suppliers"]], ["manual"])
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work)
            state.write_json(folder / "state.json", self.data)

            def run_stage(part, work, current):
                return filtered if part == "catalog" else current["discovery"]

            with patch.object(promote, "now", return_value="2026-03-20T13:00:00+00:00"):
                code = refresh.refresh(
                    folder,
                    runner=run_stage,
                    probe=lambda *_: {"status": "rejected", "reason": "Нет продукции"},
                )
            self.assertEqual(code, 0)
            reloaded = state.load(folder)
            self.assertEqual(reloaded["catalog"], original)
            self.assertEqual(state.counts(reloaded)["automaticSuppliers"], 2)
            self.assertEqual(reloaded["attempts"][-1]["stages"]["promotion"]["rejected"], 2)

    def test_timeout_and_rejection_advance_queue_and_retry_due_entry(self):
        def probe(row, renew):
            if row["id"] == "prodexpo-1":
                raise subprocess.TimeoutExpired("probe", 80)
            return {"status": "rejected", "reason": "Нет подтверждённых условий"}

        first = self.batch(probe)
        self.assertEqual((first["timeout"], first["rejected"], first["status"]), (1, 1, "partial"))
        self.assertEqual(self.data["promotion"]["prodexpo-1"]["nextAttemptAt"], "2026-03-20T18:00:00+00:00")
        self.assertEqual(self.data["promotion"]["prodexpo-2"]["nextAttemptAt"], "2026-04-03T12:00:00+00:00")
        with patch.object(promote, "now", return_value="2026-03-20T19:00:00+00:00"):
            second = self.batch()
        self.assertEqual([outcome["id"] for outcome in second["results"]], ["prodexpo-1", "prodexpo-3"])

    def test_failed_reverification_keeps_last_good_and_prior_date_and_recovery(self):
        self.batch()
        self.data["discovery"]["candidates"] = []
        with patch.object(promote, "now", return_value="2026-03-28T15:00:00+00:00"):
            bad = self.batch(lambda *_: {"status": "error", "reason": "HTTP 503"})
        self.assertEqual(bad["stale"], 2)
        auto = self.data["catalog"]["suppliers"][1]
        self.assertEqual(
            (auto["sourceStatus"], auto["checkedAt"], auto["sourceError"]), ("stale", WHEN[:10], "HTTP 503")
        )
        self.assertEqual(auto["checkedAtTime"], WHEN)
        self.assertEqual(auto["lastAttemptedAtTime"], "2026-03-28T15:00:00+00:00")

        def recovered(row, renew):
            self.assertTrue(renew)
            return admission(row)

        with patch.object(promote, "now", return_value="2026-03-29T15:00:00+00:00"):
            self.assertEqual(self.batch(recovered)["reverified"], 2)
        self.assertEqual(len(self.data["catalog"]["suppliers"]), 3)

    def test_exact_organisation_dedup_never_merges_shared_host_or_paths(self):
        self.batch()
        original = self.data["catalog"]["suppliers"][1]
        alias = {**original, "id": "reviewed-company", "acquisition": "reviewed", "discoveryId": None}
        kept = promote.preserve_admitted({"suppliers": [alias]}, self.data["catalog"])["suppliers"]
        self.assertEqual([row["id"] for row in kept], ["reviewed-company", "auto-prodexpo-2"])
        for different in (
            {"website": "https://sites.example/other"},
            {"name": "Другое ООО"},
            {"city": "Самара"},
        ):
            self.assertFalse(promote.same_supplier(alias, {**original, **different}))
        self.data["catalog"]["suppliers"] = [alias]
        with patch.object(promote, "now", return_value="2026-03-20T13:00:00+00:00"):
            resp = self.batch(preferred="prodexpo-1")
        self.assertEqual(resp["results"][0]["status"], "duplicate")

    def test_published_company_can_have_no_verified_city_without_guessing_delivery(self):
        def probe(row, renew):
            verified = admission(row)
            verified["row"]["city"] = None
            return verified

        summary = self.batch(probe)
        self.assertEqual(summary["accepted"], 2)
        auto = self.data["catalog"]["suppliers"][1]
        self.assertIsNone(auto["city"])
        self.assertEqual(auto["regions"], [])
        self.assertFalse(promote.same_supplier(auto, {**auto, "id": "different", "discoveryId": None}))

    def test_priority_requires_existing_registry_identity_and_keeps_algorithmic_slot(self):
        row = self.data["discovery"]["candidates"][2]
        row.update(level="index", website=None, profileCheckedAt=None)
        result = self.batch(
            lambda c, renew: {"status": "rejected", "reason": "Нет условий"}, preferred=row["id"]
        )
        self.assertEqual([item["id"] for item in result["results"]], ["prodexpo-3", "prodexpo-1"])
        for value in ("https://unlisted.example", "prodexpo-999"):
            with self.assertRaises(ValueError):
                self.batch(preferred=value)
        malicious = {**row, "sourceUrl": "https://other.invalid/exhibitors/3"}
        self.assertIsNone(promote.source_card(malicious))
        with patch.object(promote.discover, "public_reader") as transport, self.assertRaises(ValueError):
            promote.read_profile(malicious, WHEN[:10])
        transport.assert_not_called()

    def test_targeted_index_hydration_uses_fixed_organizer_and_verifies_identity(self):
        row = candidate(3)
        html = (
            f'<h3 class="panel-title">{row["name"]}</h3><dl class="dl-horizontal"><dt>Страна</dt><dd>Россия</dd>'
            '<dt>Сайт</dt><dd><a href="https://beverages.example/">Сайт</a></dd></dl>'
        )
        with patch.object(promote.discover, "public_reader", return_value=lambda url: html):
            detail = promote.read_profile({**row, "level": "index", "website": None}, WHEN[:10])
            self.assertEqual(detail["website"].rstrip("/"), "https://beverages.example")
            self.assertTrue(promote.verified_profile(detail))
            with self.assertRaises(ValueError):
                promote.read_profile({**row, "name": "Тёзка"}, WHEN[:10])

    def test_hourly_budget_survives_reload_and_source_only_refresh_does_not_spend_it(self):
        self.batch()
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work)
            state.write_json(folder / "state.json", self.data)

            def unexpected(*args):
                self.fail("website contacted after hourly quota or during source-only refresh")

            self.assertEqual(refresh.refresh(folder, promotion_only=True, probe=unexpected), 0)
            saved = state.load(folder)
            self.assertEqual(saved["attempts"][-1]["stages"]["promotion"]["status"], "skipped")
            self.assertEqual(saved["promotionWindow"]["attempted"], 2)
            self.assertEqual(
                refresh.refresh(
                    folder, sources_only=True, runner=lambda part, _, state: state[part], probe=unexpected
                ),
                0,
            )
            self.assertNotIn("promotion", state.load(folder)["attempts"][-1]["stages"])

    def test_agent_precedes_rules_and_only_selected_evidence_counts(self):
        profile = candidate(1)
        pages = [{"url": profile["website"], "text": "Поставка от 5 кг."}]
        proposal = {
            "field": "minimum",
            "url": profile["website"],
            "quote": "Поставка от 5 кг.",
            "value": "5 кг",
        }
        order = []

        def review(_):
            order.append("review")
            return {
                "provider": "luna-langgraph",
                "status": "ok",
                "attempted": True,
                "attempts": 2,
                "rejected": 1,
                "proposals": [proposal],
            }

        def extract(row, _, day, proposals=None, **options):
            order.append("rules")
            answer = admission(row)["row"]
            answer["evidence"] = {
                "minimum": {"method": "model" if proposals else "rule"},
                "products": {"items": [{"method": "rule"}]},
            }
            return answer

        with (
            patch("scripts.enrich_web.crawl_site", return_value=pages),
            patch.object(promote, "model_review", side_effect=review),
            patch("scripts.enrich_extract.extract_candidate", side_effect=extract),
        ):
            result = promote.inspect_site(profile)
        self.assertEqual(order, ["review", "rules", "rules"])
        receipt = result["row"]["modelReview"]
        self.assertTrue(receipt["rulesSufficient"])
        self.assertEqual(receipt["usedFields"], ["minimum"])
        summary = self.batch(
            lambda row, renew: (
                result if row["id"] == profile["id"] else {"status": "rejected", "reason": "Нет документов"}
            )
        )
        self.assertEqual(
            (summary["modelAttempts"], summary["verifiedProposals"], summary["rejectedProposals"]), (2, 1, 1)
        )
        self.assertEqual(summary["modelAssistedAdmissions"], 1)

    def test_unavailable_agent_is_explicit_rules_only_and_never_uses_legacy_adapter(self):
        from scripts import enrich_llm

        with (
            patch.object(enrich_llm, "AGENT_PROVIDER", "legacy", create=True),
            patch.object(enrich_llm, "enrich", side_effect=AssertionError("legacy model used")),
        ):
            self.assertEqual(promote.model_review([])["reason"], "agent_unavailable")
        profile = candidate(1)
        with (
            patch("scripts.enrich_web.crawl_site", return_value=[{"url": profile["website"], "text": "Опт"}]),
            patch.object(
                promote,
                "model_review",
                return_value={
                    "provider": "luna-langgraph",
                    "status": "unavailable",
                    "reason": "http_503",
                    "attempted": True,
                    "attempts": 1,
                    "proposals": [],
                },
            ),
            patch("scripts.enrich_extract.extract_candidate", return_value=admission(profile)["row"]),
        ):
            result = promote.inspect_site(profile)
        receipt = result["row"]["modelReview"]
        self.assertTrue(receipt["degraded"])
        self.assertEqual(
            (receipt["mode"], receipt["usedFields"], receipt["reason"]), ("rules_only", [], "http_503")
        )
        summary = self.batch(
            lambda row, _: (
                result if row["id"] == profile["id"] else {"status": "rejected", "reason": "Нет условий"}
            )
        )
        self.assertEqual(
            (summary["status"], summary["modelDegraded"], summary["rulesOnlyAdmissions"]), ("partial", 1, 1)
        )

    def test_interrupted_retry_and_exact_model_usage(self):
        self.data["promotion"] = {
            "prodexpo-1": {"status": "checking", "nextAttemptAt": "2026-03-20T10:00:00+00:00", "attempts": 1}
        }

        def assisted(row, renew):
            if row["id"] == "prodexpo-1":
                return {
                    **admission(row),
                    "model": {"status": "ok", "attempted": True, "usedForAdmission": True},
                }
            return {
                "status": "rejected",
                "reason": "Нет условий",
                "model": {"status": "disabled", "attempted": False},
            }

        result = self.batch(assisted)
        self.assertEqual((result["modelAttempts"], result["modelAssistedAdmissions"]), (1, 1))
        self.assertEqual(state.counts(self.data)["promotionModelAttempts"], 1)
        self.assertEqual(promote.queue_counts(self.data)["uncheckedPromotionProfiles"], 2)
        self.assertEqual(self.data["promotion"]["prodexpo-1"]["attempts"], 2)
