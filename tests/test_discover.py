import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from scripts import collect, discover
from scripts import discovery_prodexpo as expo

EDITION = expo.INDEX + "/exhibitions/12345678-1234-1234-1234-123456789abc"
INDEX_HTML = f'<a href="{EDITION}">ПРОДЭКСПО-2026</a>'
LISTING = EDITION + "/list"


def row(number, name, country, rubrics, stand="1"):
    links = "".join(f'<a href="{EDITION}/rubricator/{i}">{r}</a>'
                    for i, r in enumerate(rubrics))
    return (f'<tr><td><a href="{EDITION}/exhibitors/{number}?stand={stand}">{name}</a></td>'
            f'<td><a href="{EDITION}/countries/{country}">{country}</a></td>'
            f"<td>1</td><td>{stand}</td><td>{links}</td></tr>")


def listing(rows, total=None):
    total = len(rows) if total is None else total
    return (f'<h3>Список компаний <span>{total}</span></h3>'
            f'<table id="fresh-table"><tbody>{"".join(rows)}</tbody></table>')


def card(name, *, city="Киров", site="https://cream.example", country="Россия"):
    return (f'<h3 class="panel-title">{name}</h3><dl class="dl-horizontal">'
            f"<dt>Страна:</dt><dd>{country}</dd><dt>Город:</dt><dd>{city}</dd>"
            f'<dt>Сайт:</dt><dd><a href="{site}">Сайт</a></dd></dl>')


class DiscoveryTests(unittest.TestCase):
    def test_select_latest_named_edition_only_on_organiser_host(self):
        html = (INDEX_HTML + INDEX_HTML.replace("2026", "2024")
                + INDEX_HTML.replace("2026", "2027").replace(expo.HOST, "example.net")
                + INDEX_HTML.replace("ПРОДЭКСПО-2026", "ДРУГАЯ ВЫСТАВКА-2030"))
        self.assertEqual(expo.latest_edition(html), (2026, EDITION))
        with self.assertRaises(collect.SourceError):
            expo.latest_edition("<main>Заполните капчу</main>")

    def test_find_new_russian_food_exhibitors_and_exclude_known_name_site_and_stands(self):
        rows = [row(100, "Сыроварня, ООО", "Россия", ["Сыры", "Сливочное масло"]),
                row(100, "Сыроварня, ООО", "Россия", ["Сыры"], stand="2"),
                row(101, "Иностранный завод", "Беларусь", ["Сыры"]),
                row(102, "Фабрика коробок", "Россия", ["Упаковка"]),
                row(103, "ВАГР, ООО", "Россия", ["Крупы"]),
                row(104, "Новое название ВАГР", "Россия", ["Крупы"])]
        pages = {expo.INDEX: INDEX_HTML, LISTING: listing(rows),
                 EDITION + "/exhibitors/100": card("Сыроварня, ООО"),
                 EDITION + "/exhibitors/104": card("Новое название ВАГР", site="https://vagr.example")}
        result = discover.discover([{"name": "ВАГР", "website": "https://opt.vagr.example"}],
                                   pages.__getitem__, checked_at="2026-12-01")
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
        rows = [row(100, "АСТРА, ООО", "Россия", ["Сыры"]),
                row(100, "АСТРА, ООО", "Россия", ["Сливочное масло"], stand="2"),
                row(101, "АСТРА, ООО", "Россия", ["Крупы"])]
        ordered = expo.eligible_order(expo.parse_listing(listing(rows), EDITION), set())
        self.assertEqual(len(ordered), 2)
        self.assertEqual(next(r for r in ordered if r.number == "100").products, ("Сыры", "Сливочное масло"))

    def test_limit_and_offset_do_not_fetch_the_same_cards(self):
        rows = [row(n, f"Фабрика {n}", "Россия", ["Крупы"]) for n in range(10, 14)]
        pages = {expo.INDEX: INDEX_HTML, LISTING: listing(rows),
                 **{EDITION + f"/exhibitors/{n}": card(f"Фабрика {n}") for n in range(10, 14)}}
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
                pages = {expo.INDEX: INDEX_HTML, LISTING: listing([row(20, "Фирма", "Россия", ["Сыры"])]),
                         EDITION + "/exhibitors/20": card("Фирма", city="", site=href)}
                item = discover.discover([], pages.__getitem__)["candidates"][0]
                self.assertIsNone(item["city"])
                self.assertIsNone(item["website"])
                self.assertEqual(item["url"], item["sourceUrl"])

    def test_rotation_keeps_detail_observation_date_and_resets_at_end(self):
        rows = [row(n, f"Фабрика {n}", "Россия", ["Сыры"]) for n in (10, 11)]
        pages = {expo.INDEX: INDEX_HTML, LISTING: listing(rows),
                 EDITION + "/exhibitors/10": card("Фабрика 10"),
                 EDITION + "/exhibitors/11": card("Фабрика 11").replace(
                     "</dl>", "<dt>Описание:</dt><dd>Производим маскарпоне.</dd></dl>")}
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
        pages = {expo.INDEX: INDEX_HTML, LISTING: listing(rows),
                 EDITION + "/exhibitors/10": card("Фабрика 10", site="https://other.example"),
                 EDITION + "/exhibitors/11": card("Фабрика 11", site="https://known.example")}
        known = [{"name": "Другое название", "website": "https://known.example"}]
        first = discover.discover(known, pages.__getitem__, limit=1)
        second = discover.discover(known, pages.__getitem__, limit=1, previous=first)
        self.assertEqual([c["id"] for c in second["candidates"]], ["prodexpo-10"])
        self.assertEqual(second["sources"][0]["knownSitesExcluded"], 1)

    def test_search_words_allow_unconfigured_terms_without_republishing_marketing_copy(self):
        terms = expo.description_terms("Поставляем тапиоку и амарант. Прайс: sales@example.ru https://alt.example/call")
        self.assertIn("тапиоку", terms)
        self.assertIn("амарант", terms)
        self.assertNotIn("example", terms)
        self.assertEqual(terms, sorted(set(terms)))

    def test_address_extracts_explicit_locality_but_never_turns_a_region_into_delivery(self):
        self.assertEqual(expo.address_location("Россия, Кировская обл., с. Иваново, д. 5"),
                         ("Иваново", "Кировская область"))
        self.assertEqual(expo.address_location("Россия, с. п. Ропшинское, ул. Полевая, д. 9"),
                         (None, None))

    def test_incomplete_listing_or_wrong_card_keeps_last_good_snapshot(self):
        initial_rows = [row(11, "Молочный завод", "Россия", ["Сыры"])]
        cases = [
            (listing(initial_rows, total=2), card("Молочный завод")),
            (listing(initial_rows), card("Другая фирма")),
            (listing(initial_rows), card("Молочный завод", country="Беларусь")),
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
                with (patch.object(discover, "public_reader", return_value=pages.__getitem__),
                      patch("sys.argv", ["discover", "--output", str(output), "--catalog", str(catalog)]),
                      self.assertRaises(SystemExit) as exc):
                    discover.main()
                self.assertEqual(exc.exception.code, 1)
                self.assertEqual(output.read_bytes(), previous)
