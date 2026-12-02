"""Run reviewed source collectors and candidate promotion with atomic state updates."""

from __future__ import annotations

import argparse
import fcntl
import json
import re
import subprocess
import sys
import tempfile
from collections.abc import Callable
from pathlib import Path
from typing import Any

from scripts import promote

from .state import DOCS, PARTS, ROOT, load, now, read_json, state_directory, validate, write_json

SCRIPTS: dict[str, str] = {"catalog": "collect.py", "discovery": "discover.py"}
TIMEOUT = 420
HISTORY_LIMIT = 120

StageRunner = Callable[[str, Path, dict[str, Any]], dict[str, Any]]
SiteProbe = Callable[[dict[str, Any], bool], dict[str, Any]]


def failure_reason(stderr: str, returncode: int) -> str:
    last = next((line.strip() for line in reversed(stderr.splitlines()) if line.strip()), "")
    if match := re.search(r"\bHTTP(?: Error)? (\d{3})\b", last):
        return f"Источник вернул HTTP {match[1]}"
    if "robots.txt" in last:
        return "Не удалось получить разрешение robots.txt для источника"
    if re.search(r"timed out|timeout", last, flags=re.I):
        return "Истекло время ожидания ответа источника"
    if (
        last.startswith(("Сбор прерван:", "Обновление поиска прервано:"))
        and "/" not in last
        and "\\" not in last
    ):
        return last[:240]
    return f"Сборщик завершился с кодом {returncode}. Подробности в журнале службы."


def run_stage(part: str, work: Path, state: dict[str, Any]) -> dict[str, Any]:
    output = work / f"{part}.json"
    command = [sys.executable, str(ROOT / "scripts" / SCRIPTS[part]), "--output", str(output)]
    previous_stat = None
    if state[part] is not None:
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
        write_json(input_catalog, promote.reviewed_catalog(state["catalog"]))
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
    data = read_json(output)
    if not isinstance(data, dict):
        raise ValueError("Сборщик вернул некорректный JSON")
    return data


def stage_result(part: str, data: dict[str, Any]) -> dict[str, Any]:
    quality = data.get("quality") or {}
    partial = quality.get("status") == "partial"
    result: dict[str, Any] = {
        "status": "partial" if partial else "ok",
        "count": len(data[PARTS[part]]),
        "reason": None,
    }
    if partial and part == "discovery":
        counts_map = {
            key: quality.get(key)
            for key in ("profilesAttempted", "profilesVerified", "profilesFailed", "profilesDeferred")
        }
        if not all(type(count) is int and count >= 0 for count in counts_map.values()):
            raise ValueError("В результате частичного обновления отсутствуют счётчики проверок профилей")
        result.update(counts_map)
        details = [
            f"Проверено профилей: {counts_map['profilesVerified']} из {counts_map['profilesAttempted']}."
        ]
        if counts_map["profilesFailed"]:
            details.append(f"Не удалось подтвердить: {counts_map['profilesFailed']}.")
        if counts_map["profilesDeferred"]:
            details.append(f"Отложено до следующей попытки: {counts_map['profilesDeferred']}.")
        result["reason"] = " ".join(details)
    elif partial:
        reasons = (
            ("stale", "Сохранено прежних карточек"),
            ("missing", "Недоступных карточек"),
            ("unverifiedDocuments", "Требуют проверки документы"),
            ("unverifiedBusinessReferences", "Требуют проверки ссылки на справочники"),
        )
        details = [f"{message}: {quality[key]}." for key, message in reasons if quality.get(key)]
        if warnings := quality.get("fieldWarnings"):
            details.append(f"Предупреждений об изменении условий: {len(warnings)}.")
        result["reason"] = " ".join(details) or "Часть данных источников требует проверки."
    return result


def perform(
    directory: Path,
    seeds: Path,
    runner: StageRunner,
    mode: str,
    preferred: str | None,
    probe: SiteProbe,
) -> int:
    state = load(directory, seeds)
    attempts: list[dict[str, Any]] = state["attempts"]
    if attempts and attempts[-1]["status"] == "running":
        attempts[-1].update(status="interrupted", reason="Предыдущий процесс обновления был прерван")
    attempt: dict[str, Any] = {
        "startedAt": now(),
        "finishedAt": None,
        "status": "running",
        "stages": {},
        "reason": None,
        "mode": mode,
    }
    state["attempts"] = [*attempts[-(HISTORY_LIMIT - 1) :], attempt]
    path = directory / "state.json"
    write_json(path, state)
    with tempfile.TemporaryDirectory(prefix="supplier-collect-") as scratch:
        for part in () if mode == "promotion" else PARTS:
            try:
                fresh = validate(part, runner(part, Path(scratch), state))
                outcome = stage_result(part, fresh)
                state[part] = promote.preserve_admitted(fresh, state[part]) if part == "catalog" else fresh
            except subprocess.TimeoutExpired:
                outcome = {"status": "failed", "reason": f"Превышено время сбора ({TIMEOUT} с)"}
            except (OSError, ValueError, UnicodeError) as error:
                print(f"{part}: {error}", file=sys.stderr, flush=True)
                reason = (
                    "Ошибка чтения результата сборщика"
                    if isinstance(error, (OSError, json.JSONDecodeError))
                    else str(error)
                )
                outcome = {"status": "failed", "reason": reason[:240]}
            attempt["stages"][part] = outcome
            write_json(path, state)

    def checkpoint(stage: dict[str, Any]) -> None:
        attempt["stages"]["promotion"] = stage
        write_json(path, state)

    if mode != "sources":
        try:
            stage = promote.run_batch(state, checkpoint, preferred=preferred, probe=probe)
        except ValueError as error:
            stage = {"status": "failed", "reason": str(error), "attempted": 0}
        checkpoint(stage)

    statuses = {stage["status"] for stage in attempt["stages"].values()} - {"skipped"}
    if not statuses:
        statuses = {"ok"}
    final = "ok" if statuses == {"ok"} else "failed" if statuses == {"failed"} else "partial"
    attempt.update(status=final, finishedAt=now())
    if mode != "promotion":
        state["lastSourceAttempt"] = attempt
    if "promotion" in attempt["stages"]:
        state["lastPromotionAttempt"] = attempt
    if final == "ok" and mode != "promotion":
        state["lastSuccessfulAt"] = attempt["finishedAt"]
    write_json(path, state)
    print(f"{attempt['finishedAt']} {final}", flush=True)
    return 0 if final == "ok" else 1


def refresh(
    directory: Path | None = None,
    seeds: Path | None = None,
    runner: StageRunner = run_stage,
    *,
    promotion_only: bool = False,
    sources_only: bool = False,
    preferred: str | None = None,
    probe: SiteProbe = promote.run_site,
) -> int:
    directory = directory or state_directory()
    directory.mkdir(mode=0o750, parents=True, exist_ok=True)
    with (directory / "refresh.lock").open("a+b") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print("Обновление уже выполняется", file=sys.stderr)
            return 75
        mode = "promotion" if promotion_only else "sources" if sources_only else "full"
        return perform(directory, seeds or DOCS / "data", runner, mode, preferred, probe)


def inspect_single_candidate(
    candidate_id: str,
    directory: Path | None = None,
    seeds: Path | None = None,
    probe: SiteProbe = promote.run_site,
) -> dict[str, Any]:
    """Run an on-demand verification of one Prodexpo candidate under the state lock."""
    directory = directory or state_directory()
    directory.mkdir(mode=0o750, parents=True, exist_ok=True)
    with (directory / "refresh.lock").open("a+b") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as err:
            raise RuntimeError("Фоновое обновление уже выполняется, попробуйте через минуту.") from err
        state = load(directory, seeds or DOCS / "data")
        if state.get("catalog") is None:
            raise ValueError("Нет рабочего каталога для добавления кандидатов")
        candidates = promote.participants(state)
        records: dict[str, dict[str, Any]] = state.setdefault("promotion", {})
        for key, record in records.items():
            if record.get("acceptedProfile"):
                candidates.setdefault(key, record["acceptedProfile"])
        if candidate_id not in candidates:
            raise KeyError("Указанный ID не найден в проверяемом реестре")
        candidate = candidates[candidate_id]
        record = records.setdefault(candidate_id, {})
        timestamp = now()
        renew = bool(record.get("acceptedProfile"))
        if not promote.verified_profile(candidate):
            record["queuedFromIndex"] = True
        record.update(
            lastAttemptedAt=timestamp,
            attempts=int(record.get("attempts", 0)) + 1,
            status="checking",
        )
        try:
            result = probe(candidate, renew)
            if result.get("status") not in {"accepted", "rejected", "error"}:
                raise ValueError("Неизвестный результат проверки")
            outcome = promote.apply_result(state, candidate, record, result, now())
        except subprocess.TimeoutExpired:
            outcome = promote.apply_result(
                state,
                candidate,
                record,
                {"status": "timeout", "reason": "Истекло время проверки сайта."},
                now(),
            )
        except (OSError, ValueError, TypeError, KeyError, RuntimeError) as error:
            print(f"{candidate_id}: {error}", file=sys.stderr, flush=True)
            outcome = promote.apply_result(
                state,
                candidate,
                record,
                {"status": "error", "reason": "Ошибка проверки сайта или профиля."},
                now(),
            )
        write_json(directory / "state.json", state)
        return outcome


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode_group = parser.add_mutually_exclusive_group()
    mode_group.add_argument(
        "--sources-only",
        action="store_true",
        help="Update catalog and directory without visiting candidate sites",
    )
    mode_group.add_argument(
        "--promotion-only",
        action="store_true",
        help="Run the same admission queue without refreshing the directory",
    )
    parser.add_argument(
        "--candidate",
        help="Prioritize one existing directory ID within the usual two-site limit",
    )
    args = parser.parse_args()
    if args.sources_only and args.candidate:
        parser.error("--candidate cannot be used with --sources-only")
    if args.candidate and not re.fullmatch(r"prodexpo-[0-9]+", args.candidate):
        parser.error("--candidate expects a Prodexpo participant ID")
    sys.exit(
        refresh(
            promotion_only=args.promotion_only,
            sources_only=args.sources_only,
            preferred=args.candidate,
        )
    )
