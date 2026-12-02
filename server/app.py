"""Public read-only API for the supplier catalog and the static purchasing interface."""
import os
import re
import subprocess
import time
from datetime import UTC, datetime
from functools import lru_cache
from urllib.parse import urlsplit

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from .state import DOCS, counts, load, refresh_active, state_directory


def cors_origins():
    origins = []
    for value in os.environ.get("CATALOG_CORS_ORIGINS", "https://horcag.github.io").split(","):
        origin = value.strip()
        if not origin:
            continue
        parsed = urlsplit(origin)
        if (parsed.scheme not in {"https", "http"} or not parsed.hostname or parsed.path
                or parsed.query or parsed.fragment or parsed.username or parsed.password or "*" in origin):
            raise ValueError("CATALOG_CORS_ORIGINS must contain explicit HTTP origins")
        origins.append(origin)
    return origins


app = FastAPI(title="Каталог поставщиков", docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(GZipMiddleware, minimum_size=2048, compresslevel=4)
app.add_middleware(CORSMiddleware, allow_origins=cors_origins(), allow_methods=["GET", "HEAD"])


def file_revision(path):
    try:
        stat = path.stat()
        return stat.st_ino, stat.st_size, stat.st_mtime_ns
    except FileNotFoundError:
        return None


@lru_cache(maxsize=1)
def load_revision(directory, revision):
    return load(directory)


def current(directory):
    revision = file_revision(directory / "state.json")
    if revision is None:
        revision = tuple(file_revision(DOCS / "data" / f"{part}.json") for part in ("catalog", "discovery"))
    return load_revision(directory, revision)


def snapshot():
    directory = state_directory()
    try:
        state = current(directory)
        if state["attempts"] and state["attempts"][-1]["status"] == "running" and not refresh_active(directory):
            # A writer may have finished between the first read and the lock probe.
            state = current(directory)
            attempt = state["attempts"][-1]
            if attempt["status"] == "running" and not refresh_active(directory):
                attempt = {**attempt, "status": "interrupted", "reason": "Процесс обновления завершился до записи итога"}
                state = {**state, "attempts": [*state["attempts"][:-1], attempt]}
        return state
    except (ValueError, KeyError, TypeError, OSError):
        raise HTTPException(503, "Сохранённое состояние недоступно") from None


def available(state, part):
    if state[part] is None:
        raise HTTPException(503, "Снимок источников пока недоступен")
    return state[part]


def normalized(value):
    return " ".join(re.findall(r"[^\W_]+", value.casefold().replace("ё", "е")))


CHEESE_FORMS = {"сыр", "сыра", "сыру", "сыром", "сыре", "сыры", "сыров", "сырам", "сырами", "сырах"}


def contains_words(value, tokens):
    text = normalized(value)
    for token in tokens:
        if token in CHEESE_FORMS:
            if CHEESE_FORMS.isdisjoint(text.split()):
                return False
        elif token not in text:
            return False
    return True


def matches(item, query, category, city, region, product):
    categories = item.get("categories", [])
    regions = item.get("regions", [])
    if city and city != normalized(item.get("city") or ""):
        return False
    if region and all(region != normalized(name) for name in regions):
        return False
    products = item.get("products", [])
    if category:
        selected = next((name for name in categories if normalized(name) == category), None)
        if selected is None:
            return False
        default = products if len(categories) == 1 else []
        products = item.get("productsByCategory", {}).get(selected, default)
        fields = [selected]
    else:
        fields = [*categories, item.get("description") or "", *item.get("descriptionTerms", [])]
    if product and not any(contains_words(value, product) for value in products):
        return False
    if not query:
        return True
    fields.extend([item.get("name") or "", item.get("city") or "", item.get("originRegion") or "", *regions, *products])
    return contains_words(" ".join(fields), query)


@lru_cache(maxsize=1)
def timer_schedule(bucket):
    result = {"intervalHours": None, "nextAt": None, "active": None}
    if os.environ.get("CATALOG_SYSTEMD_TIMER") != "1":
        return result
    try:
        info = subprocess.run(
            ["systemctl", "--user", "show", "supplier-catalog-refresh.timer",
             "--property=ActiveState,NextElapseUSecRealtime,TimersCalendar", "--no-pager"],
            capture_output=True, text=True, timeout=1.5, check=True,
            env={**os.environ, "LC_ALL": "C", "TZ": "UTC", "SYSTEMD_COLORS": "0"},
        )
    except (subprocess.SubprocessError, OSError):
        return result
    fields = dict(line.split("=", 1) for line in info.stdout.splitlines() if "=" in line)
    result["active"] = fields.get("ActiveState") == "active"
    if result["active"]:
        calendar = fields.get("TimersCalendar", "")
        if re.search(r"OnCalendar=\*-\*-\* (?:00,06,12,18|00/6):00:00(?: UTC)? ", calendar):
            result["intervalHours"] = 6
        when = fields.get("NextElapseUSecRealtime", "")
        try:
            next_at = datetime.strptime(when, "%a %Y-%m-%d %H:%M:%S UTC").replace(tzinfo=UTC)
        except ValueError:
            pass
        else:
            result["nextAt"] = next_at.isoformat()
    return result


@app.get("/runtime-config.json")
def runtime_config():
    return {"apiBase": "./api"}


@app.get("/api/catalog")
def catalog():
    return JSONResponse(available(snapshot(), "catalog"))


@app.get("/api/discovery")
def discovery():
    return JSONResponse(available(snapshot(), "discovery"))


@app.get("/api/search")
def search(q: str = Query("", max_length=220), category: str = Query("", max_length=120),
           region: str = Query("", max_length=120), product: str = Query("", max_length=160),
           city: str = Query("", max_length=120)):
    data = available(snapshot(), "catalog")
    terms = normalized(q).split()
    filters = normalized(category), normalized(city), normalized(region), normalized(product).split()
    suppliers = [item for item in data["suppliers"] if matches(item, terms, *filters)]
    suppliers.sort(key=lambda item: item["name"].casefold())
    return {"updatedAt": data["updatedAt"], "suppliers": suppliers, "total": len(suppliers)}


@app.get("/api/discovery/search")
def search_discovery(q: str = Query("", max_length=220), category: str = Query("", max_length=120),
                     city: str = Query("", max_length=120), product: str = Query("", max_length=160),
                     level: str = Query("", pattern="^(|profile|index)$"), limit: int = Query(50, ge=1, le=200),
                     offset: int = Query(0, ge=0)):
    data = available(snapshot(), "discovery")
    terms = normalized(q).split()
    filters = normalized(category), normalized(city), "", normalized(product).split()
    items = [row for row in data["candidates"] if (not level or row.get("level", "profile") == level)
             and matches(row, terms, *filters)]
    return JSONResponse({"updatedAt": data["updatedAt"], "candidates": items[offset:offset + limit],
                         "total": len(items), "offset": offset, "limit": limit})


@app.get("/api/status")
def status():
    state = snapshot()
    attempt = state["attempts"][-1] if state["attempts"] else None
    return {
        "state": attempt["status"] if attempt else "seed",
        "counts": counts(state),
        "catalogUpdatedAt": (state["catalog"] or {}).get("updatedAt"),
        "discoveryUpdatedAt": (state["discovery"] or {}).get("updatedAt"),
        "lastAttempt": attempt,
        "lastSuccessfulAt": state["lastSuccessfulAt"],
        "recentAttempts": state["attempts"][-10:][::-1],
        "schedule": timer_schedule(int(time.monotonic() // 30)),
    }


@app.get("/healthz")
def health():
    state = snapshot()
    available(state, "catalog")
    return {"ready": True, "discoveryAvailable": state["discovery"] is not None,
            "refreshState": state["attempts"][-1]["status"] if state["attempts"] else "seed"}


app.mount("/", StaticFiles(directory=DOCS, html=True), name="site")
