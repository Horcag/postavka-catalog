#!/usr/bin/env python3
"""Find Russian food businesses in the latest public Prodexpo directory."""

import argparse
import json
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from urllib.error import URLError
from urllib.parse import urlsplit
from urllib.request import Request, build_opener

if __package__:
    from . import collect
    from . import discovery_prodexpo as expo
else:
    import collect
    import discovery_prodexpo as expo

DEFAULT_OUTPUT = collect.ROOT / "docs/data/discovery.json"
DEFAULT_LIMIT = 36
MAX_LIMIT = 100
LIST_BYTES = 8_000_000
# Leave the supervisor time for an in-flight robots delay, HTTP read and publication.
PROFILE_BUDGET_SECONDS = 300


def download_list(url):
    # The full directory is a single HTML table (~4.6 MB for 2026).
    request = Request(url, headers={"User-Agent": collect.AGENT, "Accept": "text/html"})
    with build_opener(collect.FixedURL).open(request, timeout=30) as response:
        if response.headers.get_content_type() != "text/html":
            raise collect.SourceError("Таблица выставки доступна в неизвестном формате")
        data = response.read(LIST_BYTES + 1)
        if len(data) > LIST_BYTES:
            raise collect.SourceError(f"Таблица выставки больше {LIST_BYTES} байт")
        return data.decode(response.headers.get_content_charset() or "utf-8-sig")


def public_reader():
    policy = collect.download(f"https://{expo.HOST}/robots.txt", robots=True)

    def read(url):
        time.sleep(collect.robots_delay(policy, url))
        return download_list(url) if url.endswith("/list") else collect.download(url)

    return read


def domain(url):
    return (urlsplit(url).hostname or "").removeprefix("www.") if url else ""


def already_known_site(website, domains):
    host = domain(website)
    if not host:
        return False
    return any(host == other or host.endswith("." + other) or other.endswith("." + host) for other in domains)


def known_exhibitor_cards(known):
    cards = set()
    for supplier in known:
        urls = [supplier.get("website"), *(source.get("url") for source in supplier.get("sources", []))]
        for value in filter(None, urls):
            url = urlsplit(value)
            if url.scheme in {"http", "https"} and url.netloc == expo.HOST:
                # The organiser uses a query parameter for individual stands at the same registration.
                cards.add(f"https://{expo.HOST}{url.path.rstrip('/')}")
    return cards


def next_offset(previous):
    if not previous or not previous.get("sources"):
        return 0
    source = previous["sources"][0]
    offset = source.get("offset", 0) + source.get("cardsAttempted", source.get("cardsChecked", 0))
    return offset if offset < source.get("eligibleCount", 0) else 0


def merge_discovery(old, new, known, invalid_profiles):
    """Keep earlier detail checks only for participants still in this edition's list."""
    source = new["sources"][0]
    previous = old["sources"][0] if old and old.get("sources") else {}
    same_edition = previous.get("url") == source["url"]
    prior = {row["id"]: row for row in old["candidates"]} if same_edition else {}
    domains = {domain(row.get("website")) for row in known} - {"", expo.HOST}
    exclusions = previous.get("excludedKnownSites", {}) if same_edition else {}
    excluded = {}
    merged = []
    for row in new["candidates"]:
        key = row["id"]
        old_row = prior.get(key, {})
        if (
            row["level"] == "index"
            and key not in invalid_profiles
            and old_row
            and expo.organization_key(row["name"]) == expo.organization_key(old_row["name"])
        ):
            if old_row.get("level") == "profile":
                # Never refresh a profile timestamp using an index-only observation.
                for field in ("profileCheckedAt", "city", "originRegion", "website", "productMentions"):
                    row[field] = old_row[field]
                row["descriptionTerms"] = old_row.get("descriptionTerms", [])
                row["level"] = "profile"
                if row.get("profileStatus") == "unavailable":
                    row["profileStatus"] = "stale"
            for field in ("profileStatus", "profileLastAttemptedAt"):
                if field in old_row:
                    row.setdefault(field, old_row[field])
            if row["level"] == "profile":
                row.setdefault("profileStatus", "verified")
                row.setdefault("profileLastAttemptedAt", row["profileCheckedAt"])
        site = row["website"] if row["level"] == "profile" else exclusions.get(key)
        if already_known_site(site, domains):
            excluded[key] = site
            continue
        row["products"] = list(dict.fromkeys([*row["productMentions"], *row["rubrics"]]))
        by_category = {category: [] for category in row["categories"]}
        for product in row["products"]:
            category = expo.CATEGORY.get(product) or expo.PRODUCT_CATEGORY.get(product)
            if category:
                by_category.setdefault(category, []).append(product)
        row["categories"] = list(by_category)
        row["productsByCategory"] = by_category
        row["url"] = row["website"] or row["sourceUrl"]
        merged.append(row)
    if not merged:
        raise collect.SourceError("После исключения известных компаний выборка пуста")
    source.update(
        {
            "knownSitesExcluded": len(excluded),
            "excludedKnownSites": excluded,
            "count": len(merged),
            "profileCount": sum(row["level"] == "profile" for row in merged),
        }
    )
    # A buyer opening the directory first sees the records with the most information.
    new["candidates"] = sorted(merged, key=lambda row: row["level"] == "index")
    return new


def discover(known, read=None, *, limit=DEFAULT_LIMIT, offset=None, checked_at=None, previous=None):
    if not 1 <= limit <= MAX_LIMIT or (offset is not None and offset < 0):
        raise ValueError(f"--limit должен быть от 1 до {MAX_LIMIT}, --offset от 0")
    deadline = time.monotonic() + PROFILE_BUDGET_SECONDS
    if read is None:
        read = public_reader()
    checked_at = checked_at or datetime.now(UTC).date().isoformat()
    year, edition = expo.latest_edition(read(expo.INDEX))
    listing = edition + "/list"
    entries = expo.parse_listing(read(listing), edition)
    ordered = expo.eligible_order(entries, known_exhibitor_cards(known))
    if offset is None:
        continuing = previous and previous.get("sources") and previous["sources"][0]["url"] == listing
        offset = next_offset(previous) if continuing else 0
        if offset >= len(ordered):
            offset = 0
    if not ordered or offset >= len(ordered):
        raise collect.SourceError(f"Для --offset {offset} доступно {len(ordered)} подходящих компаний")
    title = f"Продэкспо-{year}"
    candidates = []
    attempted = checked = 0
    invalid_profiles = set()
    for index, entry in enumerate(ordered):
        categories = list(dict.fromkeys(expo.CATEGORY[tag] for tag in entry.products))
        record = {
            "id": "prodexpo-" + entry.number,
            "name": entry.name,
            "category": categories[0],
            "categories": categories,
            "rubrics": list(entry.products),
            "city": None,
            "regions": [],
            "website": None,
            "originRegion": None,
            "productMentions": [],
            "descriptionTerms": [],
            "level": "index",
            "profileCheckedAt": None,
            "sourceId": "prodexpo",
            "sourceName": title,
            "sourceUrl": entry.card,
            "country": entry.country,
            "description": f"Участник выставки «{title}».",
            "checkedAt": checked_at,
        }
        if offset <= index < offset + limit and time.monotonic() < deadline:
            attempted += 1
            record["profileLastAttemptedAt"] = checked_at
            html = None
            try:
                html = read(entry.card)
                detail = expo.parse_card(html, entry)
            except collect.SOURCE_ERRORS as error:
                # Received an incompatible page: do not carry over fields for a possibly different identity.
                if html is not None:
                    invalid_profiles.add(record["id"])
                record["profileStatus"] = "unavailable"
                print(f"{record['id']}: {error}", file=sys.stderr)
            else:
                record.update(detail, level="profile", profileStatus="verified", profileCheckedAt=checked_at)
                checked += 1
        candidates.append(record)
    deferred = min(limit, len(ordered) - offset) - attempted
    quality = {
        "status": "partial" if checked < attempted or deferred else "complete",
        "profilesAttempted": attempted,
        "profilesVerified": checked,
        "profilesFailed": attempted - checked,
        "profilesDeferred": deferred,
    }
    source = {
        "id": "prodexpo",
        "name": title,
        "url": listing,
        "indexUrl": expo.INDEX,
        "robotsUrl": f"https://{expo.HOST}/robots.txt",
        "checkedAt": checked_at,
        "listingRows": len(entries),
        "russianRows": sum(row.country == "Россия" for row in entries),
        "eligibleCount": len(ordered),
        "limit": limit,
        "offset": offset,
        "cardsAttempted": attempted,
        "cardsChecked": checked,
    }
    return merge_discovery(
        previous,
        {"updatedAt": checked_at, "sources": [source], "quality": quality, "candidates": candidates},
        known,
        invalid_profiles,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument(
        "--catalog",
        type=Path,
        default=collect.DEFAULT_OUTPUT,
        help="Verified catalog used to exclude existing suppliers",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=DEFAULT_LIMIT,
        help=f"Maximum profile requests per refresh (1–{MAX_LIMIT})",
    )
    parser.add_argument(
        "--previous",
        type=Path,
        help="Last good snapshot to retain details and rotate the profile batch; defaults to existing output",
    )
    parser.add_argument("--offset", type=int, help="Override the starting index of the profile batch")
    args = parser.parse_args()
    try:
        with args.catalog.open(encoding="utf-8") as file:
            known = json.load(file)["suppliers"]
        previous_file = args.previous or args.output
        previous = None
        if previous_file.is_file() and previous_file.stat().st_size:
            previous = json.loads(previous_file.read_text(encoding="utf-8"))
            if not isinstance(previous, dict) or not isinstance(previous.get("candidates"), list):
                raise collect.SourceError("Предыдущий файл не содержит список найденных компаний")
        snapshot = discover(known, limit=args.limit, offset=args.offset, previous=previous)
        collect.write_catalog(snapshot, args.output)
        source = snapshot["sources"][0]
        print(
            f"{source['name']}: {source['count']} кандидатов, "
            f"{source['eligibleCount']} подходящих из {source['listingRows']} строк."
        )
    except (OSError, ValueError, KeyError, URLError) as error:
        parser.exit(1, f"Обновление поиска прервано: {error}\n")


if __name__ == "__main__":
    main()
