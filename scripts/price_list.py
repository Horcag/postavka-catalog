"""Read the supplier's price table, keeping the date, selling unit and page of each row."""

import io
import re
from collections import Counter
from datetime import date, datetime
from decimal import Decimal

# The PDF uses its own sections. Only the search index uses the catalog's broader groups.
SEARCH_CATEGORY = {
    "Овощи": "Овощи и зелень",
    "Фрукты и ягоды": "Фрукты и ягоды",
    "Зелень, салаты и грибы": "Овощи и зелень",
    "Грибы": "Грибы",
    "Орехи, сухофрукты и семена": "Орехи и сухофрукты",
    "Специи, бобовые и бакалея": "Бакалея",
    "Заготовки, напитки и прочее": "Заготовки и напитки",
    "Яйцо": "Яйца",
}
DATE = r"\d{2}\.\d{2}\.\d{4}"
MONEY = r"(?:[1-9]\d{0,2}(?: \d{3}){1,2}|0|[1-9]\d{0,8})(?:,\d{1,2})?"
HEADER = re.compile(rf"FreshFood Прайс-лист для HoReCa от ({DATE}) Заказ от {MONEY} ₽")
COLUMNS = "Код Наименование Ед. Минимум Цена Обновлено"
ROW = re.compile(
    rf"(?P<code>[1-9]\d{{0,8}}) (?P<name>[^₽]{{2,120}}?) (?P<unit>кг|шт|л|уп|упак) "
    rf"(?P<minimum>(?:0|[1-9]\d*)(?:,\d{{1,3}})?) (?P=unit) (?P<price>{MONEY}) ₽ (?P<date>{DATE})"
)


def iso_date(value):
    return datetime.strptime(value, "%d.%m.%Y").date().isoformat()


def parse_pages(pages, url, checked_at, expected_count, expected_date):
    offers = []
    evidence = {}
    seen = set()
    excluded = Counter()
    category_pages = {}
    for number, text in enumerate(pages, 1):
        lines = [" ".join(line.split()) for line in text.splitlines() if line.strip()]
        header = HEADER.fullmatch(lines[0]) if len(lines) >= 5 else None
        if not header or not lines[1].endswith(f" Страница {number}") or lines[2] != COLUMNS:
            raise ValueError(f"FreshFood: изменилась структура таблицы на странице {number}")
        if iso_date(header[1]) != expected_date or expected_date > checked_at:
            raise ValueError("FreshFood: дата PDF расходится со страницей прайса или находится в будущем")
        category = None
        for line in lines[3:]:
            if line in SEARCH_CATEGORY:
                category = line
                category_pages.setdefault(category, number)
                continue
            if line.startswith("FreshFood · Пермь · ff59.ru ·"):
                continue
            row = ROW.fullmatch(line)
            if not row or category is None:
                raise ValueError(f"FreshFood: не распознана строка или категория на странице {number}")
            code, name, unit = row["code"], row["name"], row["unit"]
            price = Decimal(row["price"].replace(" ", "").replace(",", "."))
            minimum = row["minimum"]
            price_date = iso_date(row["date"])
            if (
                code in seen
                or price <= 0
                or Decimal(minimum.replace(",", ".")) <= 0
                or price_date > expected_date
            ):
                raise ValueError(f"FreshFood: код, цена, минимум или дата позиции {code} требуют проверки")
            seen.add(code)
            # Do not advertise fuel as food or a compote ingredient as a vegetable.
            if re.search(r"\bуголь древесный\b", name, re.IGNORECASE):
                excluded["Непищевой товар"] += 1
                continue
            if category == "Овощи" and re.search(r"\bкомпот\w*\b", name, re.IGNORECASE):
                excluded["Неоднозначная категория"] += 1
                continue
            page_url = f"{url}#page={number}"
            offers.append(
                {
                    "code": code,
                    "name": name,
                    "category": category,
                    "unit": unit,
                    "priceRub": int(price) if price == price.to_integral_value() else float(price),
                    "minimum": f"{minimum} {unit}",
                    "priceDate": price_date,
                    "sourceUrl": page_url,
                }
            )
            if len(offers) == 1:
                evidence.update({"url": page_url, "quote": line, "checkedAt": checked_at})
    if not offers or len(seen) != expected_count:
        raise ValueError(f"FreshFood: в HTML заявлено {expected_count} позиций, в PDF прочитано {len(seen)}")
    return offers, dict(excluded), category_pages, evidence


def read_price_list(pdf, url, html_text, checked_at):
    # Core catalog pages remain importable without a PDF reader (e.g. the read-only server).
    try:
        from pypdf import PdfReader
        from pypdf.errors import PdfReadError
    except ImportError as error:
        raise ValueError("Для чтения прайса установите requirements/collect.txt") from error

    summary = re.search(rf"Прайс от ({DATE}) · (\d+) позици(?:я|и|й)\b", html_text)
    if not summary or not pdf.startswith(b"%PDF-"):
        raise ValueError("FreshFood: не удалось подтвердить PDF, дату и число позиций на странице")
    published = iso_date(summary[1])
    try:
        reader = PdfReader(io.BytesIO(pdf), strict=True)
        if reader.is_encrypted or not 1 <= len(reader.pages) <= 100:
            raise ValueError("FreshFood: недоступная или слишком большая таблица")
        offers, excluded, pages, example = parse_pages(
            (page.extract_text() for page in reader.pages),
            url,
            checked_at,
            int(summary[2]),
            published,
        )
    except PdfReadError as error:
        raise ValueError("FreshFood: повреждённый или нечитаемый PDF") from error

    return offers, published, excluded, pages, example


def apply_price_list(record, reader_result, pdf_url, index_url):
    offers, published, excluded, pages, example = reader_result
    checked_at = record["checkedAt"]
    first = offers[0]
    groups = {}
    evidence_rows = []
    for offer in offers:
        category = SEARCH_CATEGORY[offer["category"]]
        group = groups.setdefault(category, [])
        if offer["name"] not in group:
            group.append(offer["name"])
            evidence_rows.append(
                {
                    "value": offer["name"],
                    "category": category,
                    "quote": offer["name"],
                    "url": offer["sourceUrl"],
                }
            )
    grouped_sections = []
    for section, number in pages.items():
        category = SEARCH_CATEGORY[section]
        if category in groups:
            grouped_sections.append({"value": category, "quote": section, "url": f"{pdf_url}#page={number}"})
    products = list(dict.fromkeys(item["value"] for item in evidence_rows))
    row_date = date.fromisoformat(first["priceDate"]).strftime("%d.%m.%Y")
    price = str(first["priceRub"]).replace(".", ",")
    record.update(
        {
            "offers": offers,
            "priceListDate": published,
            "priceListUrl": pdf_url,
            "priceListCoverage": {
                "publishedRows": len(offers) + sum(excluded.values()),
                "importedRows": len(offers),
                "excluded": excluded,
            },
            "categories": list(groups),
            "productsByCategory": groups,
            "products": products,
            "price": f"{first['name']}, {price} ₽/{first['unit']} (цена от {row_date})",
        }
    )
    record["sources"].extend(
        [
            {"url": index_url, "label": "Страница оптового прайса"},
            {"url": pdf_url, "label": "Прайс-лист для HoReCa (PDF)"},
        ]
    )
    record["evidence"].update(
        {
            "price": example,
            "offers": {**example, "quote": COLUMNS},
            "priceListDate": {
                "url": pdf_url,
                "checkedAt": checked_at,
                "quote": f"Прайс-лист для HoReCa от {date.fromisoformat(published):%d.%m.%Y}",
            },
            "products": {**example, "quote": first["name"], "items": evidence_rows},
            "categories": {
                "url": grouped_sections[0]["url"],
                "checkedAt": checked_at,
                "quote": grouped_sections[0]["quote"],
                "items": grouped_sections,
            },
        }
    )
