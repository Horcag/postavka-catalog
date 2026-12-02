"""SQLModel database schema, password hashing, and SQLite session lifecycle."""

from __future__ import annotations

import json
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

from pwdlib import PasswordHash
from sqlalchemy import Engine, UniqueConstraint, event
from sqlmodel import Field, Session, SQLModel, create_engine, func, select

from .config import Settings, get_settings

UserRole = Literal["admin", "buyer"]
StatusTag = Literal["", "shortlisted", "contacted", "rejected"]
ALLOWED_STATUS_TAGS: frozenset[str] = frozenset({"", "shortlisted", "contacted", "rejected"})
ALLOWED_ROLES: frozenset[str] = frozenset({"admin", "buyer"})

_password_hash = PasswordHash.recommended()


def utc_now() -> datetime:
    return datetime.now(UTC)


def hash_password(password: str) -> str:
    return _password_hash.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return _password_hash.verify(password, password_hash)
    except Exception:
        return False


class User(SQLModel, table=True):
    """Application user with role-based access to catalog, notes, and admin controls."""

    id: int | None = Field(default=None, primary_key=True)
    username: str = Field(index=True, unique=True, min_length=2, max_length=64)
    display_name: str = Field(default="", max_length=120)
    password_hash: str = Field(max_length=255)
    role: str = Field(default="buyer", max_length=16)
    is_active: bool = Field(default=True)
    daily_llm_limit: int = Field(default=5, ge=0, le=500)
    created_at: datetime = Field(default_factory=utc_now)
    last_login_at: datetime | None = Field(default=None)


class UserSupplierMark(SQLModel, table=True):
    """Per-user persistent favorites, comparison flags, status tags, and notes."""

    __table_args__ = (UniqueConstraint("user_id", "supplier_id", name="uq_user_supplier"),)

    id: int | None = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="user.id", index=True)
    supplier_id: str = Field(index=True, max_length=128)
    is_favorite: bool = Field(default=False)
    in_comparison: bool = Field(default=False)
    status_tag: str = Field(default="", max_length=32)
    note: str = Field(default="", max_length=4000)
    updated_at: datetime = Field(default_factory=utc_now)


class LlmAuditLog(SQLModel, table=True):
    """Audit trail and quota ledger for Luna LLM verification calls."""

    id: int | None = Field(default=None, primary_key=True)
    user_id: int | None = Field(default=None, foreign_key="user.id", index=True)
    username: str = Field(default="system", max_length=64)
    candidate_id: str = Field(index=True, max_length=128)
    candidate_name: str = Field(default="", max_length=240)
    provider: str = Field(default="luna-langgraph", max_length=64)
    model: str = Field(default="", max_length=64)
    outcome: str = Field(default="", max_length=32)
    llm_status: str = Field(default="", max_length=32)
    prompt_tokens: int = Field(default=0)
    completion_tokens: int = Field(default=0)
    elapsed_ms: int = Field(default=0)
    reason: str = Field(default="", max_length=500)
    created_at: datetime = Field(default_factory=utc_now, index=True)


class CustomSupplier(SQLModel, table=True):
    """Suppliers added manually by an administrator through the UI or SQLAdmin."""

    id: str = Field(primary_key=True, max_length=128)
    name: str = Field(min_length=2, max_length=200)
    city: str = Field(default="", max_length=120)
    description: str = Field(default="", max_length=1000)
    categories_json: str = Field(default="[]")
    regions_json: str = Field(default="[]")
    products_json: str = Field(default="[]")
    minimum: str = Field(default="", max_length=240)
    price: str = Field(default="", max_length=240)
    delivery: str = Field(default="", max_length=400)
    documents: str = Field(default="", max_length=400)
    phone: str = Field(default="", max_length=120)
    email: str = Field(default="", max_length=160)
    website: str = Field(default="", max_length=320)
    source_note: str = Field(default="", max_length=500)
    created_by: str = Field(default="admin", max_length=64)
    created_at: datetime = Field(default_factory=utc_now)


class HiddenSupplier(SQLModel, table=True):
    """Scraped or AI-admitted suppliers hidden from the catalog by an administrator."""

    supplier_id: str = Field(primary_key=True, max_length=128)
    supplier_name: str = Field(default="", max_length=200)
    hidden_by: str = Field(default="admin", max_length=64)
    hidden_at: datetime = Field(default_factory=utc_now)


def _decode_str_list(raw: str) -> list[str]:
    try:
        parsed = json.loads(raw)
        if isinstance(parsed, list):
            return [str(item).strip() for item in parsed if str(item).strip()]
    except (TypeError, ValueError):
        pass
    return []


def custom_supplier_to_dict(row: CustomSupplier) -> dict[str, Any]:
    categories = _decode_str_list(row.categories_json)
    regions = _decode_str_list(row.regions_json)
    products = _decode_str_list(row.products_json)
    day = row.created_at.date().isoformat()
    iso_ts = row.created_at.isoformat()
    sources = [{"label": "Сайт поставщика", "url": row.website, "kind": "company"}] if row.website else []
    evidence: dict[str, Any] = {}
    if row.website:
        base_proof = {
            "url": row.website,
            "quote": row.source_note or f"Добавлено администратором ({row.created_by})",
            "checkedAt": day,
            "checkedAtTime": iso_ts,
            "method": "manual",
        }
        if products:
            evidence["products"] = base_proof
        if row.minimum:
            evidence["minimum"] = base_proof
        if row.price:
            evidence["price"] = base_proof
        if row.delivery:
            evidence["delivery"] = base_proof
    return {
        "id": row.id,
        "name": row.name,
        "city": row.city or None,
        "description": row.description,
        "categories": categories,
        "regions": regions,
        "products": products,
        "productsByCategory": {cat: products for cat in categories},
        "minimum": row.minimum or None,
        "price": row.price or None,
        "priceNote": None,
        "delivery": row.delivery or None,
        "documents": row.documents or None,
        "phone": row.phone or None,
        "email": row.email or None,
        "website": row.website or None,
        "checkedAt": day,
        "checkedAtTime": iso_ts,
        "lastAttemptedAt": day,
        "lastAttemptedAtTime": iso_ts,
        "sourceStatus": "verified",
        "acquisition": "manual",
        "sources": sources,
        "evidence": evidence,
        "offers": [],
        "documentLinks": [],
        "reputationLinks": [],
    }


def _configure_sqlite(dbapi_connection: Any, _connection_record: Any) -> None:
    cursor = dbapi_connection.cursor()
    try:
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.execute("PRAGMA busy_timeout=5000")
    finally:
        cursor.close()


def db_path(state_dir: Path) -> Path:
    return state_dir / "app.db"


@lru_cache(maxsize=4)
def get_engine_for_path(path_str: str) -> Engine:
    path = Path(path_str)
    path.parent.mkdir(mode=0o750, parents=True, exist_ok=True)
    engine = create_engine(
        f"sqlite:///{path}",
        connect_args={"check_same_thread": False},
        pool_pre_ping=True,
    )
    event.listen(engine, "connect", _configure_sqlite)
    SQLModel.metadata.create_all(engine)
    return engine


def get_engine(settings: Settings | None = None) -> Engine:
    cfg = settings or get_settings()
    return get_engine_for_path(str(db_path(cfg.catalog_state_dir)))


def reset_engine_cache() -> None:
    get_engine_for_path.cache_clear()


def init_db(settings: Settings | None = None) -> Engine:
    """Create tables and idempotently seed configured admin/demo accounts."""
    cfg = settings or get_settings()
    engine = get_engine(cfg)
    with Session(engine) as session:
        if cfg.catalog_admin_username and cfg.catalog_admin_password:
            existing_admin = session.exec(
                select(User).where(User.username == cfg.catalog_admin_username)
            ).first()
            if existing_admin is None:
                session.add(
                    User(
                        username=cfg.catalog_admin_username,
                        display_name=cfg.catalog_admin_display_name,
                        password_hash=hash_password(cfg.catalog_admin_password),
                        role="admin",
                        is_active=True,
                        daily_llm_limit=100,
                    )
                )
        if cfg.catalog_demo_username and cfg.catalog_demo_password:
            existing_demo = session.exec(
                select(User).where(User.username == cfg.catalog_demo_username)
            ).first()
            if existing_demo is None:
                session.add(
                    User(
                        username=cfg.catalog_demo_username,
                        display_name=cfg.catalog_demo_display_name,
                        password_hash=hash_password(cfg.catalog_demo_password),
                        role="buyer",
                        is_active=True,
                        daily_llm_limit=cfg.catalog_buyer_daily_llm_limit,
                    )
                )
        session.commit()
    return engine


def get_session() -> Iterator[Session]:
    with Session(get_engine()) as session:
        yield session


def count_user_llm_calls_last_24h(session: Session, user_id: int) -> int:
    since = utc_now() - timedelta(hours=24)
    stmt = (
        select(func.count())
        .select_from(LlmAuditLog)
        .where(
            LlmAuditLog.user_id == user_id,
            LlmAuditLog.created_at >= since,
            LlmAuditLog.llm_status != "not_called",
        )
    )
    return int(session.exec(stmt).one())
