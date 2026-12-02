"""Signed cookie authentication and FastAPI role-based dependencies."""

from __future__ import annotations

from fastapi import Depends, HTTPException, Request, Response, status
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer
from sqlmodel import Session, select

from .config import Settings, get_settings
from .db import User, get_session

SESSION_COOKIE = "postavka_session"
SESSION_SALT = "postavka-auth-v1"


def _serializer(settings: Settings) -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(settings.resolve_session_secret(), salt=SESSION_SALT)


def create_session_token(user: User, settings: Settings | None = None) -> str:
    cfg = settings or get_settings()
    if user.id is None:
        raise ValueError("Cannot create session token for unsaved user")
    payload = {"uid": user.id, "u": user.username, "r": user.role}
    return _serializer(cfg).dumps(payload)


def decode_session_token(token: str, settings: Settings | None = None) -> dict[str, object] | None:
    cfg = settings or get_settings()
    try:
        data = _serializer(cfg).loads(token, max_age=cfg.catalog_session_ttl_seconds)
    except (BadSignature, SignatureExpired):
        return None
    return data if isinstance(data, dict) else None


def is_https_request(request: Request, settings: Settings) -> bool:
    if settings.catalog_cookie_secure:
        return True
    proto = request.headers.get("x-forwarded-proto", "").split(",")[0].strip().lower()
    return proto == "https" or request.url.scheme == "https"


def set_session_cookie(response: Response, token: str, request: Request, settings: Settings) -> None:
    response.set_cookie(
        key=SESSION_COOKIE,
        value=token,
        max_age=settings.catalog_session_ttl_seconds,
        httponly=True,
        samesite="lax",
        secure=is_https_request(request, settings),
        path="/",
    )


def clear_session_cookie(response: Response, request: Request, settings: Settings) -> None:
    response.delete_cookie(
        key=SESSION_COOKIE,
        httponly=True,
        samesite="lax",
        secure=is_https_request(request, settings),
        path="/",
    )


def extract_token(request: Request) -> str | None:
    cookie = request.cookies.get(SESSION_COOKIE)
    if cookie:
        return cookie
    auth_header = request.headers.get("authorization", "")
    if auth_header.lower().startswith("bearer "):
        return auth_header[7:].strip() or None
    return None


def resolve_user_from_request(
    request: Request,
    session: Session,
    settings: Settings | None = None,
) -> User | None:
    token = extract_token(request)
    if not token:
        return None
    payload = decode_session_token(token, settings)
    if not payload or not isinstance(payload.get("uid"), int):
        return None
    user = session.exec(select(User).where(User.id == payload["uid"])).first()
    if user is None or not user.is_active:
        return None
    return user


def get_current_user(
    request: Request,
    session: Session = Depends(get_session),
) -> User:
    user = resolve_user_from_request(request, session)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Требуется вход в систему",
        )
    return user


def require_admin(user: User = Depends(get_current_user)) -> User:
    if user.role != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Требуются права администратора",
        )
    return user
