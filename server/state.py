"""The refresh writer atomically replaces one JSON snapshot; the HTTP process only reads."""
import fcntl
import json
import os
import tempfile
from datetime import UTC, date, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
PARTS = {"catalog": "suppliers", "discovery": "candidates"}


def state_directory():
    default = Path(os.environ.get("XDG_STATE_HOME", Path.home() / ".local/state")) / "supplier-catalog"
    return Path(os.environ.get("CATALOG_STATE_DIR", default))


def now():
    return datetime.now(UTC).isoformat(timespec="seconds")


def read_json(path):
    with path.open(encoding="utf-8") as file:
        return json.load(file)


def write_json(path, value):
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


def validate(part, data):
    key = PARTS[part]
    if not isinstance(data, dict) or not isinstance(data.get(key), list):
        raise ValueError(f"В снимке отсутствует массив {key}")
    date.fromisoformat(str(data.get("updatedAt")))
    items = data[key]
    if part == "catalog" and not items:
        raise ValueError("Получен пустой каталог")
    ids = set()
    for item in items:
        if not isinstance(item, dict):
            raise ValueError("Некорректная запись в снимке")
        ident = item.get("id")
        if not isinstance(ident, str) or not ident.strip() or ident in ids:
            raise ValueError("Пустой или повторяющийся идентификатор")
        ids.add(ident)
        if part == "catalog":
            for field in ("name", "city"):
                if not isinstance(item.get(field), str) or not item[field].strip():
                    raise ValueError(f"В карточке отсутствует {field}")
            for field in ("categories", "regions", "products"):
                strings = item.get(field)
                if not isinstance(strings, list) or not all(isinstance(s, str) for s in strings):
                    raise ValueError(f"Некорректное поле {field}")
    return data


def load(directory, seeds=DOCS / "data"):
    path = directory / "state.json"
    try:
        state = read_json(path)
    except FileNotFoundError:
        state = {"version": 1, "attempts": [], "lastSuccessfulAt": None}
        for part in PARTS:
            try:
                state[part] = validate(part, read_json(seeds / f"{part}.json"))
            except FileNotFoundError:
                state[part] = None
        return state
    if not isinstance(state, dict) or state.get("version") != 1 or not isinstance(state.get("attempts"), list):
        raise ValueError("Неизвестный формат состояния")
    for part in PARTS:
        if state[part] is not None:
            validate(part, state[part])
    return state


def refresh_active(directory):
    try:
        with (directory / "refresh.lock").open("rb") as file:
            try:
                fcntl.flock(file, fcntl.LOCK_SH | fcntl.LOCK_NB)
            except BlockingIOError:
                return True
    except FileNotFoundError:
        pass
    return False


def counts(state):
    suppliers = (state["catalog"] or {}).get("suppliers", [])
    result = {
        "suppliers": len(suppliers),
        "candidates": len(state["discovery"]["candidates"]) if state["discovery"] is not None else None,
        "discoveryProfiles": (
            sum(item.get("level", "profile") == "profile" for item in state["discovery"]["candidates"])
            if state["discovery"] is not None else None
        ),
    }
    for field in ("categories", "regions", "products"):
        result[field] = len({value.casefold() for item in suppliers for value in item[field]})
    return result
