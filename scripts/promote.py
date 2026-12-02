"""Bounded admission of directory participants into the procurement catalog."""

import json
import re
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import urlsplit

from scripts import discover
from scripts import discovery_prodexpo as expo
from server.state import ROOT, now, validate

BATCH_SIZE = 2
SITE_TIMEOUT = 80
RECHECK_DAYS = 7
REJECTION_DAYS = 14


def source_card(candidate):
    ident = re.fullmatch(r"prodexpo-([0-9]+)", candidate.get("id", ""))
    if not ident or candidate.get("sourceId") != "prodexpo":
        return None
    url = candidate.get("sourceUrl") or ""
    if not re.fullmatch(rf"https://{re.escape(expo.HOST)}{expo.EDITION_PATH}/exhibitors/{ident[1]}", url):
        return None
    return url


def verified_profile(row):
    return (
        source_card(row)
        and row.get("level") == "profile"
        and row.get("profileCheckedAt")
        and row.get("profileStatus", "verified") == "verified"
        and row.get("website")
    )


def read_profile(candidate, day):
    url = source_card(candidate)
    if not url:
        raise ValueError("Карточка участника не связана с реестром выставки")
    entry = expo.Entry(
        candidate["id"].split("-")[1],
        candidate["name"],
        url,
        candidate["country"],
        tuple(candidate["rubrics"]),
    )
    detail = expo.parse_card(discover.public_reader()(url), entry)
    row = {
        **candidate,
        **detail,
        "level": "profile",
        "profileStatus": "verified",
        "profileCheckedAt": day,
        "profileLastAttemptedAt": day,
        "url": detail["website"] or url,
    }
    products = list(dict.fromkeys([*detail["productMentions"], *row["rubrics"]]))
    by_category = {category: [] for category in row["categories"]}
    for product in products:
        group = expo.CATEGORY.get(product) or expo.PRODUCT_CATEGORY.get(product)
        if group:
            by_category.setdefault(group, []).append(product)
    row.update(products=products, categories=list(by_category), productsByCategory=by_category)
    return row


REJECTION_REASONS = {
    "no_company_site": "нет подтверждённого сайта компании",
    "no_owned_pages": "нет проверенных страниц компании",
    "identity_unverified": "на сайте не подтверждено название организации",
    "business_contact_missing": "нет подтверждённого делового контакта",
    "product_unverified": "не подтверждены конкретные продукты",
    "commercial_terms_missing": "нет применимых закупочных условий",
    "conflicting_minimum": "на сайте указаны противоречивые минимальные партии",
}


def source_failure(error):
    print(str(error), file=sys.stderr)
    if isinstance(error, discover.collect.SourceError):
        return str(error)[:200]
    if isinstance(error, TimeoutError):
        return "Истекло время ожидания ответа источника."
    return f"Не удалось прочитать материалы источника ({type(error).__name__})."


def model_review(pages):
    # The source extractor remains usable when the optional agent dependency is missing.
    try:
        from scripts import enrich_llm
    except ImportError:
        return {
            "provider": "luna-langgraph",
            "status": "unavailable",
            "reason": "agent_unavailable",
            "attempted": False,
            "attempts": 0,
            "proposals": [],
        }
    if getattr(enrich_llm, "AGENT_PROVIDER", None) != "luna-langgraph":
        return {
            "provider": "luna-langgraph",
            "status": "unavailable",
            "reason": "agent_unavailable",
            "attempted": False,
            "attempts": 0,
            "proposals": [],
        }
    return enrich_llm.enrich(enrich_llm.page_fragments(pages))


def used_fields(row):
    evidence = row.get("evidence", {})
    fields = [
        key
        for key in ("name", "identity", "email", "phone", "minimum", "delivery")
        if evidence.get(key, {}).get("method") == "model"
    ]
    products = evidence.get("products", {})
    if any(item.get("method") == "model" for item in products.get("items", [])):
        fields.append("products")
    return fields


def admission_gates(reasons: list[str], *, has_site: bool) -> list[dict[str, Any]]:
    """Build a human-readable checklist of the five catalog admission gates."""
    bad = set(reasons)
    return [
        {
            "key": "website",
            "label": "Подтверждённый HTTPS-сайт компании",
            "passed": has_site and "no_company_site" not in bad and "no_owned_pages" not in bad,
            "detail": (
                "Открыт и прочитан собственный сайт компании"
                if (has_site and "no_company_site" not in bad and "no_owned_pages" not in bad)
                else "В карточке выставки нет доступного собственного сайта компании"
            ),
        },
        {
            "key": "identity",
            "label": "Юрлицо / название подтверждено на сайте",
            "passed": has_site and "identity_unverified" not in bad,
            "detail": (
                "Название организации совпадает с карточкой выставки"
                if (has_site and "identity_unverified" not in bad)
                else "На проверенных страницах не найдено подтверждение названия организации"
            ),
        },
        {
            "key": "products",
            "label": "Конкретный пищевой продукт",
            "passed": has_site and "product_unverified" not in bad,
            "detail": (
                "Подтверждены конкретные продовольственные позиции"
                if (has_site and "product_unverified" not in bad)
                else "Не удалось подтвердить пищевой товар от имени поставщика (общие слова или непищевой ассортимент)"
            ),
        },
        {
            "key": "contact",
            "label": "Деловой контакт (телефон / email)",
            "passed": has_site and "business_contact_missing" not in bad,
            "detail": (
                "Найден рабочий телефон или корпоративная почта"
                if (has_site and "business_contact_missing" not in bad)
                else "На страницах не найден подтверждённый рабочий контакт отдела продаж"
            ),
        },
        {
            "key": "terms",
            "label": "Закупочные условия (мин. заказ / доставка)",
            "passed": has_site and "commercial_terms_missing" not in bad and "conflicting_minimum" not in bad,
            "detail": (
                "Подтверждены условия минимальной партии или доставки"
                if (has_site and "commercial_terms_missing" not in bad and "conflicting_minimum" not in bad)
                else (
                    "На сайте указаны противоречивые пороги минимального заказа"
                    if "conflicting_minimum" in bad
                    else "Не найдены явные условия оптового заказа или доставки"
                )
            ),
        },
    ]


def inspect_site(candidate, *, renew_profile=False):
    from scripts.enrich_extract import extract_candidate
    from scripts.enrich_web import crawl_site

    day = datetime.now(UTC).date().isoformat()
    profile = read_profile(candidate, day) if renew_profile or not verified_profile(candidate) else candidate
    if not verified_profile(profile):
        return {
            "status": "rejected",
            "reason": "В карточке организатора не подтверждён внешний сайт.",
            "profile": profile,
            "visitedUrls": [],
            "modelProposals": [],
            "gates": admission_gates(["no_company_site"], has_site=False),
        }
    try:
        pages = crawl_site(profile)
    except discover.collect.SOURCE_ERRORS as error:
        return {
            "status": "error",
            "reason": source_failure(error),
            "profile": profile,
            "visitedUrls": [profile["website"]] if profile.get("website") else [],
            "modelProposals": [],
            "gates": admission_gates(["no_owned_pages"], has_site=False),
        }
    verified_at = now()
    day = verified_at[:10]
    model = model_review(pages)
    receipt = {
        key: model[key]
        for key in (
            "provider",
            "status",
            "reason",
            "attempted",
            "attempts",
            "elapsedMs",
            "model",
            "rejected",
            "prompt_tokens",
            "completion_tokens",
            "steps",
        )
        if key in model
    }
    proposals = model.get("proposals", []) if model.get("status") == "ok" else []
    receipt.update(verifiedProposals=len(proposals), degraded=model.get("status") not in {"ok", "empty"})
    reasons: list[str] = []
    row = extract_candidate(profile, pages, day, proposals=proposals, reasons=reasons)
    visited_urls = [page["url"] for page in pages if isinstance(page.get("url"), str)]
    result: dict[str, Any] = {
        "profile": profile,
        "pages": len(pages),
        "visitedUrls": visited_urls,
        "modelProposals": proposals,
        "model": receipt,
    }
    receipt["usedFields"] = used_fields(row) if row else []
    receipt["usedForAdmission"] = bool(receipt["usedFields"])
    if row is None:
        labels = [REJECTION_REASONS[key] for key in reasons if key in REJECTION_REASONS]
        reason = (
            "Причина отклонения: " + ", ".join(labels) + "."
            if labels
            else "Недостаточно подтверждений на сайте."
        )
        return {
            **result,
            "status": "rejected",
            "reason": reason,
            "reasonCodes": reasons,
            "gates": admission_gates(reasons, has_site=True),
        }
    receipt["rulesSufficient"] = not proposals or extract_candidate(profile, pages, day) is not None
    receipt["mode"] = "model_assisted" if receipt["usedFields"] else "rules_only"
    row.update(checkedAtTime=verified_at, modelReview=receipt)
    return {
        **result,
        "status": "accepted",
        "row": row,
        "gates": admission_gates([], has_site=True),
    }


def run_site(candidate, renew_profile):
    proc = subprocess.run(
        [sys.executable, "-m", "scripts.promote"],
        cwd=ROOT,
        timeout=SITE_TIMEOUT,
        text=True,
        input=json.dumps({"candidate": candidate, "renewProfile": renew_profile}, ensure_ascii=False),
        capture_output=True,
    )
    if proc.stderr:
        print(proc.stderr.rstrip(), file=sys.stderr, flush=True)
    if proc.returncode:
        raise RuntimeError("Не удалось завершить проверку сайта или профиля организатора.")
    return json.loads(proc.stdout)


def automatic(supplier):
    return supplier.get("acquisition") == "discovery" and bool(supplier.get("discoveryId"))


def reviewed_catalog(catalog):
    if not any(automatic(row) for row in catalog["suppliers"]):
        return catalog
    return {**catalog, "suppliers": [row for row in catalog["suppliers"] if not automatic(row)]}


def site_key(website):
    parsed = urlsplit(website or "")
    host = (parsed.hostname or "").casefold().removeprefix("www.")
    return (host, parsed.path.rstrip("/"), parsed.query) if host else None


def same_supplier(left, right):
    if left.get("id") == right.get("id") or (
        left.get("discoveryId") and left["discoveryId"] == right.get("discoveryId")
    ):
        return True
    # A shared host, a common company name or an unrelated tenant path does not identify a legal entity.
    key = site_key(left.get("website"))
    left_name, right_name = (expo.organization_key(row.get("name", "")) for row in (left, right))
    return bool(
        key
        and key == site_key(right.get("website"))
        and left_name
        and left_name == right_name
        and left.get("city")
        and right.get("city")
        and left["city"].casefold() == right["city"].casefold()
    )


def preserve_admitted(fresh, prior):
    suppliers = list(fresh["suppliers"])
    for row in (prior or {}).get("suppliers", []):
        if automatic(row) and not any(same_supplier(item, row) for item in suppliers):
            suppliers.append(row)
    return {**fresh, "suppliers": suppliers}


def participants(state):
    return {
        row["id"]: row for row in (state.get("discovery") or {}).get("candidates", []) if source_card(row)
    }


def queue_counts(state):
    records = state.get("promotion", {})
    eligible = [row for row in (state.get("discovery") or {}).get("candidates", []) if verified_profile(row)]
    return {
        "eligiblePromotionProfiles": len(eligible),
        "uncheckedPromotionProfiles": sum(row["id"] not in records for row in eligible),
    }


def select(state, preferred, timestamp):
    records = state.get("promotion", {})
    candidates = participants(state)
    for key, record in records.items():
        if record.get("acceptedProfile"):
            candidates.setdefault(key, record["acceptedProfile"])
    if preferred and preferred not in candidates:
        raise ValueError("Указанный ID не найден в проверяемом реестре")
    selected = [candidates[preferred]] if preferred else []
    unseen, retries = [], []
    for key, row in candidates.items():
        if key == preferred:
            continue
        record = records.get(key, {})
        if record.get("nextAttemptAt", "") > timestamp:
            continue
        if not verified_profile(row) and not (record.get("acceptedProfile") or record.get("queuedFromIndex")):
            continue
        if record:
            retries.append(row)
        else:
            unseen.append(row)
    retries.sort(key=lambda row: (records[row["id"]]["nextAttemptAt"], row["id"]))
    # Reserve one slot for due rechecks and the other for a new company whenever both exist.
    if retries and not preferred:
        selected.append(retries.pop(0))
    return (selected + unseen + retries)[:BATCH_SIZE]


def apply_result(state, candidate, record, result, timestamp):
    ident = candidate["id"]
    suppliers = state["catalog"]["suppliers"]
    old = next((row for row in suppliers if row.get("discoveryId") == ident), None)
    status = result["status"]
    reason = result.get("reason")
    profile = result.get("profile")
    if profile and (
        profile.get("id") != ident
        or source_card(profile) != source_card(candidate)
        or expo.organization_key(profile["name"]) != expo.organization_key(candidate["name"])
    ):
        raise ValueError("Проверенный профиль не соответствует участнику выставки")
    if status == "accepted":
        row = result["row"]
        if old and record.get("acceptedProfile"):
            previous = record["acceptedProfile"]
            if source_card(previous) != source_card(candidate) or expo.organization_key(
                previous["name"]
            ) != expo.organization_key(candidate["name"]):
                raise ValueError("Регистрационный идентификатор теперь связан с другой организацией")
        if row.get("id") != "auto-" + ident or row.get("discoveryId") != ident or not automatic(row):
            raise ValueError("Полученная карточка не соответствует идентификатору участника")
        row["lastAttemptedAtTime"] = record["lastAttemptedAt"]
        row["lastAttemptedAt"] = record["lastAttemptedAt"][:10]
        validate("catalog", {"updatedAt": timestamp[:10], "suppliers": [row]})
        existing = next((item for item in suppliers if item is not old and same_supplier(item, row)), None)
        if existing:
            status = "duplicate"
            reason = "Организация уже представлена в каталоге."
            record["catalogId"] = existing["id"]
            if old:
                suppliers.remove(old)
            record.pop("acceptedProfile", None)
        else:
            if old:
                suppliers[suppliers.index(old)] = row
                status = "reverified"
            else:
                suppliers.append(row)
            record.update(acceptedProfile=profile or candidate, catalogId=row["id"])
            state["catalog"]["updatedAt"] = timestamp[:10]
    if profile and state.get("discovery"):
        for idx, item in enumerate(state["discovery"]["candidates"]):
            if item["id"] == ident:
                state["discovery"]["candidates"][idx] = profile
                break
        for source in state["discovery"].get("sources", []):
            if source.get("id") == profile.get("sourceId"):
                source["profileCount"] = sum(
                    row.get("level") == "profile" and row.get("sourceId") == source["id"]
                    for row in state["discovery"]["candidates"]
                )
    failed = status in {"error", "timeout"}
    if old and (failed or status == "rejected"):
        old.update(
            sourceStatus="stale",
            sourceError=reason,
            lastAttemptedAt=record["lastAttemptedAt"][:10],
            lastAttemptedAtTime=record["lastAttemptedAt"],
        )
    delay = timedelta(days=RECHECK_DAYS if status in {"accepted", "reverified"} else REJECTION_DAYS)
    record["failures"] = record.get("failures", 0) + 1 if failed else 0
    if failed:
        delay = timedelta(hours=6 * min(8, record["failures"]))
    degraded = result.get("model", {}).get("degraded")
    record["modelFailures"] = record.get("modelFailures", 0) + 1 if degraded else 0
    if degraded:
        delay = min(delay, timedelta(hours=6 * min(8, record["modelFailures"])))
    record.update(
        status=status, reason=reason, nextAttemptAt=(datetime.fromisoformat(timestamp) + delay).isoformat()
    )
    outcome = {
        "stale": bool(old and (failed or status == "rejected")),
        "id": ident,
        "name": candidate["name"],
        "status": status,
        "reason": reason,
        "nextAttemptAt": record["nextAttemptAt"],
        "pages": result.get("pages"),
        "catalogId": record.get("catalogId") if status in {"accepted", "reverified", "duplicate"} else None,
        "visitedUrls": result.get("visitedUrls", []),
        "modelProposals": result.get("modelProposals", []),
        "gates": result.get("gates", []),
    }
    if result.get("reasonCodes"):
        outcome["reasonCodes"] = result["reasonCodes"]
    if "model" in result:
        model = result["model"]
        outcome["model"] = model
        calls = model.get("attempts", int(bool(model.get("attempted"))))
        record["modelAttempts"] = record.get("modelAttempts", 0) + calls
        used = bool(model.get("usedForAdmission") and status in {"accepted", "reverified"})
        record["modelAssistedAdmissions"] = record.get("modelAssistedAdmissions", 0) + int(used)
    return outcome


def hourly_window(state, timestamp):
    hour = timestamp[:13]
    window = state.get("promotionWindow", {})
    if window.get("utcHour") != hour:
        window = state["promotionWindow"] = {"utcHour": hour, "attempted": 0}
    return window


def run_batch(state, checkpoint, *, preferred=None, probe=run_site):
    records = state.setdefault("promotion", {})
    for record in records.values():
        if record["status"] == "checking":
            record.update(status="interrupted", reason="Предыдущая проверка не завершилась.")
    if state.get("catalog") is None:
        raise ValueError("Нет рабочего каталога для добавления кандидатов")
    timestamp = now()
    selected = select(state, preferred, timestamp)
    window = hourly_window(state, timestamp)
    remaining = max(0, BATCH_SIZE - window["attempted"])
    selected = selected[:remaining]
    outcomes: list[dict[str, Any]] = []
    summary: dict[str, Any] = {
        "status": "running",
        "attempted": 0,
        "accepted": 0,
        "reverified": 0,
        "rejected": 0,
        "duplicate": 0,
        "stale": 0,
        "error": 0,
        "timeout": 0,
        "results": outcomes,
        "reason": None,
        "modelAttempts": 0,
        "modelAssistedAdmissions": 0,
        "modelDegraded": 0,
        "verifiedProposals": 0,
        "rejectedProposals": 0,
        "rulesOnlyAdmissions": 0,
    }
    for candidate in selected:
        ident = candidate["id"]
        timestamp = now()
        window = hourly_window(state, timestamp)
        if window["attempted"] >= BATCH_SIZE:
            break
        record = records.setdefault(ident, {})
        renew = bool(record.get("acceptedProfile"))
        if preferred == ident and not verified_profile(candidate):
            record["queuedFromIndex"] = True
        record.update(
            lastAttemptedAt=timestamp,
            attempts=record.get("attempts", 0) + 1,
            status="checking",
            nextAttemptAt=(datetime.fromisoformat(timestamp) + timedelta(hours=6)).isoformat(),
        )
        summary["attempted"] += 1
        window["attempted"] += 1
        checkpoint(summary)
        try:
            result = probe(candidate, renew)
            if result.get("status") not in {"accepted", "rejected", "error"}:
                raise ValueError("Неизвестный результат проверки")
            outcome = apply_result(state, candidate, record, result, now())
        except subprocess.TimeoutExpired:
            outcome = apply_result(
                state,
                candidate,
                record,
                {"status": "timeout", "reason": "Истекло время проверки сайта."},
                now(),
            )
        except (OSError, ValueError, TypeError, KeyError, RuntimeError) as error:
            print(f"{ident}: {error}", file=sys.stderr, flush=True)
            outcome = apply_result(
                state,
                candidate,
                record,
                {"status": "error", "reason": "Ошибка проверки сайта или профиля."},
                now(),
            )
        outcomes.append(outcome)
        status_key = outcome["status"]
        summary[status_key] += 1
        summary["stale"] += int(outcome["stale"])
        model = outcome.get("model", {})
        admitted = outcome["status"] in {"accepted", "reverified"}
        summary["modelAttempts"] += model.get("attempts", int(bool(model.get("attempted"))))
        summary["modelDegraded"] += int(bool(model.get("degraded")))
        summary["verifiedProposals"] += model.get("verifiedProposals", 0)
        summary["rejectedProposals"] += model.get("rejected", 0)
        summary["modelAssistedAdmissions"] += int(bool(model.get("usedForAdmission") and admitted))
        summary["rulesOnlyAdmissions"] += int(bool(not model.get("usedForAdmission") and admitted))
        checkpoint(summary)
    summary["status"] = (
        "partial"
        if summary["error"] or summary["timeout"] or summary["stale"] or summary["modelDegraded"]
        else "ok"
    )
    if summary["status"] == "partial":
        details = []
        if summary["error"] or summary["timeout"] or summary["stale"]:
            details.append("Часть сайтов требует повторной проверки.")
        if summary["modelDegraded"]:
            details.append(
                "Для части сайтов разбор Luna недоступен. Применены правила проверки первоисточника."
            )
        summary["reason"] = " ".join(details)
    if not outcomes:
        summary["status"] = "skipped"
        summary["reason"] = (
            "В этом часе UTC уже использован лимит проверок."
            if not remaining
            else "Нет кандидатов с доступным профилем, для которых наступил срок проверки."
        )
    return summary


if __name__ == "__main__":
    task = json.load(sys.stdin)
    try:
        answer = inspect_site(task["candidate"], renew_profile=task["renewProfile"])
    except (OSError, ValueError, RuntimeError) as error:
        answer = {"status": "error", "reason": source_failure(error)}
    json.dump(answer, sys.stdout, ensure_ascii=False)
