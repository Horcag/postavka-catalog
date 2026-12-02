#!/usr/bin/env python3
"""Refresh the static catalog from the reviewed public HTML pages in sources.py."""

import argparse
import hashlib
import json
import os
import re
import sys
import tempfile
import time
from datetime import UTC, datetime
from html.parser import HTMLParser
from http.client import HTTPException
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urljoin, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener
from urllib.robotparser import RobotFileParser

if __package__:
    from .sources import SOURCES, Source
else:
    from sources import SOURCES, Source

ROOT = Path(__file__).resolve().parents[1]
AGENT = "SupplierCatalog/1.0"
DEFAULT_OUTPUT = ROOT / "docs/data/catalog.json"
TERM_FIELDS = ("minimum", "price", "priceNote", "delivery", "documents")


class SourceError(ValueError):
    """The source could not be collected reliably."""


class Page(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []
        self.links = []
        self.ignored = []

    def handle_starttag(self, tag, attrs):
        if tag in {"script", "style", "noscript", "template", "svg"}:
            self.ignored.append(tag)
        if not self.ignored and tag == "a":
            href = dict(attrs).get("href")
            if href:
                self.links.append(href.strip())

    def handle_endtag(self, tag):
        if self.ignored and self.ignored[-1] == tag:
            self.ignored.pop()

    def handle_data(self, data):
        if not self.ignored:
            self.parts.append(data)

    @property
    def text(self):
        return " ".join(" ".join(self.parts).split())


def find_rule(rule, text):
    pattern, template = rule
    match = re.search(pattern, text, re.IGNORECASE)
    if not match:
        return None, None
    return template.format(*match.groups()), match


def extract(rule, text):
    return find_rule(rule, text)[0]


def phone_number(page, text, source):
    candidates = [link[4:] for link in page.links if link.lower().startswith("tel:")]
    if source.phone_context:
        match = re.search(source.phone_context, text, re.IGNORECASE)
        candidates = [match[1]] if match else []
    for value in candidates:
        digits = re.sub(r"[()\s+-]", "", value)
        if re.fullmatch(r"[78][0-9]{10}", digits):
            # Prefer the spelling visible on the page over the tel: attribute.
            formatted = r"[ ()+-]*".join(digits)
            visible = re.search(r"\+?" + formatted, text)
            return (
                f"+7 ({digits[1:4]}) {digits[4:7]}-{digits[7:9]}-{digits[9:11]}",
                visible[0] if visible else "tel:" + value,
            )
    return None, None


def evidence_entry(url, checked_at, quote):
    return {"url": url, "quote": quote, "checkedAt": checked_at, "method": "rule"}


def rule_evidence(match, url, checked_at):
    # Long product cards place the SKU before paragraphs of descriptive copy
    # and the unit price at the end. Preserve two verbatim fragments separately.
    if len(match[0]) > 200:
        prefix = match[0][:45].rsplit(" ", 1)[0]
        suffix = match[0][-80:]
        if match.lastindex and match.end() - match.start(match.lastindex) < 80:
            suffix = match.string[match.start(match.lastindex) : match.end()]
        return {**evidence_entry(url, checked_at, suffix), "additionalQuotes": [prefix]}
    return evidence_entry(url, checked_at, match[0])


def parse_supplier(source: Source, html: str, checked_at: str):
    page = Page()
    page.feed(html)
    page.close()
    text = page.text
    identity = re.search(source.identity, text, re.IGNORECASE)
    if not identity:
        raise SourceError(f"{source.id}: название компании не найдено")
    url = source.url
    evidence = {"name": evidence_entry(url, checked_at, identity[0])}

    def scalar(key, rule):
        value, match = find_rule(rule, text)
        if match:
            evidence[key] = rule_evidence(match, url, checked_at)
        return value

    def labels(key, rules):
        found = [find_rule(rule, text) for rule in rules]
        items = [{"value": value, "quote": match[0]} for value, match in found if match]
        if items:
            evidence[key] = {**evidence_entry(url, checked_at, items[0]["quote"]), "items": items}
        return [item["value"] for item in items]

    city = scalar("city", source.city)
    categories = labels("categories", source.categories)
    regions = labels("regions", source.regions)
    description = scalar("description", source.description)
    if not all((city, categories, regions, description)):
        raise SourceError(f"{source.id}: проверьте адрес, ассортимент, описание и географию в источнике")
    product_rules = [
        (rf"(?<!\w){re.escape(item)}(?!\w)", item)
        for category in categories
        for item in source.products_by_category.get(category, ())
    ]
    products = labels("products", product_rules)
    grouped = {
        category: [p for p in source.products_by_category.get(category, ()) if p in products]
        for category in categories
    }
    if products:
        for item in evidence["products"]["items"]:
            item["category"] = next(cat for cat, entries in grouped.items() if item["value"] in entries)

    email = re.search(rf"(?<![\w.+-])({source.inbox}@[A-Za-z0-9.-]+\.[A-Za-z]{{2,}})\b", text, re.IGNORECASE)
    phone, phone_quote = phone_number(page, text, source)
    if not phone and not email:
        raise SourceError(f"{source.id}: не обнаружен деловой контакт")
    if phone:
        evidence["phone"] = evidence_entry(url, checked_at, phone_quote)
    if email:
        evidence["email"] = evidence_entry(url, checked_at, email[1])
    site = f"https://{urlsplit(url).netloc}/"
    # The title identifies the site at the URL that actually answered.
    evidence["website"] = evidence_entry(url, checked_at, identity[0])
    terms = {key: scalar(key, source.terms[key]) if key in source.terms else None for key in TERM_FIELDS}
    return {
        "id": source.id,
        "name": source.name,
        "categories": categories,
        "city": city,
        "regions": regions,
        "products": products,
        "productsByCategory": grouped,
        "description": description,
        "phone": phone,
        "email": email[1].lower() if email else None,
        "website": site,
        "sources": [{"url": url, "label": source.label}],
        **terms,
        "evidence": evidence,
        "documentLinks": [],
        "documentStatus": "not_found",
        "sourceStatus": "verified",
        "lastAttemptedAt": checked_at,
        "sourceError": None,
        "checkedAt": checked_at,
        "collectionMethod": "rule",
    }


class FixedURL(HTTPRedirectHandler):
    # A moved source needs its new host, path and robots policy reviewed first.
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def download(url, *, robots=False, pdf=False):
    accept = "application/pdf" if pdf else "text/plain" if robots else "text/html"
    request = Request(url, headers={"User-Agent": AGENT, "Accept": accept})
    limit = 512_000 if robots else 2_000_000
    try:
        response = build_opener(FixedURL).open(request, timeout=15)
    except HTTPError as error:
        if robots and error.code in {404, 410}:
            return ""
        raise SourceError(f"HTTP {error.code} при чтении {url}") from error
    with response:
        content_type = response.headers.get_content_type()
        allowed = {accept} if pdf or robots else {"text/html", "application/xhtml+xml"}
        if content_type not in allowed:
            raise SourceError(f"{url}: неожиданный тип {content_type}")
        body = response.read(limit + 1)
        if len(body) > limit:
            raise SourceError(f"{url}: превышен лимит скачивания {limit} байт")
        if pdf:
            return body
        try:
            return body.decode(response.headers.get_content_charset() or "utf-8-sig")
        except LookupError as error:
            raise SourceError(f"{url}: неизвестная кодировка страницы") from error


def robots_delay(content, url):
    """Check policy for the fixed, ASCII seed URL. Refuse on a matching wildcard
    prohibition even on Python releases with prefix-only robotparser support.
    """
    parsed = urlsplit(url)
    target = parsed.path + ("?" + parsed.query if parsed.query else "")
    policy = RobotFileParser()
    lines = content.splitlines()
    policy.parse(lines)
    if not policy.can_fetch(AGENT, url):
        raise SourceError(f"robots.txt запрещает {url}")

    # A conservative extra pass handles * and $ on older Python. Treat a
    # matching prohibition as binding even if another group has an exception.
    pause = 1.0
    for line in lines:
        directive, _, value = line.partition("#")[0].partition(":")
        value = value.strip()
        directive = directive.strip().lower()
        if directive == "disallow" and ("*" in value or "$" in value):
            expression = re.escape(value.rstrip("$")).replace(r"\*", ".*")
            if re.match(expression + ("$" if value.endswith("$") else ""), target):
                raise SourceError(f"robots.txt запрещает {url}")
        if directive == "crawl-delay" and re.fullmatch(r"\d+(?:\.\d+)?", value):
            pause = max(pause, float(value))
    rate = policy.request_rate(AGENT)
    if rate and rate.requests:
        pause = max(pause, rate.seconds / rate.requests)
    if pause > 60:
        raise SourceError(f"{url}: для адресного сбора требуется пауза более минуты")
    return pause


def fetch_checked(url, policy, *, pdf=False):
    time.sleep(robots_delay(policy, url))
    return download(url, pdf=True) if pdf else download(url)


def has_link(html, base, expected):
    page = Page()
    page.feed(html)
    page.close()
    return any(urljoin(base, item) == expected for item in page.links)


def verify_document(spec, source, primary_html, policy, record):
    if any(urlsplit(url).netloc != urlsplit(source.url).netloc for url in (spec.index, spec.url)):
        raise SourceError("Для документа на другом домене требуется отдельная проверка источника")
    if not has_link(primary_html, source.url, spec.index):
        raise SourceError("Страница документов больше не указана в источнике")
    index_html = fetch_checked(spec.index, policy)
    if not has_link(index_html, spec.index, spec.url):
        raise SourceError("Ссылка на образец исчезла со страницы поставщика")
    data = fetch_checked(spec.url, policy, pdf=True)
    if not data.startswith(b"%PDF-") or hashlib.sha256(data).hexdigest() != spec.sha256:
        raise SourceError("Содержимое образца изменилось, требуется повторная проверка")
    record["sources"].append({"url": spec.index, "label": "Документы поставщика"})
    record["documentLinks"] = [{"url": spec.url, "label": spec.label + " (PDF)"}]
    record["documentStatus"] = "published"
    record["evidence"]["documentLinks"] = evidence_entry(spec.url, record["checkedAt"], spec.quote)


def verify_business_reference(source, primary_html, record):
    spec = source.business_reference
    supplier = Page()
    supplier.feed(primary_html)
    supplier.close()
    origin = re.search(spec.supplier_proof, supplier.text, re.IGNORECASE)
    if not origin or (spec.kind == "map" and spec.url not in supplier.links):
        raise SourceError("Сайт поставщика больше не подтверждает привязку справочника")

    host = urlsplit(spec.url).netloc
    policy = download(f"https://{host}/robots.txt", robots=True)
    other = Page()
    other.feed(fetch_checked(spec.url, policy))
    other.close()
    external = re.search(spec.counterpart_proof, other.text, re.IGNORECASE)
    if not external or (spec.kind == "map" and urlsplit(source.url).netloc not in other.text):
        raise SourceError("Карточка справочника больше не совпадает с данными поставщика")

    checked = record["checkedAt"]
    record["reputationLinks"] = [
        {"kind": spec.kind, "url": spec.url, "label": spec.label, "source": source.url, "checkedAt": checked}
    ]
    record["evidence"]["reputationLinks"] = {
        **evidence_entry(source.url, checked, origin[0]),
        "counterpart": evidence_entry(spec.url, checked, external[0]),
    }


SOURCE_ERRORS = (OSError, ValueError, HTTPException)


def fetch_supplier(source):
    host = urlsplit(source.url).netloc
    policy = download(f"https://{host}/robots.txt", robots=True)
    html = fetch_checked(source.url, policy)
    received_at = datetime.now(UTC)
    checked_at = received_at.date().isoformat()
    record = parse_supplier(source, html, checked_at)
    record["checkedAtTime"] = received_at.isoformat(timespec="seconds")
    if source.price_list:
        if __package__:
            from .price_list import apply_price_list, read_price_list
        else:
            from price_list import apply_price_list, read_price_list
        index_url, pdf_url = source.price_list
        if not has_link(html, source.url, index_url.rstrip("/")) and not has_link(
            html, source.url, index_url
        ):
            raise SourceError("FreshFood: исчезла ссылка на страницу прайса")
        index_html = fetch_checked(index_url, policy)
        if not has_link(index_html, index_url, pdf_url):
            raise SourceError("FreshFood: исчезла ссылка на PDF поставщика")
        index_page = Page()
        index_page.feed(index_html)
        index_page.close()
        result = read_price_list(
            fetch_checked(pdf_url, policy, pdf=True), pdf_url, index_page.text, checked_at
        )
        apply_price_list(record, result, pdf_url, index_url)
    if source.document:
        try:
            verify_document(source.document, source, html, policy, record)
        except SOURCE_ERRORS as error:
            record["documentStatus"] = "unverified"
            record["documentError"] = str(error)
    if source.business_reference:
        try:
            verify_business_reference(source, html, record)
        except SOURCE_ERRORS as error:
            record["businessReferenceError"] = str(error)
    return record


def field_warnings(current, previous):
    if not previous:
        return []
    lost = {item["field"]: item["lastSeenAt"] for item in previous.get("fieldWarnings", [])}
    for key in (*TERM_FIELDS, "phone", "email"):
        if current.get(key) or (key == "priceNote" and current.get("price")):
            lost.pop(key, None)
        elif previous.get(key):
            lost[key] = previous.get("evidence", {}).get(key, {}).get("checkedAt", previous["checkedAt"])
    return [{"field": key, "lastSeenAt": last_seen} for key, last_seen in lost.items()]


def collect(sources=SOURCES, previous=None):
    previous = {row["id"]: row for row in (previous or {}).get("suppliers", [])}
    suppliers = []
    failures = []
    verified = 0
    for source in sources:
        old = previous.get(source.id)
        if old and source.url not in {item["url"] for item in old["sources"]}:
            old = None
        started = datetime.now(UTC)
        attempt = {
            "lastAttemptedAt": started.date().isoformat(),
            "lastAttemptedAtTime": started.isoformat(timespec="seconds"),
        }
        try:
            record = fetch_supplier(source)
        except SOURCE_ERRORS as error:
            reason = str(error) or type(error).__name__
            failures.append({"id": source.id, "url": source.url, "error": reason, **attempt})
            print(f"{source.name} | ошибка: {reason}", file=sys.stderr)
            if old:
                suppliers.append(
                    {
                        "collectionMethod": "rule",
                        **old,
                        **attempt,
                        "sourceStatus": "stale",
                        "sourceError": reason,
                    }
                )
            continue
        record.update(attempt)
        warnings = field_warnings(record, old)
        if warnings:
            record["fieldWarnings"] = warnings
            print(
                f"{source.id}: потеря подтверждения: {', '.join(item['field'] for item in warnings)}",
                file=sys.stderr,
            )
        suppliers.append(record)
        verified += 1
        print(f"{source.name} | {source.url}", file=sys.stderr)
    if not verified:
        raise SourceError("Все источники недоступны. Предыдущий каталог сохранён.")
    doc_errors = sum(row.get("documentStatus") == "unverified" for row in suppliers)
    reference_errors = sum(bool(row.get("businessReferenceError")) for row in suppliers)
    warnings = [
        {"id": row["id"], **warning}
        for row in suppliers
        for warning in row.get("fieldWarnings", [])
        if isinstance(warning, dict)
    ]
    quality = {
        "status": "partial" if failures or doc_errors or reference_errors or warnings else "complete",
        "fieldWarnings": warnings,
        "expected": len(sources),
        "verified": verified,
        "stale": sum(row["sourceStatus"] == "stale" for row in suppliers),
        "missing": len(sources) - len(suppliers),
        "withMinimum": sum(bool(row.get("minimum")) for row in suppliers),
        "withDocumentTerms": sum(bool(row.get("documents")) for row in suppliers),
        "withUnitPrice": sum(bool(row.get("price")) for row in suppliers),
        "priceLists": sum(bool(row.get("priceListUrl")) for row in suppliers),
        "offers": sum(len(row.get("offers", [])) for row in suppliers),
        "withPublicDocument": sum(bool(row.get("documentLinks")) for row in suppliers),
        "withBusinessReference": sum(bool(row.get("reputationLinks")) for row in suppliers),
        "unverifiedBusinessReferences": reference_errors,
        "unverifiedDocuments": doc_errors,
        "failures": failures,
    }
    return {"updatedAt": datetime.now(UTC).date().isoformat(), "quality": quality, "suppliers": suppliers}


def write_catalog(catalog, output):
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        mode="w", encoding="utf-8", dir=output.parent, suffix=".tmp", delete=False
    ) as handle:
        temp = Path(handle.name)
        try:
            json.dump(catalog, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
            handle.flush()
            os.fchmod(handle.fileno(), 0o644)
            handle.close()
            os.replace(temp, output)
        finally:
            temp.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT, help="Output JSON file")
    args = parser.parse_args()
    try:
        previous = None
        if args.output.is_file() and args.output.stat().st_size:
            previous = json.loads(args.output.read_text(encoding="utf-8"))
            if not isinstance(previous, dict) or not isinstance(previous.get("suppliers"), list):
                raise SourceError("Предыдущий файл не содержит каталог поставщиков")
        write_catalog(collect(previous=previous), args.output)
    except (OSError, ValueError, URLError) as error:
        parser.exit(1, f"Сбор прерван: {error}\n")


if __name__ == "__main__":
    main()
