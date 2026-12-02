"""Shared pytest fixtures for isolated FastAPI, SQLModel, and snapshot testing."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from server import app as app_module
from server import config, db, state


def sample_catalog(name: str = "Пекарня") -> dict[str, Any]:
    return {
        "updatedAt": "2026-02-01",
        "suppliers": [
            {
                "id": "bakery",
                "name": name,
                "city": "Казань",
                "categories": ["Хлеб", "Напитки"],
                "products": ["Батон нарезной", "Чай чёрный"],
                "productsByCategory": {
                    "Хлеб": ["Батон нарезной"],
                    "Напитки": ["Чай чёрный"],
                },
                "regions": ["Самара"],
            }
        ],
    }


def sample_discovery() -> dict[str, Any]:
    candidate = {
        **sample_catalog()["suppliers"][0],
        "id": "prodexpo-100001",
        "sourceId": "prodexpo",
        "sourceUrl": "https://icatalog.expocentr.ru/ru/exhibitions/11111111-2222-3333-4444-555555555555/exhibitors/100001",
        "level": "profile",
        "profileCheckedAt": "2026-02-01",
        "profileStatus": "verified",
        "website": "https://bakery.example",
    }
    return {
        "updatedAt": "2026-02-01",
        "candidates": [
            candidate,
            {
                "id": "second",
                "name": "Поставка сырья",
                "city": None,
                "level": "index",
                "categories": ["Сырьё"],
                "regions": [],
                "products": ["Молочное сырьё"],
                "descriptionTerms": ["пробиотики"],
            },
        ],
    }


def write_seeds(folder: Path) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    state.write_json(folder / "catalog.json", sample_catalog())
    state.write_json(folder / "discovery.json", sample_discovery())
    return folder


@pytest.fixture
def isolated_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    state_dir = tmp_path / "state"
    seeds_dir = write_seeds(tmp_path / "seeds")
    saved = state.load(state_dir, seeds_dir)
    state.write_json(state_dir / "state.json", saved)

    monkeypatch.setenv("CATALOG_STATE_DIR", str(state_dir))
    monkeypatch.setenv("CATALOG_SYSTEMD_TIMER", "0")
    monkeypatch.setenv("CATALOG_CORS_ORIGINS", "https://horcag.github.io")
    monkeypatch.setenv("CATALOG_SESSION_SECRET", "test-secret-key-at-least-32-characters-long")
    monkeypatch.setenv("CATALOG_ADMIN_USERNAME", "admin")
    monkeypatch.setenv("CATALOG_ADMIN_PASSWORD", "admin-pass-123")
    monkeypatch.setenv("CATALOG_DEMO_USERNAME", "reviewer")
    monkeypatch.setenv("CATALOG_DEMO_PASSWORD", "reviewer-pass-123")
    monkeypatch.setenv("CATALOG_BUYER_DAILY_LLM_LIMIT", "2")
    monkeypatch.delenv("SUPPLIER_LLM_ENDPOINT", raising=False)
    monkeypatch.delenv("SUPPLIER_LLM_MODEL", raising=False)

    config.reset_settings_cache()
    db.reset_engine_cache()
    app_module.load_revision.cache_clear()
    return state_dir


@pytest.fixture
def client(isolated_env: Path) -> Iterator[TestClient]:
    application = app_module.create_app()
    with TestClient(application) as test_client:
        yield test_client


@pytest.fixture
def admin_client(isolated_env: Path) -> Iterator[TestClient]:
    application = app_module.create_app()
    with TestClient(application) as test_client:
        resp = test_client.post(
            "/api/auth/login",
            json={"username": "admin", "password": "admin-pass-123"},
        )
        assert resp.status_code == 200
        yield test_client


@pytest.fixture
def buyer_client(isolated_env: Path) -> Iterator[TestClient]:
    application = app_module.create_app()
    with TestClient(application) as test_client:
        resp = test_client.post(
            "/api/auth/login",
            json={"username": "reviewer", "password": "reviewer-pass-123"},
        )
        assert resp.status_code == 200
        yield test_client
