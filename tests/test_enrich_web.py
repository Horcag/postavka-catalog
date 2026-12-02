"""Pytest coverage for SSRF-safe public site crawling and BeautifulSoup extraction."""

from __future__ import annotations

import socket
from unittest.mock import patch

import pytest
from scripts import enrich_web as web


def test_only_same_company_https_pages_are_followed() -> None:
    assert web.public_url("http://www.mill.example", upgrade=True) == "https://www.mill.example/"
    assert web.public_url("https://mill.example/contacts", "mill.example") == "https://mill.example/contacts"
    for url in (
        "https://other.example/",
        "http://mill.example/",
        "https://mill.example:8000/",
        "https://sales@mill.example/",
        "https://mill.example/action?order=1",
        "https://127.0.0.1/",
    ):
        with pytest.raises(ValueError):
            web.public_url(url, "mill.example")


def test_dns_with_nonpublic_answer_is_refused_before_connect() -> None:
    answers = [
        (socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, 443)) for ip in ["93.184.216.34", "127.0.0.1"]
    ]
    with patch.object(socket, "getaddrinfo", return_value=answers), pytest.raises(ValueError):
        web.public_addresses("mill.example")


def test_visible_blocks_and_contact_links_are_preserved() -> None:
    html = (
        "<p>Поставляем <b>крупу</b> от 50 кг.</p>"
        "<div hidden><span>Чужой</span> прайс</div>"
        '<a href="mailto:sales@mill.example">Отдел продаж</a>'
        "<form><p>Имя клиента</p></form><script>цена 1 рубль</script>"
    )
    result = web.parse_visible_page("https://mill.example/", html)
    assert "Поставляем" in result["text"]
    assert "крупу" in result["text"]
    assert "50 кг." in result["text"]
    assert "Чужой" not in result["text"]
    assert "Имя клиента" not in result["text"]
    assert "1 рубль" not in result["text"]
    assert result["links"] == [{"url": "mailto:sales@mill.example", "label": "Отдел продаж"}]


def test_directory_robot_rules_checked_before_html_and_each_new_host() -> None:
    responses = {
        "https://www.mill.example/robots.txt": (301, "https://mill.example/robots.txt", ""),
        "https://mill.example/robots.txt": (200, None, "User-agent: *\nDisallow: /blocked"),
        "https://www.mill.example/": (301, "https://mill.example/", ""),
        "https://mill.example/": (200, None, "готово"),
    }

    def answer(url: str, robots: bool) -> tuple[int, str | None, str]:
        return responses[url]

    with patch.object(web, "request", side_effect=answer) as fetch, patch.object(web.time, "sleep"):
        reader = web.SiteReader("mill.example")
        assert reader.fetch("https://www.mill.example/") == ("https://mill.example/", "готово")
        with pytest.raises(ValueError):
            reader.fetch("https://mill.example/blocked")
        assert "https://mill.example/blocked" not in [call.args[0] for call in fetch.call_args_list]


def test_visits_a_bounded_set_of_site_owned_business_links() -> None:
    home = '<a href="/ship">Доставка</a><a href="/contact">Контакты</a><a href="/about">О компании</a>'
    extras = '<a href="/unrelated">Акция</a><a href="https://elsewhere.example/partners">Партнёры</a>'
    responses = {
        "/": home + extras,
        "/ship": "<p>Минимальный заказ 50 кг</p>",
        "/contact": '<a href="tel:+74990000000">Отдел продаж</a>',
        "/about": "Мельница",
    }

    def answer(url: str, robots: bool) -> tuple[int, str | None, str]:
        return 200, None, "" if robots else responses[web.urlsplit(url).path]

    with patch.object(web, "request", side_effect=answer), patch.object(web.time, "sleep"):
        pages = web.crawl_site({"website": "https://mill.example"})
    assert [web.urlsplit(p["url"]).path for p in pages] == ["/", "/ship", "/contact", "/about"]
