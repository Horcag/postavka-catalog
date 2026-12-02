"""Authenticated FastAPI service for supplier search, user marks, LLM verification, and admin."""

from __future__ import annotations

import json
import os
import re
import secrets
import subprocess
import threading
import time
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

from fastapi import Depends, FastAPI, HTTPException, Query, Request, Response, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from scripts.promote import queue_counts
from sqlmodel import Session, col, func, select
from starlette.types import ASGIApp, Receive, Scope, Send

from .admin import mount_sqladmin
from .auth import (
    clear_session_cookie,
    create_session_token,
    get_current_user,
    require_admin,
    resolve_user_from_request,
    set_session_cookie,
)
from .config import Settings, get_settings
from .db import (
    CustomSupplier,
    HiddenSupplier,
    LlmAuditLog,
    User,
    UserSupplierMark,
    count_user_llm_calls_last_24h,
    custom_supplier_to_dict,
    get_engine,
    get_session,
    hash_password,
    init_db,
    utc_now,
    verify_password,
)
from .refresh import inspect_single_candidate
from .refresh import refresh as run_refresh
from .schemas import (
    AdminSupplierCreate,
    AdminUserCreate,
    AdminUserOut,
    AdminUserUpdate,
    AuthMeResponse,
    HealthResponse,
    HiddenSupplierOut,
    LlmAuditOut,
    LoginRequest,
    MarksResponse,
    PromoteCandidateRequest,
    PromoteCandidateResponse,
    SupplierMarkIn,
    SupplierMarkOut,
    UserSummary,
)
from .state import DOCS, FRONTEND_DIST, counts, load, refresh_active, state_directory

CHEESE_FORMS: frozenset[str] = frozenset(
    {"сыр", "сыра", "сыру", "сыром", "сыре", "сыры", "сыров", "сырам", "сырами", "сырах"}
)
SUPPLIER_ID_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9_-]{0,127}$")


def file_revision(path: Path) -> tuple[int, int, int] | None:
    try:
        stat = path.stat()
        return stat.st_ino, stat.st_size, stat.st_mtime_ns
    except FileNotFoundError:
        return None


@lru_cache(maxsize=1)
def load_revision(directory: Path, revision: object) -> dict[str, Any]:
    return load(directory)


def current(directory: Path) -> dict[str, Any]:
    revision: object = file_revision(directory / "state.json")
    if revision is None:
        revision = tuple(file_revision(DOCS / "data" / f"{part}.json") for part in ("catalog", "discovery"))
    return load_revision(directory, revision)


def snapshot() -> dict[str, Any]:
    directory = state_directory()
    try:
        state = current(directory)
        if (
            state["attempts"]
            and state["attempts"][-1]["status"] == "running"
            and not refresh_active(directory)
        ):
            state = current(directory)
            attempt = state["attempts"][-1]
            if attempt["status"] == "running" and not refresh_active(directory):
                attempt = {
                    **attempt,
                    "status": "interrupted",
                    "reason": "Процесс обновления завершился до записи итога",
                }
                state = {**state, "attempts": [*state["attempts"][:-1], attempt]}
        return state
    except (ValueError, KeyError, TypeError, OSError):
        raise HTTPException(503, "Сохранённое состояние недоступно") from None


def available(state: dict[str, Any], part: str) -> dict[str, Any]:
    data = state.get(part)
    if not isinstance(data, dict):
        raise HTTPException(503, "Снимок источников пока недоступен")
    return data


def normalized(value: str) -> str:
    return " ".join(re.findall(r"[^\W_]+", value.casefold().replace("ё", "е")))


def contains_words(value: str, tokens: list[str]) -> bool:
    text = normalized(value)
    for token in tokens:
        if token in CHEESE_FORMS:
            if CHEESE_FORMS.isdisjoint(text.split()):
                return False
        elif token not in text:
            return False
    return True


def matches(
    item: dict[str, Any],
    query: list[str],
    category: str,
    city: str,
    region: str,
    product: list[str],
) -> bool:
    categories: list[str] = item.get("categories", [])
    regions: list[str] = item.get("regions", [])
    if city and city != normalized(item.get("city") or ""):
        return False
    if region and all(region != normalized(name) for name in regions):
        return False
    products: list[str] = item.get("products", [])
    if category:
        selected = next((name for name in categories if normalized(name) == category), None)
        if selected is None:
            return False
        default = products if len(categories) == 1 else []
        products = item.get("productsByCategory", {}).get(selected, default)
        fields: list[str] = [selected]
    else:
        fields = [*categories, item.get("description") or "", *item.get("descriptionTerms", [])]
    if product and not any(contains_words(value, product) for value in products):
        return False
    if not query:
        return True
    fields.extend(
        [
            item.get("name") or "",
            item.get("city") or "",
            item.get("originRegion") or "",
            *regions,
            *products,
        ]
    )
    return contains_words(" ".join(fields), query)


@lru_cache(maxsize=2)
def timer_schedule(bucket: int, promotion: bool = False) -> dict[str, Any]:
    result: dict[str, Any] = {"intervalHours": None, "nextAt": None, "active": None}
    if os.environ.get("CATALOG_SYSTEMD_TIMER") != "1":
        return result
    try:
        unit = "supplier-catalog-promotion.timer" if promotion else "supplier-catalog-refresh.timer"
        info = subprocess.run(
            [
                "systemctl",
                "--user",
                "show",
                unit,
                "--property=ActiveState,NextElapseUSecRealtime,TimersCalendar",
                "--no-pager",
            ],
            capture_output=True,
            text=True,
            timeout=1.5,
            check=True,
            env={**os.environ, "LC_ALL": "C", "TZ": "UTC", "SYSTEMD_COLORS": "0"},
        )
    except (subprocess.SubprocessError, OSError):
        return result
    fields = dict(line.split("=", 1) for line in info.stdout.splitlines() if "=" in line)
    result["active"] = fields.get("ActiveState") == "active"
    if result["active"]:
        calendar = fields.get("TimersCalendar", "")
        if promotion and re.search(r"OnCalendar=\*-\*-\* \*:30:00(?: UTC)? ", calendar):
            result["intervalHours"] = 1
        elif not promotion and re.search(
            r"OnCalendar=\*-\*-\* (?:00,06,12,18|00/6):00:00(?: UTC)? ", calendar
        ):
            result["intervalHours"] = 6
        when = fields.get("NextElapseUSecRealtime", "")
        try:
            next_at = datetime.strptime(when, "%a %Y-%m-%d %H:%M:%S UTC").replace(tzinfo=UTC)
        except ValueError:
            pass
        else:
            result["nextAt"] = next_at.isoformat()
    return result


def _llm_configured() -> bool:
    return bool(os.environ.get("SUPPLIER_LLM_ENDPOINT") and os.environ.get("SUPPLIER_LLM_MODEL"))


def _user_summary(user: User, session: Session) -> UserSummary:
    assert user.id is not None
    role: Literal["admin", "buyer"] = "admin" if user.role == "admin" else "buyer"
    return UserSummary(
        id=user.id,
        username=user.username,
        displayName=user.display_name or user.username,
        role=role,
        isActive=user.is_active,
        dailyLlmLimit=user.daily_llm_limit,
        llmUsedToday=count_user_llm_calls_last_24h(session, user.id),
        createdAt=user.created_at,
        lastLoginAt=user.last_login_at,
    )


def _mark_out(mark: UserSupplierMark) -> SupplierMarkOut:
    return SupplierMarkOut(
        supplierId=mark.supplier_id,
        isFavorite=mark.is_favorite,
        inComparison=mark.in_comparison,
        statusTag=mark.status_tag,
        note=mark.note,
        updatedAt=mark.updated_at,
    )


def _static_root() -> Path:
    if (FRONTEND_DIST / "index.html").is_file():
        return FRONTEND_DIST
    return DOCS


ALLOWED_PREFIXES: frozenset[str] = frozenset({"/postavka"})


class ForwardedPrefixMiddleware:
    """Apply reverse-proxy X-Forwarded-Prefix so SQLAdmin and URL helpers work under subpaths."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http":
            headers = dict(scope.get("headers") or [])
            raw_prefix = headers.get(b"x-forwarded-prefix", b"").decode("ascii", errors="ignore").rstrip("/")
            if raw_prefix in ALLOWED_PREFIXES:
                scope["root_path"] = raw_prefix
                path = scope.get("path", "")
                if not path.startswith(raw_prefix):
                    scope["path"] = raw_prefix + path
        await self.app(scope, receive, send)


def create_app(settings: Settings | None = None) -> FastAPI:
    cfg = settings or get_settings()

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncGenerator[None, None]:
        init_db(cfg)
        yield

    application = FastAPI(
        title="Поставка — каталог оптовых поставщиков",
        version="2.0.0",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        lifespan=lifespan,
    )
    application.add_middleware(GZipMiddleware, minimum_size=2048, compresslevel=4)
    application.add_middleware(ForwardedPrefixMiddleware)
    if cfg.cors_origin_list:
        application.add_middleware(
            CORSMiddleware,
            allow_origins=cfg.cors_origin_list,
            allow_credentials=True,
            allow_methods=["GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
            allow_headers=["Content-Type", "Authorization"],
        )

    engine = get_engine(cfg)
    mount_sqladmin(application, engine, cfg)

    @application.get("/runtime-config.json")
    def runtime_config() -> dict[str, str]:
        return {"apiBase": "./api"}

    @application.get("/healthz", response_model=HealthResponse)
    def health() -> HealthResponse:
        state = snapshot()
        available(state, "catalog")
        return HealthResponse(
            ready=True,
            discoveryAvailable=state["discovery"] is not None,
            refreshState=state["attempts"][-1]["status"] if state["attempts"] else "seed",
            authRequired=True,
            llmConfigured=_llm_configured(),
        )

    # --- Authentication ---

    @application.get("/api/auth/me", response_model=AuthMeResponse)
    def auth_me(request: Request, session: Session = Depends(get_session)) -> AuthMeResponse:
        user = resolve_user_from_request(request, session, cfg)
        if user is None:
            return AuthMeResponse(authenticated=False, user=None, llmConfigured=_llm_configured())
        return AuthMeResponse(
            authenticated=True,
            user=_user_summary(user, session),
            llmConfigured=_llm_configured(),
        )

    @application.post("/api/auth/login", response_model=AuthMeResponse)
    def auth_login(
        payload: LoginRequest,
        request: Request,
        response: Response,
        session: Session = Depends(get_session),
    ) -> AuthMeResponse:
        username = payload.username.strip()
        user = session.exec(select(User).where(User.username == username)).first()
        if user is None or not user.is_active or not verify_password(payload.password, user.password_hash):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Неверный логин или пароль",
            )
        user.last_login_at = utc_now()
        session.add(user)
        session.commit()
        session.refresh(user)
        token = create_session_token(user, cfg)
        set_session_cookie(response, token, request, cfg)
        return AuthMeResponse(
            authenticated=True,
            user=_user_summary(user, session),
            llmConfigured=_llm_configured(),
        )

    @application.post("/api/auth/logout")
    def auth_logout(request: Request, response: Response) -> dict[str, bool]:
        clear_session_cookie(response, request, cfg)
        return {"ok": True}

    # --- Catalog & Discovery (Protected) ---

    def _effective_catalog(session: Session) -> dict[str, Any]:
        base = available(snapshot(), "catalog")
        hidden_ids = {row.supplier_id for row in session.exec(select(HiddenSupplier)).all()}
        custom_rows = session.exec(
            select(CustomSupplier).order_by(col(CustomSupplier.created_at).desc())
        ).all()
        merged = [row for row in base["suppliers"] if row.get("id") not in hidden_ids]
        existing_ids = {row.get("id") for row in merged}
        for custom in custom_rows:
            if custom.id not in existing_ids:
                merged.append(custom_supplier_to_dict(custom))
        return {**base, "suppliers": merged}

    @application.get("/api/catalog")
    def catalog(
        _user: User = Depends(get_current_user),
        session: Session = Depends(get_session),
    ) -> JSONResponse:
        return JSONResponse(_effective_catalog(session))

    @application.get("/api/discovery")
    def discovery(_user: User = Depends(get_current_user)) -> JSONResponse:
        return JSONResponse(available(snapshot(), "discovery"))

    @application.get("/api/search")
    def search(
        q: str = Query("", max_length=220),
        category: str = Query("", max_length=120),
        region: str = Query("", max_length=120),
        product: str = Query("", max_length=160),
        city: str = Query("", max_length=120),
        _user: User = Depends(get_current_user),
        session: Session = Depends(get_session),
    ) -> dict[str, Any]:
        data = _effective_catalog(session)
        terms = normalized(q).split()
        filters = (normalized(category), normalized(city), normalized(region), normalized(product).split())
        suppliers = [item for item in data["suppliers"] if matches(item, terms, *filters)]
        suppliers.sort(key=lambda item: item["name"].casefold())
        return {"updatedAt": data["updatedAt"], "suppliers": suppliers, "total": len(suppliers)}

    @application.get("/api/discovery/search")
    def search_discovery(
        q: str = Query("", max_length=220),
        category: str = Query("", max_length=120),
        city: str = Query("", max_length=120),
        product: str = Query("", max_length=160),
        level: str = Query("", pattern="^(|profile|index)$"),
        has_website: bool = Query(False),
        limit: int = Query(50, ge=1, le=200),
        offset: int = Query(0, ge=0),
        _user: User = Depends(get_current_user),
    ) -> JSONResponse:
        data = available(snapshot(), "discovery")
        terms = normalized(q).split()
        filters = (normalized(category), normalized(city), "", normalized(product).split())
        items = [
            row
            for row in data["candidates"]
            if (not level or row.get("level", "profile") == level)
            and (not has_website or bool(row.get("website")))
            and matches(row, terms, *filters)
        ]
        # Surface candidates with verified websites first when searching so AI checks work immediately.
        if q.strip():
            items.sort(
                key=lambda row: (
                    not (row.get("level", "profile") == "profile" and bool(row.get("website"))),
                    row.get("level", "profile") != "profile",
                )
            )
        return JSONResponse(
            {
                "updatedAt": data["updatedAt"],
                "candidates": items[offset : offset + limit],
                "total": len(items),
                "offset": offset,
                "limit": limit,
            }
        )

    @application.get("/api/status")
    def service_status(_user: User = Depends(get_current_user)) -> dict[str, Any]:
        state = snapshot()
        attempt = state["attempts"][-1] if state["attempts"] else None
        source = next(
            (run for run in reversed(state["attempts"]) if run.get("mode") != "promotion"),
            state.get("lastSourceAttempt"),
        )
        promotion = next(
            (run for run in reversed(state["attempts"]) if "promotion" in run.get("stages", {})),
            state.get("lastPromotionAttempt"),
        )
        return {
            "state": attempt["status"] if attempt else "seed",
            "counts": counts(state) | queue_counts(state),
            "promotion": promotion["stages"]["promotion"] if promotion else None,
            "catalogUpdatedAt": (state["catalog"] or {}).get("updatedAt"),
            "discoveryUpdatedAt": (state["discovery"] or {}).get("updatedAt"),
            "lastAttempt": attempt,
            "lastSourceAttempt": source,
            "lastPromotionAttempt": promotion,
            "lastSuccessfulAt": state["lastSuccessfulAt"],
            "recentAttempts": state["attempts"][-10:][::-1],
            "schedule": timer_schedule(int(time.monotonic() // 30)),
            "promotionSchedule": timer_schedule(int(time.monotonic() // 30), promotion=True),
            "llmConfigured": _llm_configured(),
        }

    # --- Per-user Favorites, Comparison & Notes ---

    @application.get("/api/marks", response_model=MarksResponse)
    def list_marks(
        user: User = Depends(get_current_user),
        session: Session = Depends(get_session),
    ) -> MarksResponse:
        assert user.id is not None
        rows = session.exec(select(UserSupplierMark).where(UserSupplierMark.user_id == user.id)).all()
        return MarksResponse(marks={row.supplier_id: _mark_out(row) for row in rows})

    @application.put("/api/marks/{supplier_id}", response_model=SupplierMarkOut)
    def upsert_mark(
        supplier_id: str,
        payload: SupplierMarkIn,
        user: User = Depends(get_current_user),
        session: Session = Depends(get_session),
    ) -> SupplierMarkOut:
        assert user.id is not None
        if not SUPPLIER_ID_RE.fullmatch(supplier_id):
            raise HTTPException(status_code=400, detail="Некорректный идентификатор поставщика")
        row = session.exec(
            select(UserSupplierMark).where(
                UserSupplierMark.user_id == user.id,
                UserSupplierMark.supplier_id == supplier_id,
            )
        ).first()
        if row is None:
            row = UserSupplierMark(user_id=user.id, supplier_id=supplier_id)
        if payload.isFavorite is not None:
            row.is_favorite = payload.isFavorite
        if payload.inComparison is not None:
            row.in_comparison = payload.inComparison
        if payload.statusTag is not None:
            row.status_tag = payload.statusTag
        if payload.note is not None:
            row.note = payload.note.strip()
        row.updated_at = utc_now()
        session.add(row)
        session.commit()
        session.refresh(row)
        return _mark_out(row)

    @application.post("/api/marks/clear-comparison")
    def clear_comparison(
        user: User = Depends(get_current_user),
        session: Session = Depends(get_session),
    ) -> dict[str, int]:
        assert user.id is not None
        rows = session.exec(
            select(UserSupplierMark).where(
                UserSupplierMark.user_id == user.id,
                UserSupplierMark.in_comparison == True,  # noqa: E712
            )
        ).all()
        for row in rows:
            row.in_comparison = False
            row.updated_at = utc_now()
            session.add(row)
        session.commit()
        return {"cleared": len(rows)}

    @application.delete("/api/marks/{supplier_id}")
    def delete_mark(
        supplier_id: str,
        user: User = Depends(get_current_user),
        session: Session = Depends(get_session),
    ) -> dict[str, bool]:
        assert user.id is not None
        row = session.exec(
            select(UserSupplierMark).where(
                UserSupplierMark.user_id == user.id,
                UserSupplierMark.supplier_id == supplier_id,
            )
        ).first()
        if row is not None:
            session.delete(row)
            session.commit()
        return {"ok": True}

    # --- Bounded On-Demand Candidate Inspection (Luna + LangGraph) ---

    @application.post("/api/discovery/inspect", response_model=PromoteCandidateResponse)
    def inspect_candidate(
        payload: PromoteCandidateRequest,
        user: User = Depends(get_current_user),
        session: Session = Depends(get_session),
    ) -> PromoteCandidateResponse:
        assert user.id is not None
        used = count_user_llm_calls_last_24h(session, user.id)
        if user.role != "admin" and used >= user.daily_llm_limit:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=(
                    f"Достигнут суточный лимит AI-проверок ({user.daily_llm_limit}). "
                    "Обратитесь к администратору."
                ),
            )
        try:
            outcome = inspect_single_candidate(payload.candidateId)
        except KeyError as err:
            raise HTTPException(status_code=404, detail=str(err)) from None
        except RuntimeError as err:
            raise HTTPException(status_code=409, detail=str(err)) from None
        except ValueError as err:
            raise HTTPException(status_code=400, detail=str(err)) from None

        model_info: dict[str, Any] = outcome.get("model") or {}
        llm_invoked = bool(model_info.get("attempted")) or bool(model_info.get("status"))
        audit = LlmAuditLog(
            user_id=user.id,
            username=user.username,
            candidate_id=payload.candidateId,
            candidate_name=str(outcome.get("name") or "")[:240],
            provider=str(model_info.get("provider") or "luna-langgraph")[:64],
            model=str(model_info.get("model") or "")[:64],
            outcome=str(outcome.get("status") or "")[:32],
            llm_status=str(model_info.get("status") or "not_called")[:32],
            prompt_tokens=int(model_info.get("prompt_tokens") or 0),
            completion_tokens=int(model_info.get("completion_tokens") or 0),
            elapsed_ms=int(model_info.get("elapsedMs") or 0),
            reason=str(outcome.get("reason") or model_info.get("reason") or "")[:500],
        )
        session.add(audit)
        session.commit()
        load_revision.cache_clear()
        consumed = used + (1 if llm_invoked else 0)
        remaining = None if user.role == "admin" else max(0, user.daily_llm_limit - consumed)
        return PromoteCandidateResponse(
            candidateId=payload.candidateId,
            outcome=outcome,
            status=str(outcome.get("status") or "unknown"),
            reason=outcome.get("reason"),
            llmRemainingToday=remaining,
        )

    # --- Admin API ---

    @application.get("/api/admin/users", response_model=list[AdminUserOut])
    def admin_list_users(
        _admin: User = Depends(require_admin),
        session: Session = Depends(get_session),
    ) -> list[AdminUserOut]:
        users = session.exec(select(User).order_by(col(User.id))).all()
        result: list[AdminUserOut] = []
        for user in users:
            assert user.id is not None
            fav_count = int(
                session.exec(
                    select(func.count())
                    .select_from(UserSupplierMark)
                    .where(
                        UserSupplierMark.user_id == user.id,
                        UserSupplierMark.is_favorite == True,  # noqa: E712
                    )
                ).one()
            )
            notes_count = int(
                session.exec(
                    select(func.count())
                    .select_from(UserSupplierMark)
                    .where(
                        UserSupplierMark.user_id == user.id,
                        UserSupplierMark.note != "",
                    )
                ).one()
            )
            cmp_count = int(
                session.exec(
                    select(func.count())
                    .select_from(UserSupplierMark)
                    .where(
                        UserSupplierMark.user_id == user.id,
                        UserSupplierMark.in_comparison == True,  # noqa: E712
                    )
                ).one()
            )
            summary = _user_summary(user, session)
            result.append(
                AdminUserOut(
                    **summary.model_dump(),
                    favoritesCount=fav_count,
                    notesCount=notes_count,
                    comparisonCount=cmp_count,
                )
            )
        return result

    @application.post("/api/admin/users", response_model=AdminUserOut, status_code=201)
    def admin_create_user(
        payload: AdminUserCreate,
        _admin: User = Depends(require_admin),
        session: Session = Depends(get_session),
    ) -> AdminUserOut:
        existing = session.exec(select(User).where(User.username == payload.username)).first()
        if existing is not None:
            raise HTTPException(status_code=409, detail="Пользователь с таким логином уже существует")
        user = User(
            username=payload.username,
            display_name=payload.displayName.strip() or payload.username,
            password_hash=hash_password(payload.password),
            role=payload.role,
            is_active=True,
            daily_llm_limit=payload.dailyLlmLimit,
        )
        session.add(user)
        session.commit()
        session.refresh(user)
        summary = _user_summary(user, session)
        return AdminUserOut(**summary.model_dump())

    @application.patch("/api/admin/users/{user_id}", response_model=AdminUserOut)
    def admin_update_user(
        user_id: int,
        payload: AdminUserUpdate,
        admin: User = Depends(require_admin),
        session: Session = Depends(get_session),
    ) -> AdminUserOut:
        user = session.exec(select(User).where(User.id == user_id)).first()
        if user is None:
            raise HTTPException(status_code=404, detail="Пользователь не найден")
        if user.id == admin.id:
            if payload.isActive is False:
                raise HTTPException(status_code=400, detail="Нельзя деактивировать собственный аккаунт")
            if payload.role is not None and payload.role != "admin":
                raise HTTPException(status_code=400, detail="Нельзя снять права администратора с себя")
        if payload.displayName is not None:
            user.display_name = payload.displayName.strip() or user.username
        if payload.password is not None:
            user.password_hash = hash_password(payload.password)
        if payload.role is not None:
            user.role = payload.role
        if payload.isActive is not None:
            user.is_active = payload.isActive
        if payload.dailyLlmLimit is not None:
            user.daily_llm_limit = payload.dailyLlmLimit
        session.add(user)
        session.commit()
        session.refresh(user)
        summary = _user_summary(user, session)
        return AdminUserOut(**summary.model_dump())

    @application.delete("/api/admin/users/{user_id}")
    def admin_delete_user(
        user_id: int,
        admin: User = Depends(require_admin),
        session: Session = Depends(get_session),
    ) -> dict[str, bool]:
        if user_id == admin.id:
            raise HTTPException(status_code=400, detail="Нельзя удалить собственный аккаунт")
        user = session.exec(select(User).where(User.id == user_id)).first()
        if user is None:
            raise HTTPException(status_code=404, detail="Пользователь не найден")
        marks = session.exec(select(UserSupplierMark).where(UserSupplierMark.user_id == user_id)).all()
        for mark in marks:
            session.delete(mark)
        # Preserve audit history while detaching FK reference before deleting the user row.
        audit_rows = session.exec(select(LlmAuditLog).where(LlmAuditLog.user_id == user_id)).all()
        for audit_row in audit_rows:
            audit_row.user_id = None
            session.add(audit_row)
        session.delete(user)
        session.commit()
        return {"ok": True}

    @application.get("/api/admin/llm-logs", response_model=list[LlmAuditOut])
    def admin_llm_logs(
        limit: int = Query(50, ge=1, le=200),
        _admin: User = Depends(require_admin),
        session: Session = Depends(get_session),
    ) -> list[LlmAuditOut]:
        rows = session.exec(
            select(LlmAuditLog).order_by(col(LlmAuditLog.created_at).desc()).limit(limit)
        ).all()
        return [
            LlmAuditOut(
                id=row.id or 0,
                username=row.username,
                candidateId=row.candidate_id,
                candidateName=row.candidate_name,
                provider=row.provider,
                model=row.model,
                outcome=row.outcome,
                llmStatus=row.llm_status,
                promptTokens=row.prompt_tokens,
                completionTokens=row.completion_tokens,
                elapsedMs=row.elapsed_ms,
                reason=row.reason,
                createdAt=row.created_at,
            )
            for row in rows
        ]

    @application.post("/api/admin/refresh")
    def admin_trigger_refresh(
        mode: Literal["promotion", "sources"] = Query("promotion"),
        _admin: User = Depends(require_admin),
    ) -> JSONResponse:
        directory = state_directory()
        if refresh_active(directory):
            raise HTTPException(status_code=409, detail="Обновление уже выполняется")

        def _worker() -> None:
            run_refresh(
                directory=directory,
                promotion_only=(mode == "promotion"),
                sources_only=(mode == "sources"),
            )
            load_revision.cache_clear()

        thread = threading.Thread(target=_worker, daemon=True)
        thread.start()
        return JSONResponse({"started": True, "mode": mode}, status_code=202)

    @application.post("/api/admin/suppliers", status_code=201)
    def admin_create_supplier(
        payload: AdminSupplierCreate,
        admin: User = Depends(require_admin),
        session: Session = Depends(get_session),
    ) -> dict[str, Any]:
        slug = re.sub(r"[^a-z0-9]+", "-", payload.name.casefold()).strip("-")[:28] or "supplier"
        supplier_id = f"custom-{slug}-{secrets.token_hex(3)}"
        website = payload.website.strip()
        if website and not website.startswith(("http://", "https://")):
            website = "https://" + website
        row = CustomSupplier(
            id=supplier_id,
            name=payload.name.strip(),
            city=payload.city.strip(),
            description=payload.description.strip(),
            categories_json=json.dumps(
                [c.strip() for c in payload.categories if c.strip()], ensure_ascii=False
            ),
            regions_json=json.dumps([r.strip() for r in payload.regions if r.strip()], ensure_ascii=False),
            products_json=json.dumps([p.strip() for p in payload.products if p.strip()], ensure_ascii=False),
            minimum=payload.minimum.strip(),
            price=payload.price.strip(),
            delivery=payload.delivery.strip(),
            documents=payload.documents.strip(),
            phone=payload.phone.strip(),
            email=payload.email.strip(),
            website=website,
            source_note=payload.sourceNote.strip(),
            created_by=admin.username,
        )
        session.add(row)
        session.commit()
        session.refresh(row)
        return custom_supplier_to_dict(row)

    @application.delete("/api/admin/suppliers/{supplier_id}")
    def admin_delete_or_hide_supplier(
        supplier_id: str,
        admin: User = Depends(require_admin),
        session: Session = Depends(get_session),
    ) -> dict[str, str]:
        if not SUPPLIER_ID_RE.fullmatch(supplier_id):
            raise HTTPException(status_code=400, detail="Некорректный идентификатор поставщика")
        custom = session.exec(select(CustomSupplier).where(CustomSupplier.id == supplier_id)).first()
        if custom is not None:
            session.delete(custom)
            session.commit()
            return {"action": "deleted", "supplierId": supplier_id}

        base = available(snapshot(), "catalog")
        existing = next((row for row in base["suppliers"] if row.get("id") == supplier_id), None)
        if existing is None:
            raise HTTPException(status_code=404, detail="Поставщик не найден в каталоге")
        hidden = session.exec(select(HiddenSupplier).where(HiddenSupplier.supplier_id == supplier_id)).first()
        if hidden is None:
            session.add(
                HiddenSupplier(
                    supplier_id=supplier_id,
                    supplier_name=str(existing.get("name") or supplier_id)[:200],
                    hidden_by=admin.username,
                )
            )
            session.commit()
        return {"action": "hidden", "supplierId": supplier_id}

    @application.get("/api/admin/hidden-suppliers", response_model=list[HiddenSupplierOut])
    def admin_list_hidden_suppliers(
        _admin: User = Depends(require_admin),
        session: Session = Depends(get_session),
    ) -> list[HiddenSupplierOut]:
        rows = session.exec(select(HiddenSupplier).order_by(col(HiddenSupplier.hidden_at).desc())).all()
        return [
            HiddenSupplierOut(
                supplierId=row.supplier_id,
                supplierName=row.supplier_name,
                hiddenBy=row.hidden_by,
                hiddenAt=row.hidden_at,
            )
            for row in rows
        ]

    @application.post("/api/admin/suppliers/{supplier_id}/restore")
    def admin_restore_supplier(
        supplier_id: str,
        _admin: User = Depends(require_admin),
        session: Session = Depends(get_session),
    ) -> dict[str, bool]:
        hidden = session.exec(select(HiddenSupplier).where(HiddenSupplier.supplier_id == supplier_id)).first()
        if hidden is not None:
            session.delete(hidden)
            session.commit()
        return {"restored": hidden is not None}

    # --- Static Frontend ---

    static_dir = _static_root()
    if (static_dir / "assets").is_dir():
        application.mount("/assets", StaticFiles(directory=static_dir / "assets"), name="assets")

    @application.get("/")
    def serve_index() -> FileResponse:
        return FileResponse(_static_root() / "index.html")

    @application.get("/{full_path:path}")
    def serve_spa_or_file(full_path: str) -> Response:
        if full_path.startswith(("api/", "db-admin", ".git")):
            raise HTTPException(status_code=404, detail="Not found")
        root = _static_root().resolve()
        candidate = (root / full_path).resolve()
        if candidate.is_file() and root in candidate.parents:
            return FileResponse(candidate)
        return FileResponse(root / "index.html")

    return application


app = create_app()
