"""Read public pages linked by an exhibitor using BeautifulSoup and SSRF-safe public sockets."""

from __future__ import annotations

import codecs
import gzip
import http.client
import io
import ipaddress
import re
import socket
import ssl
import time
from collections.abc import Mapping
from typing import Any
from urllib.parse import quote, urljoin, urlsplit, urlunsplit

from bs4 import BeautifulSoup, Tag

from .collect import AGENT, SourceError, robots_delay

MAX_PAGES = 4
MAX_HTML = 1_500_000
TIMEOUT = 6
SSL = ssl.create_default_context()
HOSTNAME = re.compile(r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z][a-z0-9-]{1,62}")
SHARED_SITES = {
    "t.me",
    "telegram.me",
    "vk.com",
    "vk.ru",
    "ok.ru",
    "wa.me",
    "facebook.com",
    "instagram.com",
    "youtube.com",
    "yandex.ru",
    "ya.ru",
    "expocentr.ru",
    "taplink.cc",
}
IGNORE = {"script", "style", "noscript", "svg", "template", "iframe", "form"}


def public_url(value: object, family: str | None = None, *, upgrade: bool = False) -> str:
    if (
        not isinstance(value, str)
        or not value
        or len(value) > 1600
        or re.search(r"[\s\\\x00-\x1f\x7f]", value)
    ):
        raise SourceError("Некорректная ссылка компании")
    parts = urlsplit(value)
    if (
        not parts.hostname
        or parts.username is not None
        or parts.password is not None
        or parts.scheme not in ({"https", "http"} if upgrade else {"https"})
        or parts.port not in {None, 443}
        or parts.query
    ):
        raise SourceError("Требуется открытая страница на HTTPS-сайте компании")
    host = parts.hostname.encode("idna").decode("ascii").lower()
    if not HOSTNAME.fullmatch(host) or len(host) > 253:
        raise SourceError("Требуется доменное имя сайта компании")
    if family and host.removeprefix("www.") != family:
        raise SourceError("Ссылка ведёт на другой сайт")
    if any(host == site or host.endswith("." + site) for site in SHARED_SITES):
        raise SourceError("Общий каталог или социальная сеть вместо сайта компании")
    path = quote(parts.path or "/", safe="/%:;@-._~!$&'()*+,=")
    return urlunsplit(("https", host, path, "", ""))


def public_addresses(host: str) -> list[Any]:
    addresses = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    for entry in addresses:
        ip = ipaddress.ip_address(entry[4][0])
        if (
            not ip.is_global
            or ip.is_multicast
            or ip.is_reserved
            or (
                isinstance(ip, ipaddress.IPv6Address)
                and (
                    ip.ipv4_mapped or ip.sixtofour or ip.teredo or ip in ipaddress.ip_network("64:ff9b::/96")
                )
            )
        ):
            raise SourceError("Сайт не имеет однозначного публичного адреса")
    if not addresses:
        raise SourceError("Домен поставщика не разрешается")
    return addresses


class PublicConnection(http.client.HTTPSConnection):
    """Connect only to an address from the validated lookup; keep TLS hostname checks."""

    def connect(self) -> None:
        addresses = public_addresses(self.host)
        last_error: OSError | None = None
        for family, kind, proto, _, endpoint in addresses[:3]:
            raw = socket.socket(family, kind, proto)
            try:
                raw.settimeout(self.timeout)
                raw.connect(endpoint)
                self.sock = SSL.wrap_socket(raw, server_hostname=self.host)
                return
            except OSError as error:
                last_error = error
                raw.close()
        raise last_error or OSError("Не удалось установить соединение с сайтом поставщика")


def request(url: str, is_robots: bool) -> tuple[int, str | None, str]:
    parts = urlsplit(url)
    assert parts.hostname is not None
    connection = PublicConnection(parts.hostname, timeout=TIMEOUT, context=SSL)
    try:
        accept = "text/plain" if is_robots else "text/html,application/xhtml+xml"
        connection.request(
            "GET",
            parts.path or "/",
            headers={"User-Agent": AGENT, "Accept": accept, "Accept-Encoding": "identity"},
        )
        response = connection.getresponse()
        if response.status in {301, 302, 303, 307, 308}:
            return response.status, response.getheader("Location"), ""
        if is_robots and response.status in {404, 410}:
            return response.status, None, ""
        media = response.headers.get_content_type()
        if response.status != 200:
            raise SourceError(f"Сайт ответил HTTP {response.status}")
        if media not in ({"text/plain"} if is_robots else {"text/html", "application/xhtml+xml"}):
            raise SourceError("Неподдерживаемый тип страницы или robots.txt")
        limit = 512_000 if is_robots else MAX_HTML
        payload = response.read(limit + 1)
        if len(payload) > limit:
            raise SourceError("Страница превышает лимит размера")
        content_encoding = (response.getheader("Content-Encoding") or "identity").lower()
        if content_encoding == "gzip":
            with gzip.GzipFile(fileobj=io.BytesIO(payload)) as stream:
                payload = stream.read(limit + 1)
            if len(payload) > limit:
                raise SourceError("Распакованная страница превышает лимит размера")
        elif content_encoding != "identity":
            raise SourceError("Неподдерживаемое сжатие страницы")
        encoding = response.headers.get_content_charset()
        if not encoding:
            meta = re.search(rb"""charset\s*=\s*["']?([\w-]+)""", payload[:6000], re.IGNORECASE)
            encoding = meta[1].decode("ascii") if meta else "utf-8-sig"
        try:
            codecs.lookup(encoding)
            return response.status, None, payload.decode(encoding, errors="replace")
        except (ValueError, LookupError) as error:
            raise SourceError("Неизвестная кодировка сайта") from error
    finally:
        connection.close()


def parse_visible_page(url: str, html: str) -> dict[str, Any]:
    """Extract visible text lines and normalized links using BeautifulSoup + lxml."""
    soup = BeautifulSoup(html, "lxml")
    for hidden in soup.find_all(
        lambda tag: (
            isinstance(tag, Tag)
            and (tag.name in IGNORE or tag.has_attr("hidden") or tag.get("aria-hidden") == "true")
        )
    ):
        hidden.decompose()

    links: list[dict[str, str]] = []
    for anchor in soup.find_all("a", href=True):
        if len(links) >= 1500:
            break
        href = anchor.get("href")
        if not isinstance(href, str) or not href.strip():
            continue
        try:
            resolved = urljoin(url, href)
        except ValueError:
            continue
        label = " ".join(anchor.get_text(" ", strip=True).split())[:220]
        links.append({"url": resolved, "label": label})

    raw_text = soup.get_text("\n", strip=True)
    lines = [" ".join(line.split()) for line in raw_text.splitlines()]
    text = "\n".join(line for line in lines if line)[:100_000]
    return {"url": url, "text": text, "links": links}


class SiteReader:
    def __init__(self, family: str) -> None:
        self.family = family
        self.policies: dict[str, str] = {}

    def fetch(self, url: str, *, robots: bool = False) -> tuple[str, str]:
        for _ in range(4):
            url = public_url(url, self.family)
            host = urlsplit(url).hostname
            assert host is not None
            if not robots:
                if host not in self.policies:
                    _, self.policies[host] = self.fetch(f"https://{host}/robots.txt", robots=True)
                time.sleep(robots_delay(self.policies[host], url))
            status, location, content = request(url, robots)
            if status in {200, 404, 410}:
                return url, content
            if not location:
                raise SourceError("Сайт вернул неполное перенаправление")
            url = urljoin(url, location)
        raise SourceError("Слишком много перенаправлений")


LINK_GROUPS = (
    r"доставк|условия постав|оптов|сотрудничеств|wholesale|shipping|delivery",
    r"контакт|реквизит|contacts?|kontakty",
    r"о компани|производител|about|production",
)


def business_pages(home: Mapping[str, Any], family: str) -> list[str]:
    chosen: list[str] = []
    for group in LINK_GROUPS:
        for link in home["links"]:
            try:
                url = public_url(link["url"], family)
            except (SourceError, ValueError, UnicodeError):
                continue
            if not re.search(group, link["label"] + " " + urlsplit(url).path, re.IGNORECASE):
                continue
            if url != home["url"] and url not in chosen:
                chosen.append(url)
                break
    return chosen


def crawl_site(candidate: Mapping[str, Any]) -> list[dict[str, Any]]:
    seed = public_url(candidate.get("website"), upgrade=True)
    host = urlsplit(seed).hostname
    assert host is not None
    family = host.removeprefix("www.")
    reader = SiteReader(family)

    def visit(url: str) -> dict[str, Any]:
        actual, body = reader.fetch(url)
        return parse_visible_page(actual, body)

    home = visit(seed)
    pages = [home]
    seen = {home["url"]}
    for url in business_pages(home, family)[: MAX_PAGES - 1]:
        try:
            page = visit(url)
        except (OSError, ValueError, UnicodeError, http.client.HTTPException):
            continue
        if page["url"] not in seen:
            pages.append(page)
            seen.add(page["url"])
    return pages
