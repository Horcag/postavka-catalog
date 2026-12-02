import json
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

from scripts import collect

VAGR = next(source for source in collect.SOURCES if source.id == "vagr")


def page(amount="20 000", product="Томаты свежие"):
    return f"""
    <html><title>ООО ВАГР</title>
    <p>Склад в Хлебниково: г. Долгопрудный</p>
    <p>Привоз на следующий день по Москве и МО</p>
    <p>Оптовые поставки свежих овощей. Поставляем свежие овощи, зелень, ягоды и фрукты
    в рестораны, отели и торговые сети.</p>
    <b>{amount}&nbsp;₽</b><span>минимальный заказ</span>
    <article>{product}</article>
    <a href="tel:+7(495)000-55-66">Отдел продаж</a>
    <p>ooo-vagr@example.test</p>
    <script>Базилик зелёный. По запросу высылаем полный оптовый прайс-лист</script>
    </html>
    """


class ParsingTests(unittest.TestCase):
    def test_numeric_minimum_and_products_change_with_source(self):
        for amount, product in [("20 000", "Томаты свежие"), ("31 500", "Базилик зелёный")]:
            with self.subTest(amount=amount):
                record = collect.parse_supplier(VAGR, page(amount, product), "2026-01-02")
                self.assertEqual(record["minimum"], f"От {amount} ₽")
                self.assertEqual(record["products"], [product])
                self.assertEqual(record["phone"], "+7 (495) 000-55-66")
                self.assertEqual(record["checkedAt"], "2026-01-02")
                self.assertEqual(record["city"], "Долгопрудный")
                self.assertIn("Москва", record["regions"])
                self.assertNotIn("Долгопрудный", record["regions"])

    def test_each_published_value_has_dated_verbatim_evidence(self):
        html = page("31 500")
        source_page = collect.Page()
        source_page.feed(html)
        row = collect.parse_supplier(VAGR, html, "2026-01-02")
        self.assertEqual(row["collectionMethod"], "rule")
        for field in (
            "phone",
            "email",
            "name",
            "city",
            "categories",
            "regions",
            "products",
            "description",
            "minimum",
        ):
            ev = row["evidence"][field]
            with self.subTest(field=field):
                self.assertEqual(ev["url"], VAGR.url)
                self.assertEqual(ev["method"], "rule")
                self.assertEqual(ev["checkedAt"], row["checkedAt"])
                self.assertTrue(ev["quote"] in source_page.text or ev["quote"] in source_page.links)
        self.assertIn("31 500 ₽", row["evidence"]["minimum"]["quote"])
        self.assertEqual(row["productsByCategory"]["Овощи и зелень"], ["Томаты свежие"])
        self.assertEqual(row["productsByCategory"]["Фрукты и ягоды"], [])
        self.assertEqual(row["evidence"]["products"]["items"][0]["category"], "Овощи и зелень")
        self.assertNotIn("price", row["evidence"])

    def test_missing_terms_and_script_text_do_not_supply_facts(self):
        changed = page().replace("минимальный заказ", "порог бесплатной доставки")
        record = collect.parse_supplier(VAGR, changed, "2026-01-02")
        for field in ("minimum", "price", "priceNote", "documents"):
            self.assertIsNone(record[field], field)
        self.assertNotIn("Базилик зелёный", record["products"])

    def test_quoted_price_request_is_not_a_unit_price(self):
        changed = page().replace(
            "</article>", "</article><p>По запросу высылаем полный оптовый прайс-лист.</p>"
        )
        record = collect.parse_supplier(VAGR, changed, "2026-01-02")
        self.assertIsNone(record["price"])
        self.assertEqual(record["priceNote"], "Оптовый прайс по запросу")

    def test_numeric_offer_tracks_specific_unit_and_lot(self):
        sigma = next(source for source in collect.SOURCES if source.id == "tk-sigma")
        rule = sigma.terms["price"]
        snippet = "Томаты Спелые, ароматные · Россия Цена опт 217 ₽/кг Мин. партия 12 кг НДС включён"
        self.assertEqual(collect.extract(rule, snippet), "Томаты, 217 ₽/кг с НДС, партия от 12 кг")
        self.assertIsNone(collect.extract(rule, snippet.replace("₽/кг", "₽/ящик")))
        self.assertIsNone(collect.extract(rule, snippet.replace("Томаты", "Огурцы")))

    def test_unrelated_or_incomplete_page_is_refused(self):
        for removed in ("ООО ВАГР", "Склад в Хлебниково", "Привоз на следующий день"):
            with self.subTest(removed=removed), self.assertRaises(collect.SourceError):
                collect.parse_supplier(VAGR, page().replace(removed, ""), "2026-01-02")

    def test_no_private_mailbox_is_selected(self):
        changed = page().replace("ooo-vagr@example.test", "ivan.petrov@example.test")
        record = collect.parse_supplier(VAGR, changed, "2026-01-02")
        self.assertIsNone(record["email"])


class FetchingTests(unittest.TestCase):
    def test_supplier_records_actual_request_and_receipt_across_utc_midnight(self):
        started = datetime.fromisoformat("2026-01-02T23:59:58+00:00")
        received = datetime.fromisoformat("2026-01-03T00:00:02+00:00")
        with (
            patch.object(collect, "datetime") as clock,
            patch.object(collect, "download", return_value=""),
            patch.object(collect, "fetch_checked", return_value=page()),
            patch("sys.stderr"),
        ):
            clock.now.side_effect = [started, received, received]
            result = collect.collect([VAGR])
        record = result["suppliers"][0]
        self.assertEqual(record["lastAttemptedAtTime"], started.isoformat())
        self.assertEqual(record["lastAttemptedAt"], "2026-01-02")
        self.assertEqual(record["checkedAtTime"], received.isoformat())
        self.assertEqual(record["checkedAt"], "2026-01-03")
        self.assertEqual(record["evidence"]["city"]["checkedAt"], record["checkedAt"])
        self.assertEqual(result["updatedAt"], record["checkedAt"])

    def test_robots_refusal_prevents_page_request(self):
        with (
            patch.object(collect, "download", return_value="User-agent: *\nDisallow: /") as get,
            self.assertRaises(collect.SourceError),
        ):
            collect.collect([VAGR])
        get.assert_called_once_with("https://vagr-fresh.ru/robots.txt", robots=True)

    def test_wildcard_exclusion_and_request_pacing(self):
        target = "https://example.test/items/private"
        policy = "User-agent: *\nDisallow: /*/private$\nCrawl-delay: 2.5"
        with self.assertRaises(collect.SourceError):
            collect.robots_delay(policy, target)
        self.assertEqual(collect.robots_delay(policy, target + "-public"), 2.5)

    def test_failed_collection_keeps_previous_file(self):
        with tempfile.TemporaryDirectory() as folder:
            output = Path(folder) / "catalog.json"
            collect.write_catalog({"suppliers": []}, output)
            with (
                patch.object(collect, "collect", side_effect=collect.SourceError("нет связи")),
                patch("sys.argv", ["collect", "--output", str(output)]),
                patch("sys.stderr"),
                self.assertRaises(SystemExit) as failure,
            ):
                collect.main()
            self.assertEqual(failure.exception.code, 1)
            self.assertEqual(json.loads(output.read_text()), {"suppliers": []})


if __name__ == "__main__":
    unittest.main()
