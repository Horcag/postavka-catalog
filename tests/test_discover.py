import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
from urllib.error import URLError

from scripts import collect, discover
from scripts import discovery_prodexpo as expo
from server import refresh, state

EDITION = expo.INDEX + "/exhibitions/12345678-1234-1234-1234-123456789abc"
INDEX_HTML = f'<a href="{EDITION}">ПРОДЭКСПО-2026</a>'
LISTING = EDITION + "/list"


def row(number, name, country, rubrics, stand="1"):
    links = "".join(f'<a href="{EDITION}/rubricator/{i}">{r}</a>' for i, r in enumerate(rubrics))
    return (
        f'<tr><td><a href="{EDITION}/exhibitors/{number}?stand={stand}">{name}</a></td>'
        f'<td><a href="{EDITION}/countries/{country}">{country}</a></td>'
        f"<td>1</td><td>{stand}</td><td>{links}</td></tr>"
    )


def listing(rows, total=None):
    total = len(rows) if total is None else total
    return (
        f"<h3>Список компаний <span>{total}</span></h3>"
        f'<table id="fresh-table"><tbody>{"".join(rows)}</tbody></table>'
    )


def card(name, *, city="Киров", site="https://cream.example", country="Россия"):
    return (
        f'<h3 class="panel-title">{name}</h3><dl class="dl-horizontal">'
        f"<dt>Страна:</dt><dd>{country}</dd><dt>Город:</dt><dd>{city}</dd>"
        f'<dt>Сайт:</dt><dd><a href="{site}">Сайт</a></dd></dl>'
    )


class DiscoveryTests(unittest.TestCase):
    def test_select_latest_named_edition_only_on_organiser_host(self):
        html = (
            INDEX_HTML
            + INDEX_HTML.replace("2026", "2024")
            + INDEX_HTML.replace("2026", "2027").replace(expo.HOST, "example.net")
            + INDEX_HTML.replace("ПРОДЭКСПО-2026", "ДРУГАЯ ВЫСТАВКА-2030")
        )
        self.assertEqual(expo.latest_edition(html), (2026, EDITION))
        with self.assertRaises(collect.SourceError):
            expo.latest_edition("<main>Заполните капчу</main>")

    def test_find_new_russian_food_exhibitors_and_exclude_known_card_site_and_stands(self):
        rows = [
            row(100, "Сыроварня, ООО", "Россия", ["Сыры", "Сливочное масло"]),
            row(100, "Сыроварня, ООО", "Россия", ["Сыры"], stand="2"),
            row(101, "Иностранный завод", "Беларусь", ["Сыры"]),
            row(102, "Фабрика коробок", "Россия", ["Упаковка"]),
            row(103, "ВАГР, ООО", "Россия", ["Крупы"]),
            row(104, "Новое название ВАГР", "Россия", ["Крупы"]),
        ]
        pages = {
            expo.INDEX: INDEX_HTML,
            LISTING: listing(rows),
            EDITION + "/exhibitors/100": card("Сыроварня, ООО"),
            EDITION + "/exhibitors/104": card("Новое название ВАГР", site="https://vagr.example"),
        }
        result = discover.discover(
            [
                {
                    "name": "ВАГР",
                    "website": "https://opt.vagr.example",
                    "sources": [{"url": EDITION + "/exhibitors/103?stand=2"}],
                }
            ],
            pages.__getitem__,
            checked_at="2026-12-01",
        )
        self.assertEqual([r["id"] for r in result["candidates"]], ["prodexpo-100"])
        item = result["candidates"][0]
        self.assertEqual(item["products"], ["Сыры", "Сливочное масло"])
        self.assertEqual(item["categories"], ["Молочная продукция"])
        self.assertEqual(item["level"], "profile")
        self.assertEqual(item["profileCheckedAt"], "2026-12-01")
        self.assertEqual(item["sourceUrl"], EDITION + "/exhibitors/100")
        self.assertEqual((item["city"], item["regions"]), ("Киров", []))
        self.assertEqual(item["website"], "https://cream.example")
        self.assertEqual(result["sources"][0]["knownSitesExcluded"], 1)
        self.assertEqual(result["sources"][0]["listingRows"], 6)
        self.assertEqual(result["sources"][0]["eligibleCount"], 2)

    def test_homonyms_remain_distinct_and_two_stands_merge_rubrics_per_registration(self):
        rows = [
            row(100, "АСТРА, ООО", "Россия", ["Сыры"]),
            row(100, "АСТРА, ООО", "Россия", ["Сливочное масло"], stand="2"),
            row(101, "АСТРА, ООО", "Россия", ["Крупы"]),
        ]
        ordered = expo.eligible_order(expo.parse_listing(listing(rows), EDITION), set())
        self.assertEqual(len(ordered), 2)
        self.assertEqual(next(r for r in ordered if r.number == "100").products, ("Сыры", "Сливочное масло"))

    def test_three_same_named_registrations_only_exclude_the_verified_company(self):
        name = "АСТРА, ООО"
        rows = [row(n, name, "Россия", ["Сыры"]) for n in (100, 101, 102)]
        pages = {
            expo.INDEX: INDEX_HTML,
            LISTING: listing(rows),
            EDITION + "/exhibitors/100": card(name, site="https://other.example"),
            EDITION + "/exhibitors/101": card(name, site=""),
            EDITION + "/exhibitors/102": card(name, site="https://astra.example"),
        }
        known = [{"name": "АСТРА", "website": "https://astra.example"}]
        found = discover.discover(known, pages.__getitem__)
        self.assertEqual({row["id"] for row in found["candidates"]}, {"prodexpo-100", "prodexpo-101"})
        self.assertEqual(found["sources"][0]["eligibleCount"], 3)
        self.assertEqual(found["sources"][0]["knownSitesExcluded"], 1)

    def test_limit_and_offset_do_not_fetch_the_same_cards(self):
        rows = [row(n, f"Фабрика {n}", "Россия", ["Крупы"]) for n in range(10, 14)]
        pages = {
            expo.INDEX: INDEX_HTML,
            LISTING: listing(rows),
            **{EDITION + f"/exhibitors/{n}": card(f"Фабрика {n}") for n in range(10, 14)},
        }
        for offset, expected in [(0, "prodexpo-13"), (2, "prodexpo-11")]:
            with self.subTest(offset=offset):
                read = Mock(side_effect=pages.__getitem__)
                snapshot = discover.discover([], read, limit=1, offset=offset)
                details = [c for c in snapshot["candidates"] if c["level"] == "profile"]
                self.assertEqual([c["id"] for c in details], [expected])
                self.assertEqual(len(snapshot["candidates"]), 4)
                self.assertEqual(read.call_count, 3)
                for basic in snapshot["candidates"][1:]:
                    self.assertIsNone(basic["profileCheckedAt"])
                    self.assertEqual(basic["sourceUrl"], basic["url"])
                    self.assertEqual(basic["products"], ["Крупы"])
        with self.assertRaises(collect.SourceError):
            discover.discover([], pages.__getitem__, offset=4)

    def test_missing_city_and_unusable_website_have_no_invented_values(self):
        for href in ("", "javascript:alert(1)", "https://user:pass@example.com", "http://127.0.0.1/x"):
            with self.subTest(href=href):
                pages = {
                    expo.INDEX: INDEX_HTML,
                    LISTING: listing([row(20, "Фирма", "Россия", ["Сыры"])]),
                    EDITION + "/exhibitors/20": card("Фирма", city="", site=href),
                }
                item = discover.discover([], pages.__getitem__)["candidates"][0]
                self.assertIsNone(item["city"])
                self.assertIsNone(item["website"])
                self.assertEqual(item["url"], item["sourceUrl"])

    def test_rotation_keeps_detail_observation_date_and_resets_at_end(self):
        rows = [row(n, f"Фабрика {n}", "Россия", ["Сыры"]) for n in (10, 11)]
        pages = {
            expo.INDEX: INDEX_HTML,
            LISTING: listing(rows),
            EDITION + "/exhibitors/10": card("Фабрика 10"),
            EDITION + "/exhibitors/11": card("Фабрика 11").replace(
                "</dl>", "<dt>Описание:</dt><dd>Производим маскарпоне.</dd></dl>"
            ),
        }
        first = discover.discover([], pages.__getitem__, limit=1, checked_at="2026-12-01")
        next_read = Mock(side_effect=pages.__getitem__)
        second = discover.discover([], next_read, limit=1, checked_at="2026-12-02", previous=first)
        self.assertEqual(next_read.call_args.args[0], EDITION + "/exhibitors/10")
        self.assertEqual(discover.next_offset(second), 0)
        self.assertEqual(second["sources"][0]["profileCount"], 2)
        old = next(c for c in second["candidates"] if c["id"] == "prodexpo-11")
        self.assertEqual((old["checkedAt"], old["profileCheckedAt"]), ("2026-12-02", "2026-12-01"))
        self.assertEqual(old["products"], ["Маскарпоне", "Сыры"])
        self.assertIn("маскарпоне", old["descriptionTerms"])
        self.assertEqual(old["productsByCategory"], {"Молочная продукция": ["Маскарпоне", "Сыры"]})
        pages[LISTING] = listing([rows[1]])
        removed = discover.discover([], pages.__getitem__, limit=1, previous=second)
        self.assertEqual([c["id"] for c in removed["candidates"]], ["prodexpo-11"])

    def test_known_website_exclusion_survives_index_only_refresh(self):
        rows = [row(n, f"Фабрика {n}", "Россия", ["Крупы"]) for n in (10, 11)]
        pages = {
            expo.INDEX: INDEX_HTML,
            LISTING: listing(rows),
            EDITION + "/exhibitors/10": card("Фабрика 10", site="https://other.example"),
            EDITION + "/exhibitors/11": card("Фабрика 11", site="https://known.example"),
        }
        known = [{"name": "Другое название", "website": "https://known.example"}]
        first = discover.discover(known, pages.__getitem__, limit=1)
        second = discover.discover(known, pages.__getitem__, limit=1, previous=first)
        self.assertEqual([c["id"] for c in second["candidates"]], ["prodexpo-10"])
        self.assertEqual(second["sources"][0]["knownSitesExcluded"], 1)

    def test_search_words_allow_unconfigured_terms_without_republishing_marketing_copy(self):
        terms = expo.description_terms(
            "Поставляем тапиоку и амарант. Прайс: sales@example.ru https://alt.example/call"
        )
        self.assertIn("тапиоку", terms)
        self.assertIn("амарант", terms)
        self.assertNotIn("example", terms)
        self.assertEqual(terms, sorted(set(terms)))

    def test_address_extracts_explicit_locality_but_never_turns_a_region_into_delivery(self):
        self.assertEqual(
            expo.address_location("Россия, Кировская обл., с. Иваново, д. 5"),
            ("Иваново", "Кировская область"),
        )
        self.assertEqual(expo.address_location("Россия, с. п. Ропшинское, ул. Полевая, д. 9"), (None, None))

    def test_card_failures_keep_last_good_details_and_advance_to_the_next_batch(self):
        rows = [row(n, f"Фабрика {n}", "Россия", ["Сыры"]) for n in range(10, 14)]
        pages = {
            expo.INDEX: INDEX_HTML,
            LISTING: listing(rows),
            **{EDITION + f"/exhibitors/{n}": card(f"Фабрика {n}") for n in range(10, 14)},
        }
        first = discover.discover([], pages.__getitem__, limit=1, checked_at="2026-11-30")
        # Older snapshots advanced by cardsChecked. A full cycle would next start at row 13.
        first["sources"][0].pop("cardsAttempted")
        self.assertEqual(discover.next_offset(first), 1)

        def network_outage(url):
            if "/exhibitors/" in url:
                raise URLError("Время ожидания истекло")
            return pages[url]

        partial = discover.discover(
            [], network_outage, limit=2, offset=0, previous=first, checked_at="2026-12-01"
        )
        self.assertEqual(
            partial["quality"],
            {
                "status": "partial",
                "profilesAttempted": 2,
                "profilesVerified": 0,
                "profilesFailed": 2,
                "profilesDeferred": 0,
            },
        )
        stale, missing = partial["candidates"][:2]
        self.assertEqual(
            (stale["id"], stale["level"], stale["profileStatus"]), ("prodexpo-13", "profile", "stale")
        )
        self.assertEqual(
            (stale["city"], stale["profileCheckedAt"], stale["profileLastAttemptedAt"]),
            ("Киров", "2026-11-30", "2026-12-01"),
        )
        self.assertEqual(
            (missing["id"], missing["level"], missing["profileStatus"]),
            ("prodexpo-12", "index", "unavailable"),
        )
        self.assertIsNone(missing["profileCheckedAt"])
        self.assertEqual(discover.next_offset(partial), 2)
        read = Mock(side_effect=pages.__getitem__)
        second = discover.discover([], read, limit=2, previous=partial, checked_at="2026-12-02")
        self.assertEqual([call.args[0].rsplit("/", 1)[-1] for call in read.call_args_list[-2:]], ["11", "10"])
        self.assertEqual(second["quality"]["status"], "complete")
        preserved = {c["id"]: c for c in second["candidates"]}
        self.assertEqual(preserved["prodexpo-13"]["profileStatus"], "stale")
        self.assertEqual(preserved["prodexpo-12"]["profileStatus"], "unavailable")
        healed = discover.discover([], pages.__getitem__, limit=2, previous=second)
        self.assertEqual([c["profileStatus"] for c in healed["candidates"]], ["verified"] * 4)

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)
            catalog = {
                "updatedAt": "2026-11-30",
                "suppliers": [
                    {
                        "id": "test",
                        "name": "Сыроварня",
                        "city": "Киров",
                        "categories": ["Сыры"],
                        "products": ["Бри"],
                        "regions": ["Киров"],
                    }
                ],
            }
            state.write_json(path / "catalog.json", catalog)
            state.write_json(path / "discovery.json", first)
            self.assertEqual(
                refresh.refresh(path, path, lambda part, *_: catalog if part == "catalog" else partial), 1
            )
            saved = state.load(path)
            self.assertEqual(saved["attempts"][-1]["status"], "partial")
            discovery_stage = saved["attempts"][-1]["stages"]["discovery"]
            self.assertEqual((discovery_stage["status"], discovery_stage["profilesFailed"]), ("partial", 2))
            self.assertIsNone(saved["lastSuccessfulAt"])
            self.assertEqual(saved["discovery"], partial)

    def test_mismatched_card_is_downgraded_without_rolling_back_other_profiles(self):
        rows = [row(n, f"Фабрика {n}", "Россия", ["Сыры"]) for n in (10, 11)]
        pages = {
            expo.INDEX: INDEX_HTML,
            LISTING: listing(rows),
            **{EDITION + f"/exhibitors/{n}": card(f"Фабрика {n}") for n in (10, 11)},
        }
        previous = discover.discover([], pages.__getitem__)
        for invalid in [card("Другая фирма"), card("Фабрика 11", country="Беларусь")]:
            with self.subTest(card=invalid):
                pages[EDITION + "/exhibitors/11"] = invalid
                result = discover.discover([], pages.__getitem__, previous=previous)
                self.assertEqual(result["quality"]["profilesFailed"], 1)
                good, bad = result["candidates"]
                self.assertEqual((good["id"], good["profileStatus"]), ("prodexpo-10", "verified"))
                self.assertEqual(
                    (bad["id"], bad["level"], bad["profileStatus"]), ("prodexpo-11", "index", "unavailable")
                )
                self.assertIsNone(bad["city"])
                self.assertIsNone(bad["website"])
                self.assertIsNone(bad["profileCheckedAt"])

    def test_profile_budget_publishes_progress_and_resumes_at_first_deferred_card(self):
        rows = [row(n, f"Фабрика {n}", "Россия", ["Сыры"]) for n in (10, 11, 12)]
        pages = {
            expo.INDEX: INDEX_HTML,
            LISTING: listing(rows),
            EDITION + "/exhibitors/12": card("Фабрика 12"),
        }
        with patch.object(discover.time, "monotonic", side_effect=[0, 0, 400, 400]):
            partial = discover.discover([], pages.__getitem__)
        self.assertEqual(partial["quality"]["profilesDeferred"], 2)
        self.assertEqual(partial["quality"]["status"], "partial")
        self.assertEqual(discover.next_offset(partial), 1)

    def test_incomplete_listing_keeps_last_good_snapshot(self):
        initial_rows = [row(11, "Молочный завод", "Россия", ["Сыры"])]
        cases = [
            (listing(initial_rows, total=2), card("Молочный завод")),
            ("Unauthorized", card("Молочный завод")),
        ]
        for body, detail in cases:
            with self.subTest(body=body[:20], detail=detail[:45]), tempfile.TemporaryDirectory() as tmp:
                folder = Path(tmp)
                output, catalog = folder / "discovery.json", folder / "catalog.json"
                previous = b'{"updatedAt":"2026-01-01","sources":[],"candidates":[]}\n'
                output.write_bytes(previous)
                catalog.write_text(json.dumps({"suppliers": []}), encoding="utf-8")
                pages = {expo.INDEX: INDEX_HTML, LISTING: body, EDITION + "/exhibitors/11": detail}
                with (
                    patch.object(discover, "public_reader", return_value=pages.__getitem__),
                    patch("sys.argv", ["discover", "--output", str(output), "--catalog", str(catalog)]),
                    self.assertRaises(SystemExit) as exc,
                ):
                    discover.main()
                self.assertEqual(exc.exception.code, 1)
                self.assertEqual(output.read_bytes(), previous)
