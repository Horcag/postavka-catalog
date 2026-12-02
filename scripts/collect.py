#!/usr/bin/env python3
"""Refresh the static catalog from the reviewed public HTML pages in sources.py."""

import argparse
import json
import os
import re
import sys
import tempfile
import time
from datetime import UTC, datetime
from html.parser import HTMLParser
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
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


def extract(rule, text):
    pattern, template = rule
    match = re.search(pattern, text, re.IGNORECASE)
    return template.format(*match.groups()) if match else None


def phone_number(page, text, source):
    candidates = [link[4:] for link in page.links if link.lower().startswith("tel:")]
    if source.phone_context:
        match = re.search(source.phone_context, text, re.IGNORECASE)
        candidates = [match[1]] if match else []
    for value in candidates:
        digits = re.sub(r"[()\s+-]", "", value)
        if re.fullmatch(r"[78][0-9]{10}", digits):
            return f"+7 ({digits[1:4]}) {digits[4:7]}-{digits[7:9]}-{digits[9:11]}"
    return None


def parse_supplier(source: Source, html: str, checked_at: str):
    page = Page()
    page.feed(html)
    page.close()
    text = page.text
    if not re.search(source.identity, text, re.IGNORECASE):
        raise SourceError(f"{source.id}: название компании не найдено")
    categories = [value for rule in source.categories if (value := extract(rule, text))]
    products = [item for item in source.products
                if re.search(rf"(?<!\w){re.escape(item)}(?!\w)", text, re.IGNORECASE)]
    regions = [value for rule in source.regions if (value := extract(rule, text))]
    city = extract(source.city, text)
    description = extract(source.description, text)
    if not all((city, categories, regions, description)):
        raise SourceError(f"{source.id}: проверьте адрес, ассортимент, описание и географию в источнике")

    # Only the role addresses selected in a reviewed profile can be published.
    email = re.search(rf"(?<![\w.+-])({source.inbox}@[A-Za-z0-9.-]+\.[A-Za-z]{{2,}})\b",
                      text, re.IGNORECASE)
    phone = phone_number(page, text, source)
    if not phone and not email:
        raise SourceError(f"{source.id}: не обнаружен деловой контакт")

    return {
        "id": source.id, "name": source.name, "categories": categories, "city": city,
        "regions": regions, "products": products, "description": description, "phone": phone,
        "email": email[1].lower() if email else None,
        "website": f"https://{urlsplit(source.url).netloc}/",
        "sources": [{"url": source.url, "label": source.label}],
        **{key: extract(source.terms[key], text) if key in source.terms else None
           for key in TERM_FIELDS},
        "checkedAt": checked_at,
    }


class FixedURL(HTTPRedirectHandler):
    # A moved source needs its new host, path and robots policy reviewed first.
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def download(url, *, robots=False):
    request = Request(url, headers={"User-Agent": AGENT, "Accept": "text/plain" if robots else "text/html"})
    limit = 512_000 if robots else 2_000_000
    try:
        response = build_opener(FixedURL).open(request, timeout=15)
    except HTTPError as error:
        if robots and error.code in {404, 410}:
            return ""
        raise SourceError(f"HTTP {error.code} при чтении {url}") from error
    with response:
        content_type = response.headers.get_content_type()
        allowed = {"text/plain"} if robots else {"text/html", "application/xhtml+xml"}
        if content_type not in allowed:
            raise SourceError(f"{url}: неожиданный тип {content_type}")
        body = response.read(limit + 1)
        if len(body) > limit:
            raise SourceError(f"{url}: превышен лимит скачивания {limit} байт")
        return body.decode(response.headers.get_content_charset() or "utf-8-sig")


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


def collect(sources=SOURCES):
    checked_at = datetime.now(UTC).date().isoformat()
    suppliers = []
    for source in sources:
        host = urlsplit(source.url).netloc
        policy = download(f"https://{host}/robots.txt", robots=True)
        time.sleep(robots_delay(policy, source.url))
        record = parse_supplier(source, download(source.url), checked_at)
        missing = [key for key in source.terms if record[key] is None]
        if missing:
            print(f"{source.id}: поля больше не подтверждены: {', '.join(missing)}", file=sys.stderr)
        suppliers.append(record)
        print(f"{source.name} | {source.url}", file=sys.stderr)
    return {"updatedAt": checked_at, "suppliers": suppliers}


def write_catalog(catalog, output):
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=output.parent,
                                     suffix=".tmp", delete=False) as handle:
        temp = Path(handle.name)
        try:
            json.dump(catalog, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
            handle.close()
            os.replace(temp, output)
        finally:
            temp.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT, help="Output JSON file")
    args = parser.parse_args()
    try:
        write_catalog(collect(), args.output)
    except (OSError, ValueError, URLError) as error:
        parser.exit(1, f"Сбор прерван: {error}\n")


if __name__ == "__main__":
    main()
