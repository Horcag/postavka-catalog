"""SQLAdmin integration for zero-boilerplate database administration."""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI
from sqladmin import Admin, ModelView
from sqladmin.authentication import AuthenticationBackend
from sqlalchemy import Engine
from sqlmodel import Session, select
from starlette.requests import Request

from .auth import create_session_token, decode_session_token
from .config import Settings
from .db import (
    CustomSupplier,
    HiddenSupplier,
    LlmAuditLog,
    User,
    UserSupplierMark,
    hash_password,
    utc_now,
    verify_password,
)


class AdminAuthBackend(AuthenticationBackend):
    """Reuse the application's Argon2 user table and signed sessions for SQLAdmin."""

    def __init__(self, engine: Engine, settings: Settings) -> None:
        super().__init__(secret_key=settings.resolve_session_secret())
        self._engine = engine
        self._settings = settings

    async def login(self, request: Request) -> bool:
        form = await request.form()
        username = str(form.get("username", "")).strip()
        password = str(form.get("password", ""))
        if not username or not password:
            return False
        with Session(self._engine) as session:
            user = session.exec(select(User).where(User.username == username)).first()
            if (
                user is None
                or not user.is_active
                or user.role != "admin"
                or not verify_password(password, user.password_hash)
            ):
                return False
            user.last_login_at = utc_now()
            session.add(user)
            session.commit()
            token = create_session_token(user, self._settings)
        request.session["admin_token"] = token
        return True

    async def logout(self, request: Request) -> bool:
        request.session.clear()
        return True

    async def authenticate(self, request: Request) -> bool:
        token = request.session.get("admin_token") or request.cookies.get("postavka_session")
        if not isinstance(token, str) or not token:
            return False
        payload = decode_session_token(token, self._settings)
        if not payload or not isinstance(payload.get("uid"), int):
            return False
        with Session(self._engine) as session:
            user = session.exec(select(User).where(User.id == payload["uid"])).first()
            return bool(user is not None and user.is_active and user.role == "admin")


class UserAdmin(ModelView, model=User):
    name = "Пользователь"
    name_plural = "Пользователи"
    icon = "fa-solid fa-users"
    column_list = (
        "id",
        "username",
        "display_name",
        "role",
        "is_active",
        "daily_llm_limit",
        "last_login_at",
    )
    column_searchable_list = ("username", "display_name")
    column_sortable_list = ("id", "username", "role", "created_at")
    form_excluded_columns = ("created_at", "last_login_at")

    async def on_model_change(
        self, data: dict[str, Any], model: Any, is_created: bool, request: Request
    ) -> None:
        raw = data.get("password_hash")
        if isinstance(raw, str) and raw and not raw.startswith("$argon2"):
            data["password_hash"] = hash_password(raw)


class SupplierMarkAdmin(ModelView, model=UserSupplierMark):
    name = "Заметка / Избранное"
    name_plural = "Заметки и избранное"
    icon = "fa-solid fa-bookmark"
    column_list = (
        "id",
        "user_id",
        "supplier_id",
        "is_favorite",
        "in_comparison",
        "status_tag",
        "updated_at",
    )
    column_searchable_list = ("supplier_id", "note")


class LlmAuditAdmin(ModelView, model=LlmAuditLog):
    name = "Запуск LLM"
    name_plural = "Журнал Luna AI"
    icon = "fa-solid fa-robot"
    can_create = False
    can_edit = False
    column_list = (
        "id",
        "created_at",
        "username",
        "candidate_id",
        "model",
        "outcome",
        "llm_status",
        "prompt_tokens",
        "completion_tokens",
        "elapsed_ms",
    )
    column_default_sort = ("created_at", True)


class CustomSupplierAdmin(ModelView, model=CustomSupplier):
    name = "Поставщик (ручной)"
    name_plural = "Поставщики (добавленные)"
    icon = "fa-solid fa-truck"
    column_list = ("id", "name", "city", "minimum", "phone", "website", "created_by", "created_at")
    column_searchable_list = ("name", "city", "website")


class HiddenSupplierAdmin(ModelView, model=HiddenSupplier):
    name = "Скрытый поставщик"
    name_plural = "Скрытые поставщики"
    icon = "fa-solid fa-eye-slash"
    column_list = ("supplier_id", "supplier_name", "hidden_by", "hidden_at")


def mount_sqladmin(app: FastAPI, engine: Engine, settings: Settings) -> Admin:
    auth = AdminAuthBackend(engine, settings)
    admin = Admin(
        app=app,
        engine=engine,
        authentication_backend=auth,
        base_url="/db-admin",
        title="Поставка DB",
    )
    admin.add_view(UserAdmin)
    admin.add_view(SupplierMarkAdmin)
    admin.add_view(CustomSupplierAdmin)
    admin.add_view(HiddenSupplierAdmin)
    admin.add_view(LlmAuditAdmin)
    return admin
