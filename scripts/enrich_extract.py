"""Promote an exhibitor using evidence from the exhibitor's own published pages."""

import re
from dataclasses import dataclass
from datetime import date
from urllib.parse import urlsplit

# These groups classify the object of a supply statement. They never generate a
# product from an exhibition rubric, menu, recommendation, recipe or customer list.
FOODS = {
    "Молочная продукция": r"сыр(?:ы|а|ов)?|молоко|сливки|творог|йогурт(?:ы)?|кефир|сметан[ау]|маскарпоне|моцарелл[ау]|пармезан|брынз[ау]|сулугуни|ряженк[ау]",
    "Рыба и морепродукты": r"рыб[ау]|морепродукт(?:ы)?|лосос[ья]|форель|креветк[иу]|мидии|икр[ау]|краб(?:ы|а)?",
    "Мясо и птица": r"мясо|говядин[ау]|курятин[ау]|свинин[ау]|индейк[ау]|колбас[ауы]|сосиски|бекон|пельмени|салями",
    "Хлеб и выпечка": r"хлеб(?:а)?|выпечк[ау]|булочк[иу]|круассан(?:ы)?|пирог(?:и)?|пирожки|лаваш|багет(?:ы)?|бриошь",
    "Фрукты и ягоды": r"фрукты|ягод[ауы]|яблок[оиа]|груш[аиу]|банан(?:ы)?|мандарин(?:ы)?|апельсин(?:ы)?|малин[ау]|голубик[ау]|клубник[ау]|виноград",
    "Овощи и зелень": r"овощи|зелень|томат(?:ы)?|помидор(?:ы)?|огур(?:ец|цы)|картофель|морковь|капуст[ау]|базилик|укроп|петрушк[ау]|св[её]кл[ау]",
    "Орехи и сухофрукты": r"орех(?:и)?|сухофрукты|миндаль|фундук|кешью|финики|чернослив|кураг[ау]|изюм",
    "Напитки": r"сок[аи]?|напит(?:ок|ки)|вод[ау]|кофе|чай|чаи|квас|морс(?:ы)?|лимонад(?:ы)?",
    "Кондитерские изделия": r"шоколад|мармелад|конфет[ыау]|печенье|пряники|пастил[ау]|зефир|торт(?:ы)?|вафли",
    "Бакалея": r"сироп(?:ы|а)?|масл[ао]|соус(?:ы)?|приправ[ауы]|специи|круп[ауы]|мук[ау]|макароны|рис|гречк[уа]|м[её]д|сахар|уксус",
}
FOOD = [(label, re.compile(r"\b(?:" + pattern + r")\b", re.IGNORECASE)) for label, pattern in FOODS.items()]
LEGAL = r"(?:ООО|ОАО|ЗАО|ПАО|АО|ИП|общество с ограниченной ответственностью|акционерное общество)"
SELL = r"(?:поставляем|производим|изготавливаем|выпускаем|прода[её]м оптом|предлагаем оптом)"
SALE = re.compile(r"\b" + SELL + r"\s+([^.;!?\n]{2,130})", re.IGNORECASE)
CUT = re.compile(
    r"\s+(?:от|для|по|при|из|на|под|в|через|котор\w+|вместо|без|с|со)\s+|\s*[:—;!?]", re.IGNORECASE
)
FOREIGN = re.compile(
    r"\b(?:партн[её]р\w*|конкурент\w*|клиент\w*|покупател\w*|отзыв\w*|"
    r"друг(?:ой|ая|ого|их) (?:продав|компани|производител)|пример\w*|цитат\w*)\b",
    re.IGNORECASE,
)
NEGATIVE = re.compile(
    r"\b(?:не|нет|ранее|прежде|раньше|планируем|перестали|архив\w*|устаревш\w*)\b", re.IGNORECASE
)
NOT_FOOD = re.compile(
    r"\b(?:оборудован|упаков|фасов|тар[ауые]|канистр|бутыл|бочк|пакет|сырь[ея]|"
    r"лини[июя]|услуг|станок|станки|аппарат|магазин|посуд|аналоги|сайт|выставк|моторн|машинн|техническ|декоративн|сувенир|инструмент|контейнер|ножи|пластиков|подставк|полк[ауи]|макет)",
    re.IGNORECASE,
)
AMOUNT = r"(?P<amount>(?:\d{1,3}(?:[ \u00a0]\d{3})+|\d+)(?:[,.]\d+)?)"
UNIT = r"(?P<unit>₽|руб(?:л(?:ей|я|ь))?\.?|килограмм\w*|кг|литр\w*|тонн\w*|т\b|шт\.?|л\b|канистр\w*|короб(?:ка|ок|ки))"
AMOUNT_UNIT = AMOUNT + r"\s*" + UNIT + r"(?!\w)"
ORDER = re.compile(
    r"\b(?:минимальн\w* (?:сумма заказа|заказ|парти[яи](?: поставки| заказа| отгрузки)?)|"
    r"оптовый заказ|заказы принимаем)\s*(?:составляет\s*|от\s*|не менее\s*|[—–:-]\s*)*" + AMOUNT_UNIT,
    re.IGNORECASE,
)
PRODUCT_MIN = re.compile(
    r"\b" + SELL + r"\s+(?P<product>[а-яё][а-яё -]{1,60}?)\s+от\s+" + AMOUNT_UNIT, re.IGNORECASE
)
DELIVERY = re.compile(r"\b(?:доставк\w*|доставляем|самовывоз|привозим)\b", re.IGNORECASE)
CONCRETE = re.compile(
    r"\b(?:бесплатн\w*|ежедневно|самовывоз\s+(?:в день|день в день)|"
    r"в день (?:заказа|обращения)|на следующий день|\d+[ -]*(?:дн\w*|час\w*)|"
    r"\d[\d ,.]*\s*₽|по всей России|по России)\b",
    re.IGNORECASE,
)
ROLE = re.compile(
    r"^(?:info|sales|opt|office|order[s]?|zakaz|sale|export|contact[s]?|b2b|market|hello)(?:[._+\-\d].*)?$",
    re.IGNORECASE,
)
EMAIL = re.compile(r"(?<![\w.+-])([a-z0-9._%+-]+)@([a-z0-9.-]+\.[a-z]{2,})(?![\w-]|\.[\w-])", re.IGNORECASE)
PHONE = re.compile(
    r"(?<!\d)(?:\+7|8)[ ()\u00a0-]*\d{3}[ ()\u00a0-]*\d{3}[ ()\u00a0-]*\d{2}[ ()\u00a0-]*\d{2}(?!\d)"
)
CONTACT = re.compile(
    r"отдел продаж|телефон|при[её]м заказов|контакты|связаться|позвонить|оптовый отдел", re.IGNORECASE
)


@dataclass(frozen=True)
class Fact:
    value: str
    quote: str
    url: str
    method: str = "rule"
    also_found_by_rule: bool = False

    def evidence(self, checked_at):
        proof = {"quote": self.quote, "url": self.url, "checkedAt": checked_at, "method": self.method}
        if self.method == "model":
            proof.update(validatedBy="source_rule", alsoFoundByRule=self.also_found_by_rule)
        return proof


def host(url):
    try:
        parts = urlsplit(url)
        if parts.scheme not in {"https", "http"} or parts.username or parts.password or parts.port:
            return ""
        return (parts.hostname or "").casefold().removeprefix("www.")
    except (ValueError, TypeError):
        return ""


def organization(name):
    words = re.sub(r"\b" + LEGAL + r"\b", " ", name, flags=re.IGNORECASE)
    return re.findall(r"[а-яёa-z0-9]+", words.casefold())


def legal_name_pattern(name):
    words = organization(name)
    if not words:
        return None
    spelling = r"[\s-]+".join(re.escape(str(word)) for word in words)
    form = r"\b" + LEGAL + r"\s+"
    return re.compile(
        form
        + r"(?:[«„“\"]"
        + spelling
        + r"[»”\"]|"
        + spelling
        + r"(?=\s*(?:[,;.|)\n]|ИНН\b|КПП\b|ОГРН\b|$)))",
        re.IGNORECASE,
    )


def identity(candidate, pages):
    pattern = legal_name_pattern(candidate["name"])
    if not pattern:
        return None
    for page in pages:
        text = page["text"]
        for m in pattern.finditer(text):
            start = max(text.rfind(token, 0, m.start()) for token in ("\n\n", ".", "!", "?"))
            prefix = text[max(start + 1, m.start() - 150) : m.start()]
            if FOREIGN.search(prefix):
                continue
            context = text[max(0, m.start() - 100) : m.end() + 120]
            if re.search(
                r"контакты|реквизиты|отдел продаж|copyright|©|производител|наша компания|ИНН|адрес|оператор",
                context,
                re.IGNORECASE,
            ):
                return Fact(candidate["name"], m[0], page["url"])
    inn = str(candidate.get("inn") or candidate.get("taxId") or "")
    if re.fullmatch(r"\d{10}|\d{12}", inn):
        for page in pages:
            match = re.search(r"\bИНН\s*[:№]?\s*" + inn + r"\b", page["text"], re.IGNORECASE)
            if match and not FOREIGN.search(page["text"][max(0, match.start() - 85) : match.start()]):
                return Fact(candidate["name"], match[0], page["url"])
    return None


def seller_text(page, candidate):
    # Plain text still preserves heading/paragraph breaks from the bounded reader.
    # An attributed section cannot lend its customer's products or conditions
    # to the current seller, even when a model quotes just one sentence in it.
    kept = []
    suppressed = False
    other_legal = False
    for line in page["text"].splitlines():
        stripped = line.strip()
        byline = re.match(r"^(?:" + LEGAL + r")\s*[«\"„]([^»”\"]{2,85})[»”\"]", stripped, re.IGNORECASE)
        if byline:
            other_legal = organization(byline[1]) != organization(candidate["name"])
        if re.match(
            r"^(?:(?:наш[иа]?|зарубежны[ейх]|иностранны[ейх])\s+)?(?:партн[её]р(?:ы|ов)?|отзыв(?:ы|ов)?|клиенты)\b",
            stripped,
            re.IGNORECASE,
        ):
            suppressed = True
        if not other_legal and re.fullmatch(
            r"(?:контакты|реквизиты|наш[аи] (?:продукция|производство|условия)|"
            r"условия (?:поставки|заказа)|отдел продаж)[: .]*",
            stripped,
            re.IGNORECASE,
        ):
            suppressed = False
        testimonial = stripped.startswith(("«", '"')) and SALE.search(stripped)
        if not (other_legal or suppressed or testimonial):
            kept.append(line)
    return "\n".join(kept)


def clauses(page):
    for block in page["text"].splitlines():
        for sentence in re.split(r"(?<=[.!?])\s+(?=[А-ЯЁA-Z«])", block):
            text = sentence.strip(" \t")
            if 1 < len(text) <= 480:
                yield text


def acceptable_context(text):
    signed = re.sub(r"\bне (?:менее|меньше|ниже)(?=\s+\d)", "от", text, flags=re.IGNORECASE)
    return not (FOREIGN.search(signed) or NEGATIVE.search(signed) or "?" in signed)


def category(product, statement=""):
    if not product or len(product.split()) > 7 or NOT_FOOD.search(product):
        return None
    if re.search(r"\bмасл[ао]\b", product, re.IGNORECASE) and not re.search(
        r"\b(?:пищев|сливочн|растительн|оливков|подсолнечн|рапсов|кокосов|льнян|кунжутн|топл[её]н)",
        product,
        re.IGNORECASE,
    ):
        return None
    if re.search(r"\bвод[ау]\b", product, re.IGNORECASE) and not re.search(
        r"\b(?:питьев|минеральн|столов|газирован|артезиан)", product, re.IGNORECASE
    ):
        return None
    for label, identifier in FOOD:
        if identifier.search(product):
            return label
    # Open vocabulary for explicitly identified edible ingredients: no brand or
    # item registry is needed for a new named paste, powder or additive.
    edible = re.fullmatch(
        r"пищев\w+ (?:паст[ау]|концентрат(?:ы)?|порошок|ингредиент(?:ы)?|добавк[ауи]) "
        r"[а-яё][а-яё -]{2,45}",
        product,
        re.IGNORECASE,
    )
    if edible or re.search(r"\bдля непосредственного употребления в пищу\b", statement, re.IGNORECASE):
        return "Пищевые ингредиенты"
    return None


def named_products(sentence):
    match = SALE.search(sentence)
    if (
        not match
        or not acceptable_context(sentence)
        or re.search(r"\bдля (?:двигател|редуктор|станк|гидравлик|непищев)", sentence, re.IGNORECASE)
    ):
        return []
    phrase = CUT.split(match[1], maxsplit=1)[0].strip(" ,.")
    # An accessory "для производства сыра" cannot lend its customer's product to its seller.
    if NOT_FOOD.search(phrase):
        return []
    values = []
    for item in re.split(r"\s*,\s*|\s+и\s+", phrase):
        item = item.strip(" .:;,")
        if re.fullmatch(r"[а-яёa-z][а-яёa-z0-9 -]{1,70}", item, re.IGNORECASE) and category(item, sentence):
            values.append(item)
    return values


def unit_group(unit):
    unit = unit.lower().rstrip(".")
    for group, prefix in (
        ("₽", ("руб", "₽")),
        ("кг", ("килограмм", "кг")),
        ("л", ("литр", "л")),
        ("т", ("тонн", "т")),
        ("канистра", ("канистр",)),
        ("коробка", ("короб",)),
    ):
        if unit.startswith(prefix):
            return group
    return unit


def commercial(field, sentence, products):
    if not acceptable_context(sentence) or len(sentence) > 250:
        return None
    if field == "delivery":
        if DELIVERY.search(sentence) and CONCRETE.search(sentence):
            return sentence.strip(), None
        return None
    if re.search(r"\b(?:скидк|бонус|подарок|акци[яию]|оплат[ауые]|без минимальн)", sentence, re.IGNORECASE):
        return None
    match = ORDER.search(sentence)
    if match:
        # Keep a free-shipping qualification on the logistics side.
        if DELIVERY.search(sentence) or re.search(
            r"стоимость (?:упаковки|тары)|вес (?:упаковки|тары)", sentence, re.IGNORECASE
        ):
            return None
    else:
        match = PRODUCT_MIN.search(sentence)
        if not match or match["product"].casefold() not in products:
            return None
    value = float(match["amount"].replace(" ", "").replace("\u00a0", "").replace(",", "."))
    if value <= 0:
        return None
    # Preserve qualifications at the end of the source statement.
    return sentence.strip() if sentence[match.end() :].strip(" .") else match[0], (
        unit_group(match["unit"]),
        value,
    )


def delivery_rank(text):
    freight = bool(re.search(r"до (?:ТК|терминала транспортной компании)\b", text, re.IGNORECASE))
    return (
        freight,
        bool(re.search(r"бесплатн|стоимость|₽", text, re.IGNORECASE)),
        bool(re.search(r"в [А-ЯЁ][а-яё]+", text)),
        -len(text),
    )


def proposed_commercial(field, value, sentence):
    if (
        not acceptable_context(sentence)
        or len(sentence) > 230
        or re.search(
            r"скидк|бонус|упаковк|фасовк|стоимость тары|без минимальн|оплат[ауые]|доплат|подарок|партн[её]р",
            sentence,
            re.IGNORECASE,
        )
    ):
        return None
    if field == "minimum":
        if DELIVERY.search(sentence) or not re.search(
            r"\b(?:отгружаем|принимаем (?:оптовые )?(?:заказы|заявки)|отгрузим заказ|заявки принимаются)\b",
            sentence,
            re.IGNORECASE,
        ):
            return None
        threshold = re.search(
            r"\b(?:от|не менее|не меньше|не ниже|начиная с)\s+" + AMOUNT_UNIT, sentence, re.IGNORECASE
        )
        if threshold and threshold["amount"] in value and threshold["unit"].casefold() in value.casefold():
            n = float(threshold["amount"].replace(" ", "").replace("\u00a0", "").replace(",", "."))
            if n > 0:
                return sentence.rstrip("."), (unit_group(threshold["unit"]), n)
    if (
        field == "delivery"
        and len(value.split()) >= 2
        and re.search(r"\b(?:развозим|доставляем|привозим|отправляем)\b", sentence, re.IGNORECASE)
        and re.search(
            r"\b(?:по (?:понедельникам|вторникам|средам|четвергам|пятницам|субботам|воскресеньям)|"
            r"до (?:терминала|склада покупателя)|в пункт выдачи|дважды в неделю)\b",
            sentence,
            re.IGNORECASE,
        )
    ):
        return sentence.rstrip("."), None
    return None


def minimum_choice(matches):
    groups = {}
    for fact, (unit, threshold) in matches:
        same_unit = groups.setdefault(unit, {})
        if threshold not in same_unit or (fact.method == "model" and same_unit[threshold].method == "rule"):
            same_unit[threshold] = fact
    if any(len(values) > 1 for values in groups.values()):
        return None
    for unit in ("кг", "л", "т", "₽", "шт", *groups):
        if unit in groups:
            return next(iter(groups[unit].values()))
    return None


def contact_facts(pages, site):
    facts = {}
    for page in pages:
        text = page["text"]
        for m in EMAIL.finditer(text):
            if m[2].casefold().removeprefix("www.") == site and ROLE.fullmatch(m[1]):
                facts.setdefault("email", Fact(m[0].lower(), m[0], page["url"]))
        for m in PHONE.finditer(text):
            # Sales/contact labels must describe this number, not a customer's testimonial.
            context = text[max(0, m.start() - 55) : m.start()]
            if not CONTACT.search(context) or FOREIGN.search(context):
                continue
            digits = re.sub(r"\D", "", m[0])
            phone = f"+7 ({digits[1:4]}) {digits[4:7]}-{digits[7:9]}-{digits[9:11]}"
            facts.setdefault("phone", Fact(phone, m[0], page["url"]))
    return facts


def verified_suggestions(proposals, pages):
    records = (
        proposals.get("proposals", proposals.get("fields", [])) if isinstance(proposals, dict) else proposals
    )
    if not isinstance(records, list):
        return
    page_lookup = {page["url"]: page for page in pages}
    for item in records[:60]:
        if not isinstance(item, dict):
            continue
        field, value, quote, url = (item.get(k) for k in ("field", "value", "quote", "url"))
        if not all(isinstance(s, str) and s.strip() for s in (field, value, quote, url)):
            continue
        if len(quote) > 480 or len(value) > 150 or value not in quote or url not in page_lookup:
            continue
        # The complete seller sentence, rather than a model's selected substring, controls attribution.
        page = page_lookup[url]
        # The provider may cite a whole paragraph. Locate the proposed value in
        # the intersection with its actual sentence, not an identical word elsewhere.
        for line in page["text"].splitlines():
            pos = line.find(quote)
            if pos < 0:
                continue
            for sentence in clauses({"text": line}):
                start = line.find(sentence)
                shared = line[max(pos, start) : min(pos + len(quote), start + len(sentence))]
                if value in shared and acceptable_context(sentence):
                    yield field, value, quote, url, sentence
                    break
            break


def extract_candidate(candidate, pages, checked_at, proposals=None, *, reasons=None):
    """Return a buyer-facing card only when each gate has an attributable fact."""
    date.fromisoformat(checked_at)
    site = host(candidate.get("website"))
    missing = reasons if reasons is not None else []
    if (
        not site
        or not candidate.get("id")
        or not candidate.get("name")
        or not host(candidate.get("sourceUrl"))
    ):
        missing.append("no_company_site")
        return None
    pages = [
        p
        for p in pages
        if isinstance(p, dict) and host(p.get("url")) == site and isinstance(p.get("text"), str)
    ]
    if not pages:
        missing.append("no_owned_pages")
        return None
    pages = [{**page, "text": seller_text(page, candidate)} for page in pages]
    owner = identity(candidate, pages)
    contacts = contact_facts(pages, site)

    facts = {}
    products = {}
    units = []
    sentences = [(page["url"], text) for page in pages for text in clauses(page) if acceptable_context(text)]
    for url, sentence in sentences:
        for item in named_products(sentence):
            products.setdefault(item.casefold(), Fact(item[0].upper() + item[1:], sentence, url))
    suggestions = list(verified_suggestions(proposals, pages))
    for field, value, _quote, url, sentence in suggestions:
        if field == "identity" and owner:
            legal = legal_name_pattern(candidate["name"])
            match = legal.search(sentence) if legal else None
            name_match = (
                match and organization(value) == organization(candidate["name"]) and value in match[0]
            )
            known_id = str(candidate.get("inn") or candidate.get("taxId") or "")
            id_match = (
                re.search(r"\bИНН\s*[:№]?\s*" + re.escape(known_id) + r"\b", sentence, re.IGNORECASE)
                if known_id and known_id in value
                else None
            )
            matched_quote = match[0] if (name_match and match) else (id_match[0] if id_match else None)
            if matched_quote and identity(candidate, [p for p in pages if p["url"] == url]):
                owner = Fact(owner.value, matched_quote, url, "model", True)
        if field == "email":
            match = EMAIL.fullmatch(value)
            if match and match[2].casefold() == site and ROLE.fullmatch(match[1]):
                contacts[field] = Fact(value.lower(), value, url, "model", True)
        if (
            field == "phone"
            and field in contacts
            and PHONE.fullmatch(value)
            and re.sub(r"\D", "", value)[-10:] == re.sub(r"\D", "", contacts[field].value)[-10:]
        ):
            contacts[field] = Fact(contacts[field].value, value, url, "model", True)
        if field != "products" or not category(value, sentence):
            continue
        owned = value.casefold() in {item.casefold() for item in named_products(sentence)}
        # The model can also locate a nominal construction. The product must be
        # the subject of "собственного производства", not merely mentioned nearby.
        own_brand = re.search(
            r"(?<!\w)" + re.escape(value) + r"\s+(?:нашего|собственного) производства\b",
            sentence,
            re.IGNORECASE,
        )
        if owned or own_brand:
            products[value.casefold()] = Fact(value[0].upper() + value[1:], sentence, url, "model", owned)
    if not products:
        missing.append("product_unverified")
    for url, sentence in sentences:
        for field in ("minimum", "delivery"):
            result = commercial(field, sentence, products)
            if result:
                value, threshold = result
                fact = Fact(value.rstrip("."), sentence, url)
                if threshold:
                    units.append((fact, threshold))
                else:
                    if field not in facts or delivery_rank(value) > delivery_rank(facts[field].value):
                        facts[field] = fact
    for field, value, _quote, url, sentence in suggestions:
        if field not in {"minimum", "delivery"}:
            continue
        independent = commercial(field, sentence, products)
        result = independent or proposed_commercial(field, value, sentence)
        if not result:
            continue
        statement, threshold = result
        # A model-selected number must be the threshold and its unit. Merely
        # selecting a different number or nearby word in the paragraph is insufficient.
        if threshold:
            selected_amounts = {
                (
                    unit_group(m["unit"]),
                    float(m["amount"].replace(" ", "").replace("\u00a0", "").replace(",", ".")),
                )
                for m in re.finditer(AMOUNT_UNIT, value, re.IGNORECASE)
            }
            if threshold not in selected_amounts:
                continue
            fact = Fact(statement.rstrip("."), sentence, url, "model", bool(independent))
            units.append((fact, threshold))
        elif DELIVERY.search(value) or CONCRETE.search(value) or proposed_commercial(field, value, sentence):
            fact = Fact(statement.rstrip("."), sentence, url, "model", bool(independent))
            earlier = facts.get(field)
            if earlier is None or delivery_rank(fact.value) >= delivery_rank(earlier.value):
                facts[field] = fact
    selected = minimum_choice(units)
    if selected:
        facts["minimum"] = selected
    if not facts:
        missing.append("conflicting_minimum" if units else "commercial_terms_missing")
    if not owner:
        missing.append("identity_unverified")
    if not contacts:
        missing.append("business_contact_missing")
    if not owner or not contacts or not products or not facts:
        return None

    # City describes the business address supplied by the exhibitor. It never becomes a delivery region.
    city = candidate.get("city")
    city_fact = None
    if isinstance(city, str) and city.strip():
        for page in pages:
            found = re.search(
                r"\b(?:г\.|город)\s*" + re.escape(city) + r"(?![\w-])", page["text"], re.IGNORECASE
            )
            if found:
                city_fact = Fact(city, found[0], page["url"])
                break
        if not city_fact and candidate.get("profileCheckedAt"):
            city_fact = Fact(city, city, candidate["sourceUrl"])
    groups = {}
    entries = []
    for product in products.values():
        group = category(product.value, product.quote)
        groups.setdefault(group, []).append(product.value)
        entries.append({"value": product.value, "category": group, **product.evidence(checked_at)})
    first = next(iter(products.values()))
    evidence = {
        k: v.evidence(checked_at)
        for k, v in {**facts, **contacts, "name": owner, "website": owner, "description": first}.items()
    }
    item_evidence = {**first.evidence(checked_at), "items": entries}
    evidence.update(
        {
            "products": item_evidence,
            "categories": {
                **first.evidence(checked_at),
                "items": [{**item, "value": item["category"]} for item in entries],
            },
        }
    )
    if city_fact:
        d = candidate.get("profileCheckedAt") if city_fact.url == candidate["sourceUrl"] else checked_at
        evidence["city"] = city_fact.evidence(d)
    source_urls = list(
        dict.fromkeys(
            [
                owner.url,
                *(x.url for x in contacts.values()),
                *(p.url for p in products.values()),
                *(p.url for p in facts.values()),
                *([city_fact.url] if city_fact else []),
            ]
        )
    )
    expo = candidate["sourceUrl"]
    return {
        "id": "auto-" + candidate["id"],
        "name": candidate["name"],
        "discoveryId": candidate["id"],
        "acquisition": "discovery",
        "catalogOrigin": "discovery",
        "discoverySourceUrl": expo,
        "sourceUrl": expo,
        "website": urlsplit(owner.url)._replace(path="/", query="", fragment="").geturl(),
        "city": city_fact.value if city_fact else None,
        "regions": [],
        "categories": list(groups),
        "products": [p.value for p in products.values()],
        "productsByCategory": groups,
        "description": first.quote,
        **{k: contacts[k].value if k in contacts else None for k in ("email", "phone")},
        **{k: facts[k].value if k in facts else None for k in ("minimum", "delivery")},
        "price": None,
        "priceNote": None,
        "documents": None,
        "documentLinks": [],
        "documentStatus": "not_found",
        "sourceStatus": "verified",
        "checkedAt": checked_at,
        "lastAttemptedAt": checked_at,
        "sourceError": None,
        "sources": [
            {"url": expo, "label": "Карточка участника выставки", "kind": "exhibition"},
            *[
                {"url": url, "label": "Сайт поставщика", "kind": "company"}
                for url in source_urls
                if url != expo
            ],
        ],
        "evidence": evidence,
    }
