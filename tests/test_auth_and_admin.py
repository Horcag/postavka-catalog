"""Pytest suite for authentication, per-user marks/notes isolation, admin CRUD, and LLM quotas."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from server import app as app_module


def test_unauthenticated_requests_are_blocked_everywhere(client: TestClient) -> None:
    me = client.get("/api/auth/me")
    assert me.status_code == 200
    assert me.json()["authenticated"] is False

    for method, path in [
        ("GET", "/api/catalog"),
        ("GET", "/api/search"),
        ("GET", "/api/discovery"),
        ("GET", "/api/discovery/search"),
        ("GET", "/api/status"),
        ("GET", "/api/marks"),
        ("GET", "/api/admin/users"),
        ("GET", "/api/admin/llm-logs"),
    ]:
        response = client.request(method, path)
        assert response.status_code == 401, f"{method} {path} should require login"

    assert client.post("/api/discovery/inspect", json={"candidateId": "prodexpo-100001"}).status_code == 401
    # Healthz and SPA index remain accessible so the browser can render the login screen.
    assert client.get("/healthz").status_code == 200
    assert client.get("/").status_code == 200


def test_login_logout_and_invalid_credentials(client: TestClient) -> None:
    bad = client.post("/api/auth/login", json={"username": "reviewer", "password": "wrong-password"})
    assert bad.status_code == 401

    ok = client.post("/api/auth/login", json={"username": "reviewer", "password": "reviewer-pass-123"})
    assert ok.status_code == 200
    data = ok.json()
    assert data["authenticated"] is True
    assert data["user"]["username"] == "reviewer"
    assert data["user"]["role"] == "buyer"

    assert client.get("/api/catalog").status_code == 200

    out = client.post("/api/auth/logout")
    assert out.status_code == 200
    assert client.get("/api/catalog").status_code == 401


def test_marks_favorites_notes_persist_and_are_isolated_per_user(isolated_env: Path) -> None:
    application = app_module.create_app()
    with TestClient(application) as buyer, TestClient(application) as admin:
        assert (
            buyer.post(
                "/api/auth/login", json={"username": "reviewer", "password": "reviewer-pass-123"}
            ).status_code
            == 200
        )
        assert (
            admin.post(
                "/api/auth/login", json={"username": "admin", "password": "admin-pass-123"}
            ).status_code
            == 200
        )

        saved = buyer.put(
            "/api/marks/bakery",
            json={
                "isFavorite": True,
                "inComparison": True,
                "statusTag": "shortlisted",
                "note": "Уточнить доставку до Самары",
            },
        )
        assert saved.status_code == 200
        body = saved.json()
        assert body["isFavorite"] is True
        assert body["inComparison"] is True
        assert body["statusTag"] == "shortlisted"
        assert body["note"] == "Уточнить доставку до Самары"

        # Buyer sees their own marks; Admin has a completely separate workspace.
        assert "bakery" in buyer.get("/api/marks").json()["marks"]
        assert admin.get("/api/marks").json()["marks"] == {}

        # Clearing comparison preserves favorite & note.
        cleared = buyer.post("/api/marks/clear-comparison")
        assert cleared.status_code == 200
        assert cleared.json()["cleared"] == 1
        after = buyer.get("/api/marks").json()["marks"]["bakery"]
        assert after["inComparison"] is False
        assert after["isFavorite"] is True
        assert after["note"] == "Уточнить доставку до Самары"


def test_admin_user_lifecycle_and_role_guards(
    buyer_client: TestClient,
    admin_client: TestClient,
    isolated_env: Path,
) -> None:
    assert buyer_client.get("/api/admin/users").status_code == 403
    assert buyer_client.post("/api/admin/refresh").status_code == 403

    users = admin_client.get("/api/admin/users").json()
    assert {u["username"] for u in users} == {"admin", "reviewer"}

    created = admin_client.post(
        "/api/admin/users",
        json={
            "username": "manager1",
            "displayName": "Менеджер закупок",
            "password": "strong-password-1",
            "role": "buyer",
            "dailyLlmLimit": 3,
        },
    )
    assert created.status_code == 201
    user_id = created.json()["id"]

    # Duplicate username rejected.
    assert (
        admin_client.post(
            "/api/admin/users",
            json={
                "username": "manager1",
                "displayName": "Dup",
                "password": "strong-password-1",
                "role": "buyer",
                "dailyLlmLimit": 3,
            },
        ).status_code
        == 409
    )

    # New user can sign in immediately.
    application = app_module.create_app()
    with TestClient(application) as new_user:
        assert (
            new_user.post(
                "/api/auth/login",
                json={"username": "manager1", "password": "strong-password-1"},
            ).status_code
            == 200
        )

    # Deactivating blocks access immediately.
    deactivated = admin_client.patch(f"/api/admin/users/{user_id}", json={"isActive": False})
    assert deactivated.status_code == 200
    assert deactivated.json()["isActive"] is False

    with TestClient(application) as blocked_user:
        assert (
            blocked_user.post(
                "/api/auth/login",
                json={"username": "manager1", "password": "strong-password-1"},
            ).status_code
            == 401
        )

    # Admin cannot delete or deactivate themselves.
    admin_id = next(u["id"] for u in users if u["username"] == "admin")
    assert admin_client.patch(f"/api/admin/users/{admin_id}", json={"isActive": False}).status_code == 400
    assert admin_client.delete(f"/api/admin/users/{admin_id}").status_code == 400

    # Delete created user cleanly.
    assert admin_client.delete(f"/api/admin/users/{user_id}").status_code == 200


def test_on_demand_luna_inspect_enforces_daily_quota_and_logs_audit(
    buyer_client: TestClient,
    admin_client: TestClient,
) -> None:
    fake_outcome = {
        "id": "prodexpo-100001",
        "name": "Пекарня",
        "status": "rejected",
        "reason": "Нет подтверждения цены.",
        "stale": False,
        "model": {
            "provider": "luna-langgraph",
            "model": "gpt-6-luna",
            "status": "ok",
            "prompt_tokens": 210,
            "completion_tokens": 95,
            "elapsedMs": 1450,
        },
    }

    with patch.object(app_module, "inspect_single_candidate", return_value=fake_outcome):
        # Buyer has daily_llm_limit = 2 (from fixture).
        first = buyer_client.post("/api/discovery/inspect", json={"candidateId": "prodexpo-100001"})
        assert first.status_code == 200
        assert first.json()["llmRemainingToday"] == 1

        second = buyer_client.post("/api/discovery/inspect", json={"candidateId": "prodexpo-100001"})
        assert second.status_code == 200
        assert second.json()["llmRemainingToday"] == 0

        third = buyer_client.post("/api/discovery/inspect", json={"candidateId": "prodexpo-100001"})
        assert third.status_code == 429

        # Admin bypasses the buyer cap and sees the full audit log.
        admin_call = admin_client.post("/api/discovery/inspect", json={"candidateId": "prodexpo-100001"})
        assert admin_call.status_code == 200
        assert admin_call.json()["llmRemainingToday"] is None

    logs = admin_client.get("/api/admin/llm-logs").json()
    assert len(logs) == 3
    assert logs[0]["model"] == "gpt-6-luna"
    assert logs[0]["promptTokens"] == 210
    assert logs[0]["completionTokens"] == 95


def test_deleting_user_with_llm_audit_logs_preserves_audit_and_does_not_500(
    admin_client: TestClient,
    isolated_env: Path,
) -> None:
    created = admin_client.post(
        "/api/admin/users",
        json={
            "username": "temp_auditor",
            "displayName": "Temp",
            "password": "temp-password-1",
            "role": "buyer",
            "dailyLlmLimit": 3,
        },
    )
    assert created.status_code == 201
    temp_id = created.json()["id"]

    # Inspect with no LLM call should not burn quota, while real LLM call logs audit & can survive user deletion.
    no_llm_outcome = {
        "id": "prodexpo-100001",
        "name": "Пекарня",
        "status": "rejected",
        "reason": "Нет сайта",
        "stale": False,
    }
    real_llm_outcome = {
        "id": "prodexpo-100001",
        "name": "Пекарня",
        "status": "rejected",
        "reason": "Нет условий",
        "stale": False,
        "model": {"provider": "luna-langgraph", "model": "gpt-6-luna", "status": "ok", "attempted": True},
    }

    application = app_module.create_app()
    with TestClient(application) as temp_client:
        assert (
            temp_client.post(
                "/api/auth/login", json={"username": "temp_auditor", "password": "temp-password-1"}
            ).status_code
            == 200
        )
        with patch.object(app_module, "inspect_single_candidate", return_value=no_llm_outcome):
            r1 = temp_client.post("/api/discovery/inspect", json={"candidateId": "prodexpo-100001"})
            assert r1.status_code == 200
            assert r1.json()["llmRemainingToday"] == 3
        with patch.object(app_module, "inspect_single_candidate", return_value=real_llm_outcome):
            r2 = temp_client.post("/api/discovery/inspect", json={"candidateId": "prodexpo-100001"})
            assert r2.status_code == 200
            assert r2.json()["llmRemainingToday"] == 2

    deleted = admin_client.delete(f"/api/admin/users/{temp_id}")
    assert deleted.status_code == 200
    assert deleted.json()["ok"] is True
    # Audit logs remain intact after user deletion.
    logs = admin_client.get("/api/admin/llm-logs").json()
    assert any(row["username"] == "temp_auditor" for row in logs)


def test_sqladmin_is_protected_for_non_admins(
    client: TestClient,
    buyer_client: TestClient,
    admin_client: TestClient,
) -> None:
    anon = client.get("/db-admin/", follow_redirects=False)
    assert anon.status_code in {302, 303, 307}

    buyer = buyer_client.get("/db-admin/", follow_redirects=False)
    assert buyer.status_code in {302, 303, 307}

    admin = admin_client.get("/db-admin/", follow_redirects=False)
    assert admin.status_code == 200


def test_admin_can_add_delete_hide_and_restore_suppliers(
    buyer_client: TestClient,
    admin_client: TestClient,
) -> None:
    # Buyers cannot add or delete suppliers.
    assert buyer_client.post("/api/admin/suppliers", json={"name": "Нелегальный"}).status_code == 403
    assert buyer_client.delete("/api/admin/suppliers/bakery").status_code == 403

    # Admin creates a custom supplier -> visible immediately in /api/catalog and /api/search.
    created = admin_client.post(
        "/api/admin/suppliers",
        json={
            "name": "Ферма Юг",
            "city": "Краснодар",
            "categories": ["Овощи и зелень"],
            "regions": ["Москва"],
            "products": ["Томаты розовые"],
            "minimum": "от 10 000 ₽",
            "website": "ferma-yug.example",
            "sourceNote": "Проверено менеджером",
        },
    )
    assert created.status_code == 201
    custom_id = created.json()["id"]
    assert created.json()["acquisition"] == "manual"
    assert created.json()["website"] == "https://ferma-yug.example"

    catalog_ids = [row["id"] for row in buyer_client.get("/api/catalog").json()["suppliers"]]
    assert custom_id in catalog_ids
    assert buyer_client.get("/api/search", params={"q": "Ферма Юг"}).json()["total"] == 1

    # Deleting a custom supplier removes it permanently.
    deleted = admin_client.delete(f"/api/admin/suppliers/{custom_id}")
    assert deleted.status_code == 200
    assert deleted.json()["action"] == "deleted"
    assert custom_id not in [row["id"] for row in buyer_client.get("/api/catalog").json()["suppliers"]]

    # Deleting a scraped supplier hides it, and admin can restore it cleanly.
    hidden = admin_client.delete("/api/admin/suppliers/bakery")
    assert hidden.status_code == 200
    assert hidden.json()["action"] == "hidden"
    assert "bakery" not in [row["id"] for row in buyer_client.get("/api/catalog").json()["suppliers"]]
    assert [row["supplierId"] for row in admin_client.get("/api/admin/hidden-suppliers").json()] == ["bakery"]

    restored = admin_client.post("/api/admin/suppliers/bakery/restore")
    assert restored.status_code == 200
    assert restored.json()["restored"] is True
    assert "bakery" in [row["id"] for row in buyer_client.get("/api/catalog").json()["suppliers"]]
