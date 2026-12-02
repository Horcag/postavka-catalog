"""Run both reviewed source collectors, record each outcome, and publish last good data."""
import fcntl
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

from .state import DOCS, PARTS, ROOT, load, now, read_json, state_directory, validate, write_json

SCRIPTS = {"catalog": "collect.py", "discovery": "discover.py"}
TIMEOUT = 420
HISTORY_LIMIT = 120


def failure_reason(stderr, returncode):
    last = next((line.strip() for line in reversed(stderr.splitlines()) if line.strip()), "")
    if match := re.search(r"\bHTTP(?: Error)? (\d{3})\b", last):
        return f"Источник вернул HTTP {match[1]}"
    if "robots.txt" in last:
        return "Не удалось получить разрешение robots.txt для источника"
    if re.search(r"timed out|timeout", last, flags=re.I):
        return "Истекло время ожидания ответа источника"
    # Preserve public source diagnostics while keeping command traces and local paths in the journal.
    if last.startswith(("Сбор прерван:", "Обновление поиска прервано:")) and "/" not in last and "\\" not in last:
        return last[:240]
    return f"Сборщик завершился с кодом {returncode}. Подробности в журнале службы."


def run_stage(part, work, state):
    output = work / f"{part}.json"
    command = [sys.executable, str(ROOT / "scripts" / SCRIPTS[part]), "--output", str(output)]
    previous_stat = None
    if state[part] is not None:
        # collect uses its output as the baseline; discover takes a separate input.
        previous = output if part == "catalog" else work / "discovery-previous.json"
        write_json(previous, state[part])
        if part == "catalog":
            previous_stat = previous.stat()
        else:
            command.extend(["--previous", str(previous)])
    if part == "discovery":
        if state["catalog"] is None:
            raise ValueError("Нет проверенного каталога для сверки кандидатов")
        input_catalog = work / "catalog-input.json"
        write_json(input_catalog, state["catalog"])
        command.extend(["--catalog", str(input_catalog)])
    result = subprocess.run(command, cwd=ROOT, capture_output=True, text=True, timeout=TIMEOUT)
    if result.stderr:
        print(result.stderr.rstrip(), file=sys.stderr, flush=True)
    if result.returncode:
        raise ValueError(failure_reason(result.stderr, result.returncode))
    if previous_stat is not None:
        published = output.stat()
        if (published.st_ino, published.st_mtime_ns) == (previous_stat.st_ino, previous_stat.st_mtime_ns):
            raise ValueError("Сборщик не записал результат")
    return read_json(output)


def stage_result(part, data):
    quality = data.get("quality") or {}
    partial = quality.get("status") == "partial"
    result = {"status": "partial" if partial else "ok", "count": len(data[PARTS[part]]), "reason": None}
    if partial and part == "discovery":
        counts = {key: quality.get(key) for key in
                  ("profilesAttempted", "profilesVerified", "profilesFailed", "profilesDeferred")}
        if not all(type(count) is int and count >= 0 for count in counts.values()):
            raise ValueError("В результате частичного обновления отсутствуют счётчики проверок профилей")
        result.update(counts)
        details = [f"Проверено профилей: {counts['profilesVerified']} из {counts['profilesAttempted']}."]
        if counts["profilesFailed"]:
            details.append(f"Не удалось подтвердить: {counts['profilesFailed']}.")
        if counts["profilesDeferred"]:
            details.append(f"Отложено до следующей попытки: {counts['profilesDeferred']}.")
        result["reason"] = " ".join(details)
    elif partial:
        reasons = (("stale", "Сохранено прежних карточек"), ("missing", "Недоступных карточек"),
                   ("unverifiedDocuments", "Требуют проверки документы"),
                   ("unverifiedBusinessReferences", "Требуют проверки ссылки на справочники"))
        details = [f"{message}: {quality[key]}." for key, message in reasons if quality.get(key)]
        if warnings := quality.get("fieldWarnings"):
            details.append(f"Предупреждений об изменении условий: {len(warnings)}.")
        result["reason"] = " ".join(details) or "Часть данных источников требует проверки."
    return result


def perform(directory, seeds, runner):
    state = load(directory, seeds)
    attempts = state["attempts"]
    if attempts and attempts[-1]["status"] == "running":
        attempts[-1].update(status="interrupted", reason="Предыдущий процесс обновления был прерван")
    attempt = {"startedAt": now(), "finishedAt": None, "status": "running", "stages": {}, "reason": None}
    state["attempts"] = [*attempts[-(HISTORY_LIMIT - 1):], attempt]
    path = directory / "state.json"
    write_json(path, state)
    with tempfile.TemporaryDirectory(prefix="supplier-collect-") as scratch:
        for part in PARTS:
            try:
                fresh = validate(part, runner(part, Path(scratch), state))
                outcome = stage_result(part, fresh)
                state[part] = fresh
            except subprocess.TimeoutExpired:
                outcome = {"status": "failed", "reason": f"Превышено время сбора ({TIMEOUT} с)"}
            except (OSError, ValueError, UnicodeError) as error:
                print(f"{part}: {error}", file=sys.stderr, flush=True)
                # OSError can embed a local file path; publish only its type.
                reason = "Ошибка чтения результата сборщика" if isinstance(error, (OSError, json.JSONDecodeError)) else str(error)
                outcome = {"status": "failed", "reason": reason[:240]}
            attempt["stages"][part] = outcome
            write_json(path, state)
    statuses = {stage["status"] for stage in attempt["stages"].values()}
    final = "ok" if statuses == {"ok"} else "failed" if statuses == {"failed"} else "partial"
    attempt.update(status=final, finishedAt=now())
    if final == "ok":
        state["lastSuccessfulAt"] = attempt["finishedAt"]
    write_json(path, state)
    print(f"{attempt['finishedAt']} {final}", flush=True)
    return 0 if final == "ok" else 1


def refresh(directory=None, seeds=None, runner=run_stage):
    directory = directory or state_directory()
    directory.mkdir(mode=0o750, parents=True, exist_ok=True)
    with (directory / "refresh.lock").open("a+b") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print("Обновление уже выполняется", file=sys.stderr)
            return 75
        return perform(directory, seeds or DOCS / "data", runner)


if __name__ == "__main__":
    sys.exit(refresh())
