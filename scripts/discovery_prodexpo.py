"""Public listings of the food trade fair run by Expocentre."""

import re
from collections import defaultdict, deque
from dataclasses import dataclass
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit

if __package__:
    from .collect import Page, SourceError
else:
    from collect import Page, SourceError

INDEX = "https://icatalog.expocentr.ru/ru"
HOST = "icatalog.expocentr.ru"
EDITION_PATH = r"/ru/exhibitions/[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}"

# Exact food rubrics from the organiser. Packaging, equipment, services and
# generic labels such as "Российский экспортёр" cannot qualify a participant.
FOOD_RUBRICS = {
    "Овощи, фрукты и зелень": (
        "Свежие овощи, салаты, фрукты, ягоды, зелень",
        "Овощные смеси",
        "Овощи, фрукты, ягоды, грибы, дикоросы",
        "Грибы и ягоды",
        "Грибы",
        "Дикоросы",
        "Замороженные фрукты, овощи, грибы, ягоды",
    ),
    "Молочная продукция": (
        "Сыры",
        "Сливочное масло",
        "Молоко цельное, пастеризованное",
        "Сметана",
        "Йогурты, творожки, молочные коктейли",
        "Кефир, ряженка, кисломолочная продукция",
        "Сливки и сливочные продукты",
        "Творог и творожные продукты",
    ),
    "Хлеб и выпечка": (
        "Хлеб и хлебобулочные изделия",
        "Замороженные кондитерские и хлебобулочные изделия",
        "Сушки, сухари, баранки, соломка, хлебцы",
        "Пироги, пирожки, сырники, блинчики, тесто",
        "Кондитерские изделия, хлебопекарная продукция",
    ),
    "Бакалея": (
        "Крупы",
        "Макароны и макаронные изделия",
        "Мукомольная продукция",
        "Бакалея",
        "Зерно и зернопродукты",
        "Хлопья, мюсли, каши быстрого приготовления, сухие завтраки",
        "Растительные масла",
        "Оливковое масло",
        "Соль",
    ),
    "Мясо и птица": (
        "Мясные деликатесы",
        "Колбасы, ветчины",
        "Мясо свежее, охлажденное",
        "Мясо замороженное",
        "Мясо, птица и субпродукты",
        "Дичь, птица",
        "Мясные субпродукты",
        "Замороженные полуфабрикаты из мяса",
        "Замороженные полуфабрикаты из птицы",
        "Консервы мясные",
    ),
    "Рыба и морепродукты": (
        "Морепродукты",
        "Икра рыб",
        "Консервы рыбные",
        "Рыба замороженная",
        "Рыба живая и охлажденная",
        "Вяленая, сушеная рыба и морепродукты",
        "Замороженные полуфабрикаты из рыбы и морепродуктов",
        "Копченая рыба",
        "Соленая рыба",
        "Рыбные снеки",
    ),
    "Орехи и сухофрукты": ("Орехи, семечки, сухофрукты", "Орехи, семечки"),
    "Кондитерские изделия": (
        "Кондитерские изделия",
        "Вафли, печенье, пряники, крекеры",
        "Шоколад и шоколадные изделия, батончики",
        "Зефир, пастила, суфле, мармелад",
        "Карамель, ирис, леденцы",
        "Торты, пирожные",
    ),
    "Напитки": (
        "Соки, нектары, смузи",
        "Лимонады",
        "Питьевая вода",
        "Газированные напитки",
        "Минеральная и лечебная вода",
        "Квас",
        "Морсы, кисели, компоты",
        "Зерновой кофе",
        "Растворимый кофе",
        "Байховый (листовой) чай",
        "Чайные напитки",
    ),
}

CATEGORY = {label: group for group, labels in FOOD_RUBRICS.items() for label in labels}


class Anchors(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.links = []
        self.href = None
        self.parts = []
        self.feed(html)
        self.close()

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            self.href = dict(attrs).get("href")
            self.parts = []

    def handle_data(self, data):
        if self.href:
            self.parts.append(data)

    def handle_endtag(self, tag):
        if tag == "a" and self.href:
            self.links.append((self.href.strip(), " ".join("".join(self.parts).split())))
            self.href = None


def latest_edition(html):
    editions = []
    for href, name in Anchors(html).links:
        url = urlsplit(urljoin(INDEX, href))
        year = re.fullmatch(r"ПРОДЭКСПО\s*[-–—]\s*(20\d\d)", name, re.I)
        if year and url.netloc == HOST and re.fullmatch(EDITION_PATH, url.path):
            editions.append((int(year[1]), f"https://{HOST}{url.path}"))
    if not editions:
        raise SourceError("В указателе ЭКСПОЦЕНТРа не найдена выставка «Продэкспо»")
    return max(editions)


def text_of(html):
    page = Page()
    page.feed(html)
    page.close()
    return page.text


def organization_key(name):
    words = re.findall(r"[a-zа-я0-9]+", name.casefold().replace("ё", "е"))
    return "".join(w for w in words if w not in {"ооо", "зао", "оао", "ао", "пао", "ип", "ooo"})


@dataclass(frozen=True)
class Entry:
    number: str
    name: str
    card: str
    country: str
    products: tuple[str, ...]


def parse_listing(html, edition):
    count = re.search(r"Список компаний\s*<span\b[^>]*>\s*([\d\s]+)</span>", html, re.I)
    table = re.search(r'<table\b[^>]*\bid=["\']fresh-table["\'][^>]*>(.*?)</table>', html, re.S | re.I)
    if not count or not table:
        raise SourceError("Пропал счётчик или таблица участников выставки")
    expected = int("".join(count[1].split()))
    body = re.search(r"<tbody\b[^>]*>(.*?)</tbody>", table[1], re.S | re.I)
    rows = re.findall(r"<tr\b[^>]*>(.*?)</tr>", body[1], re.S | re.I) if body else []
    # The source paginates client-side. A switch to server pagination or a
    # truncated HTTP 200 must not replace the previous complete snapshot.
    if not rows or len(rows) != expected:
        raise SourceError(f"В таблице доступно {len(rows)} из {expected} строк")
    entries = []
    edition_path = urlsplit(edition).path
    card_path = edition_path + "/exhibitors/"
    for row in rows:
        number = name = country = None
        products = []
        for href, label in Anchors(row).links:
            url = urlsplit(urljoin(edition + "/", href))
            if url.netloc != HOST:
                continue
            if url.path.startswith(card_path) and url.path[len(card_path) :].isdigit():
                number = url.path[len(card_path) :]
                name = label
            elif url.path.startswith(edition_path + "/countries/"):
                country = label
            elif url.path.startswith(edition_path + "/rubricator/") and label in CATEGORY:
                products.append(label)
        if not (number and name and country):
            raise SourceError("В строке выставки отсутствует карточка, название или страна")
        entries.append(
            Entry(number, name, edition + "/exhibitors/" + number, country, tuple(dict.fromkeys(products)))
        )
    return entries


def eligible_order(entries, known_cards):
    buckets = defaultdict(deque)
    cards = {}
    for entry in entries:
        if entry.country != "Россия" or not entry.products or entry.card in known_cards:
            continue
        if entry.number in cards:
            original = cards[entry.number]
            entry = Entry(
                original.number,
                original.name,
                original.card,
                original.country,
                tuple(dict.fromkeys(original.products + entry.products)),
            )
        cards[entry.number] = entry
    # Distinct registration IDs may represent separate companies with the same
    # legal name. Only combine stands attached to the same canonical profile.
    # Round-robin across food categories before visiting the next registration.
    for entry in sorted(cards.values(), key=lambda row: int(row.number), reverse=True):
        buckets[CATEGORY[entry.products[0]]].append(entry)
    result = []
    while any(buckets.values()):
        for group in FOOD_RUBRICS:
            if buckets[group]:
                result.append(buckets[group].popleft())
    return result


def company_site(href):
    if not href or any(c.isspace() for c in href) or "\\" in href:
        return None
    try:
        parts = urlsplit(href)
        host = parts.hostname or ""
        if (
            parts.scheme not in {"http", "https"}
            or not re.fullmatch(r"[\w.-]+\.[^\W\d_]{2,}", host)
            or parts.username is not None
            or parts.password is not None
            or parts.port is not None
            or host == HOST
        ):
            return None
    except ValueError:
        return None
    return href


# These are search terms, not supplier seeds. Store a term only if the
# participant explicitly uses it in its published description.
SPECIFIC_PRODUCTS = {
    "Молочная продукция": (
        "Маскарпоне",
        "Моцарелла",
        "Сулугуни",
        "Рикотта",
        "Буррата",
        "Страчателла",
        "Чеддер",
        "Пармезан",
        "Бри",
        "Камамбер",
        "Фета",
        "Гауда",
        "Творог",
        "Кефир",
        "Сметана",
        "Йогурт",
    ),
    "Мясо и птица": ("Сало", "Бекон", "Салями"),
    "Овощи, фрукты и зелень": ("Малина", "Голубика", "Клюква", "Брусника", "Черника", "Клубника"),
    "Бакалея": ("Гречка", "Гречиха", "Рис", "Овес", "Пшеница", "Соя"),
    "Хлеб и выпечка": ("Бриошь", "Лаваш"),
    "Орехи и сухофрукты": ("Фундук", "Миндаль", "Кешью", "Арахис", "Курага", "Изюм", "Чернослив"),
}
PRODUCT_CATEGORY = {p: group for group, terms in SPECIFIC_PRODUCTS.items() for p in terms}
PRODUCT_TERM = re.compile(r"(?<!\w)(?:" + "|".join(map(re.escape, PRODUCT_CATEGORY)) + r")(?!\w)", re.I)


def description_terms(description):
    # A sorted word index supports arbitrary product queries without republishing
    # a participant's promotional copy or contact details as the site's own text.
    text = re.sub(r"(?:https?://|www\.)\S+|\S+@\S+", " ", description.casefold().replace("ё", "е"))
    return sorted(set(re.findall(r"(?<![\w@])[а-яa-z]{3,}(?![\w@])", text)))


def address_location(address):
    # Publish only a named locality or region. Never the street, office, or a full address.
    locality = region = None
    for part in address.split(","):
        part = part.strip()
        place = re.fullmatch(
            r"(?:г\.|город|с\.|село|пос\.|посёлок|поселок|дер\.|д\.)\s*"
            r"([А-ЯЁ][А-Яа-яЁё -]*[А-Яа-яЁё])",
            part,
        )
        if place and not locality:
            locality = place[1].strip()
        if re.fullmatch(
            r"(?:[А-ЯЁ][А-Яа-яЁё -]+ (?:обл\.?|область|край|автономный округ)|"
            r"(?:Республика|Респ\.) [А-ЯЁ][А-Яа-яЁё -]+)",
            part,
        ):
            region = re.sub(r" обл\.?$", " область", part)
    return locality, region


def parse_card(html, entry):
    title = re.search(r'<h3\b[^>]*class=["\']panel-title["\'][^>]*>(.*?)</h3>', html, re.I | re.S)
    section = re.search(r'<dl\b[^>]*class=["\']dl-horizontal["\'][^>]*>(.*?)</dl>', html, re.I | re.S)
    if not title or organization_key(text_of(title[1])) != organization_key(entry.name) or not section:
        raise SourceError(f"Изменилась карточка экспонента {entry.number}")
    fields = {}
    for label, value in re.findall(r"<dt\b[^>]*>(.*?)</dt>\s*<dd\b[^>]*>(.*?)</dd>", section[1], re.I | re.S):
        fields[text_of(label).rstrip(":").strip()] = value
    if text_of(fields.get("Страна", "")) != "Россия":
        raise SourceError(f"Страна в карточке {entry.number} расходится со списком")
    city = text_of(fields.get("Город", "")) or None
    website = next(
        (site for href, _ in Anchors(fields.get("Сайт", "")).links if (site := company_site(href))), None
    )
    address_city, origin_region = address_location(text_of(fields.get("Адрес", "")))
    description = text_of(fields.get("Описание", "")).replace("ё", "е")
    mentions = list(dict.fromkeys(match[0].capitalize() for match in PRODUCT_TERM.finditer(description)))
    return {
        "city": city or address_city,
        "originRegion": origin_region,
        "website": website,
        "productMentions": mentions,
        "descriptionTerms": description_terms(description),
    }
