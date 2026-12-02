"""Atomic snapshot persistence for catalog and discovery datasets."""

from __future__ import annotations

import fcntl
import json
import os
import tempfile
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

from .config import default_state_dir

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
FRONTEND_DIST = ROOT / "frontend" / "dist"
PARTS: dict[str, str] = {"catalog": "suppliers", "discovery": "candidates"}


def state_directory() -> Path:
    configured = os.environ.get("CATALOG_STATE_DIR")
    return Path(configured) if configured else default_state_dir()


def now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def read_json(path: Path) -> Any:
    with path.open(encoding="utf-8") as file:
        return json.load(file)


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(mode=0o750, parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as file:
        temporary = Path(file.name)
        try:
            json.dump(value, file, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
            file.write("\n")
            file.flush()
            os.fsync(file.fileno())
            file.close()
            os.replace(temporary, path)
            descriptor = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
            try:
                os.fsync(descriptor)
            finally:
                os.close(descriptor)
        finally:
            temporary.unlink(missing_ok=True)


def validate(part: str, data: Any) -> dict[str, Any]:
    key = PARTS[part]
    if not isinstance(data, dict) or not isinstance(data.get(key), list):
        raise ValueError(f"В снимке отсутствует массив {key}")
    date.fromisoformat(str(data.get("updatedAt")))
    items = data[key]
    if part == "catalog" and not items:
        raise ValueError("Получен пустой каталог")
    ids: set[str] = set()
    for item in items:
        if not isinstance(item, dict):
            raise ValueError("Некорректная запись в снимке")
        ident = item.get("id")
        if not isinstance(ident, str) or not ident.strip() or ident in ids:
            raise ValueError("Пустой или повторяющийся идентификатор")
        ids.add(ident)
        if part == "catalog":
            name = item.get("name")
            if not isinstance(name, str) or not name.strip():
                raise ValueError("В карточке отсутствует name")
            city = item.get("city")
            unknown_city = item.get("acquisition") == "discovery" and city is None
            if not unknown_city and (not isinstance(city, str) or not city.strip()):
                raise ValueError("В карточке отсутствует city")
            for field_name in ("categories", "regions", "products"):
                strings = item.get(field_name)
                if not isinstance(strings, list) or not all(isinstance(s, str) for s in strings):
                    raise ValueError(f"Некорректное поле {field_name}")
    return data


def load(directory: Path, seeds: Path = DOCS / "data") -> dict[str, Any]:
    path = directory / "state.json"
    try:
        state = read_json(path)
    except FileNotFoundError:
        state: dict[str, Any] = {"version": 1, "attempts": [], "lastSuccessfulAt": None}
        for part in PARTS:
            try:
                state[part] = validate(part, read_json(seeds / f"{part}.json"))
            except FileNotFoundError:
                state[part] = None
        return state
    if (
        not isinstance(state, dict)
        or state.get("version") != 1
        or not isinstance(state.get("attempts"), list)
    ):
        raise ValueError("Неизвестный формат состояния")
    for part in PARTS:
        if state[part] is not None:
            validate(part, state[part])
    return state


def refresh_active(directory: Path) -> bool:
    try:
        with (directory / "refresh.lock").open("rb") as file:
            try:
                fcntl.flock(file, fcntl.LOCK_SH | fcntl.LOCK_NB)
            except BlockingIOError:
                return True
    except FileNotFoundError:
        pass
    return False


def counts(state: dict[str, Any]) -> dict[str, int | None]:
    suppliers: list[dict[str, Any]] = (state["catalog"] or {}).get("suppliers", [])
    promotion_records: dict[str, dict[str, Any]] = state.get("promotion", {})
    discovery = state.get("discovery")
    result: dict[str, int | None] = {
        "suppliers": len(suppliers),
        "promotionModelAttempts": sum(int(r.get("modelAttempts", 0)) for r in promotion_records.values()),
        "modelAssistedAdmissions": sum(
            int(r.get("modelAssistedAdmissions", 0)) for r in promotion_records.values()
        ),
        "automaticSuppliers": sum(row.get("acquisition") == "discovery" for row in suppliers),
        "promotionAttempts": sum(int(r.get("attempts", 0)) for r in promotion_records.values()),
        "candidates": len(discovery["candidates"]) if discovery is not None else None,
        "discoveryProfiles": (
            sum(item.get("level", "profile") == "profile" for item in discovery["candidates"])
            if discovery is not None
            else None
        ),
    }
    for field_name in ("categories", "regions", "products"):
        result[field_name] = len({str(value).casefold() for item in suppliers for value in item[field_name]})
    return result
