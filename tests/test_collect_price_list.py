import json
import unittest
from pathlib import Path

from scripts import price_list

URL = "https://ff59.ru/files/freshfood-price-current.pdf"
CHECKED = "2026-12-02"
PUBLISHED = "2026-11-08"


def page(number, *items):
    return "\n".join(
        [
            "FreshFood Прайс-лист для HoReCa от 08.11.2026 Заказ от 3 000 ₽",
            f"Цены указаны за единицу продажи. Наличие и доставка подтверждаются при обработке заявки. Страница {number}",
            "Код Наименование Ед. Минимум Цена Обновлено",
            *items,
        ]
    )


def parse(*pages, count):
    return price_list.parse_pages(pages, URL, CHECKED, count, PUBLISHED)


class PriceListTests(unittest.TestCase):
    def test_real_excerpt_and_changed_non_seeded_product(self):
        actual = page(
            1,
            "Овощи",
            "13 Баклажаны кг 0,5 кг 117 ₽ 28.09.2026",
            "24 Горошек сладкий кг 0,1 кг 2 291 ₽ 28.09.2026",
        )
        changed = page(2, "Фрукты и ягоды", "888 Тестовый новый сорт 0,125 кг шт 1 шт 299,50 ₽ 08.11.2026")
        offers, excluded, sections, sample = parse(actual, changed, count=3)
        self.assertEqual(len(offers), 3)
        self.assertEqual(offers[0]["minimum"], "0,5 кг")
        self.assertEqual(offers[0]["priceRub"], 117)
        self.assertEqual(offers[1]["priceRub"], 2291)
        self.assertEqual(
            offers[2],
            {
                "code": "888",
                "name": "Тестовый новый сорт 0,125 кг",
                "category": "Фрукты и ягоды",
                "priceRub": 299.5,
                "unit": "шт",
                "minimum": "1 шт",
                "priceDate": PUBLISHED,
                "sourceUrl": URL + "#page=2",
            },
        )
        self.assertEqual(excluded, {})
        self.assertEqual(sections["Фрукты и ягоды"], 2)
        self.assertIn("117 ₽", sample["quote"])

    def test_lost_rows_unknown_sections_and_unit_drift_fail_closed(self):
        line = "13 Баклажаны кг 0,5 кг 117 ₽ 28.09.2026"
        cases = [
            (page(1, "Овощи", line), 2),
            (page(1, "Овощи", line, line), 2),
            (page(1, "Новый неизвестный раздел", line), 1),
            (page(1, "Овощи", line.replace("0,5 кг", "0,5 шт")), 1),
            (page(1, "Овощи", line.replace("117 ₽", "0 ₽")), 1),
            (page(1, "Овощи", line.replace("28.09.2026", "11.11.2026")), 1),
            (page(2, "Овощи", line), 1),
        ]
        for text, count in cases:
            with self.subTest(text=text, count=count), self.assertRaises(ValueError):
                parse(text, count=count)

    def test_nonfood_and_misclassified_compote_mix_stay_out_of_search(self):
        source = page(
            1,
            "Овощи",
            "13 Баклажаны кг 0,5 кг 117 ₽ 28.09.2026",
            "82 Смесь компотная кг 0,1 кг 120 ₽ 28.09.2026",
            "Заготовки, напитки и прочее",
            "1161 Уголь древесный 9 кг шт 1 шт 563 ₽ 28.09.2026",
        )
        offers, excluded, _, _ = parse(source, count=3)
        self.assertEqual([x["code"] for x in offers], ["13"])
        self.assertEqual(excluded, {"Непищевой товар": 1, "Неоднозначная категория": 1})

    def test_published_snapshot_matches_dated_price_sheet(self):
        path = Path(__file__).resolve().parents[1] / "docs/data/catalog.json"
        record = next(
            s
            for s in json.loads(path.read_text(encoding="utf-8"))["suppliers"]
            if s["id"] == "freshfood-perm"
        )
        offers = {item["code"]: item for item in record["offers"]}
        coverage = record["priceListCoverage"]
        self.assertEqual(len(offers), coverage["importedRows"])
        self.assertEqual(coverage["publishedRows"], len(offers) + sum(coverage["excluded"].values()))
        self.assertTrue(
            all(x["priceDate"] <= record["priceListDate"] <= record["checkedAt"] for x in offers.values())
        )
        self.assertEqual(set(record["products"]), {x["name"] for x in offers.values()})
        # The dated sheet has a known first row and final page. A new dated
        # edition can change codes, products, prices and page count.
        if record["priceListDate"] == PUBLISHED:
            self.assertEqual((coverage["publishedRows"], len(offers)), (186, 184))
            self.assertEqual((offers["13"]["name"], offers["13"]["priceRub"]), ("Баклажаны", 117))
            self.assertEqual(offers["263"]["sourceUrl"], URL + "#page=9")
            self.assertNotIn("82", offers)
            self.assertNotIn("1161", offers)
