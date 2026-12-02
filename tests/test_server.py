"""Pytest coverage for snapshot refresh, search boundaries, health, and CORS."""

from __future__ import annotations

import fcntl
import subprocess
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient
from server import app as app_module
from server import refresh, state

from .conftest import sample_catalog, sample_discovery, write_seeds


def test_partial_refresh_retains_failed_stage_and_records_other_change(tmp_path: Path) -> None:
    directory = tmp_path / "state"
    seeds = write_seeds(tmp_path / "seeds")

    def runner(part: str, work: Path, current: dict) -> dict:
        if part == "discovery":
            raise subprocess.TimeoutExpired("discover", 420)
        return sample_catalog("Новая пекарня")

    assert refresh.refresh(directory, seeds, runner=runner) == 1
    saved = state.load(directory)
    assert saved["catalog"]["suppliers"][0]["name"] == "Новая пекарня"
    assert saved["discovery"] == sample_discovery()
    assert saved["attempts"][-1]["status"] == "partial"
    assert "420" in saved["attempts"][-1]["stages"]["discovery"]["reason"]
    assert saved["lastSuccessfulAt"] is None


def test_complete_then_both_failed_keeps_last_good_and_history(tmp_path: Path) -> None:
    directory = tmp_path / "state"
    seeds = write_seeds(tmp_path / "seeds")

    def success(part: str, work: Path, current: dict) -> dict:
        return sample_catalog("Сохранённая пекарня") if part == "catalog" else sample_discovery()

    assert refresh.refresh(directory, seeds, runner=success, sources_only=True) == 0
    good = state.load(directory)
    assert good["lastSuccessfulAt"] is not None
    with patch("sys.stderr"):
        assert refresh.refresh(directory, seeds, runner=lambda *_: {}, sources_only=True) == 1
    after = state.load(directory)
    assert after["catalog"] == good["catalog"]
    assert after["discovery"] == good["discovery"]
    assert [attempt["status"] for attempt in after["attempts"]] == ["ok", "failed"]
    assert after["lastSuccessfulAt"] == good["lastSuccessfulAt"]


def test_source_partial_keeps_own_date_and_does_not_count_as_full_success(tmp_path: Path) -> None:
    directory = tmp_path / "state"
    seeds = write_seeds(tmp_path / "seeds")
    partial = sample_catalog()
    partial["quality"] = {"status": "partial", "stale": 1}
    partial["suppliers"][0].update(sourceStatus="stale", checkedAt="2026-01-02")

    code = refresh.refresh(
        directory,
        seeds,
        runner=lambda part, *_: partial if part == "catalog" else sample_discovery(),
        sources_only=True,
    )
    assert code == 1
    saved = state.load(directory)
    assert saved["catalog"]["suppliers"][0]["checkedAt"] == "2026-01-02"
    assert saved["attempts"][-1]["stages"]["catalog"]["status"] == "partial"


def test_writer_lock_refuses_competing_run_and_recovers_interrupted_attempt(tmp_path: Path) -> None:
    directory = tmp_path / "state"
    seeds = write_seeds(tmp_path / "seeds")
    directory.mkdir()
    with (directory / "refresh.lock").open("a+b") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        assert refresh.refresh(directory, seeds, runner=lambda *_: pytest.fail("duplicate")) == 75
    assert not (directory / "state.json").exists()
    before = state.load(directory, seeds)
    before["attempts"].append(
        {"startedAt": "2026-02-01T04:00:00+00:00", "finishedAt": None, "status": "running"}
    )
    state.write_json(directory / "state.json", before)
    refresh.refresh(
        directory,
        seeds,
        runner=lambda part, *_: sample_catalog() if part == "catalog" else sample_discovery(),
        sources_only=True,
    )
    attempts = state.load(directory)["attempts"]
    assert [item["status"] for item in attempts] == ["interrupted", "ok"]
    assert attempts[0]["finishedAt"] is None


def test_discovery_process_receives_durable_previous_and_fresh_catalog(tmp_path: Path) -> None:
    fresh = sample_catalog("Изменённый каталог")
    current = {"catalog": fresh, "discovery": sample_discovery()}
    work = tmp_path / "work"
    work.mkdir()

    def invoke(command: list[str], **opts: object) -> subprocess.CompletedProcess[str]:
        previous = Path(command[command.index("--previous") + 1])
        known = Path(command[command.index("--catalog") + 1])
        output = Path(command[command.index("--output") + 1])
        assert state.read_json(previous) == current["discovery"]
        assert state.read_json(known) == fresh
        assert output != previous
        assert opts["timeout"] == refresh.TIMEOUT
        state.write_json(output, sample_discovery())
        return subprocess.CompletedProcess(command, 0, "", "")

    with patch.object(subprocess, "run", side_effect=invoke):
        assert refresh.run_stage("discovery", work, current) == sample_discovery()


def test_success_without_new_catalog_file_is_rejected(tmp_path: Path) -> None:
    current = {"catalog": sample_catalog(), "discovery": sample_discovery()}
    work = tmp_path / "work"
    work.mkdir()
    with (
        patch.object(subprocess, "run", return_value=subprocess.CompletedProcess([], 0, "", "")),
        pytest.raises(ValueError, match="не записал"),
    ):
        refresh.run_stage("catalog", work, current)


def test_category_product_boundaries_cheese_and_paged_discovery(
    isolated_env: Path,
    buyer_client: TestClient,
) -> None:
    wholesale = sample_catalog()["suppliers"][0]
    wholesale.update(
        categories=["Орехи и сухофрукты", "Бакалея", "Молочная продукция"],
        products=["Гречка", "Макароны", "Орехи", "Сыры"],
        productsByCategory={
            "Орехи и сухофрукты": ["Орехи"],
            "Бакалея": ["Гречка", "Макароны"],
            "Молочная продукция": ["Сыры"],
        },
        description="Гречка и сыры в наличии",
    )
    saved = state.load(isolated_env)
    saved["catalog"]["suppliers"] = [wholesale]
    saved["discovery"]["candidates"][0].update(wholesale, originRegion="Республика Татарстан")
    state.write_json(isolated_env / "state.json", saved)
    app_module.load_revision.cache_clear()

    for endpoint in ("/api/search", "/api/discovery/search"):
        for param in ("product", "q"):
            for word in ("Гречка", "Макароны"):
                assert (
                    buyer_client.get(endpoint, params={"category": "Орехи и сухофрукты", param: word}).json()[
                        "total"
                    ]
                    == 0
                )
                assert (
                    buyer_client.get(endpoint, params={"category": "Бакалея", param: word}).json()["total"]
                    == 1
                )
            assert buyer_client.get(endpoint, params={param: "сыр"}).json()["total"] == 1

    assert buyer_client.get("/api/discovery/search", params={"q": "Татарстан"}).json()["total"] == 1
    filtered = buyer_client.get(
        "/api/discovery/search", params={"city": "Казань", "level": "profile", "q": "сыр"}
    ).json()
    assert [row["name"] for row in filtered["candidates"]] == ["Пекарня"]
    page = buyer_client.get("/api/discovery/search", params={"limit": 1, "offset": 1}).json()
    assert (page["total"], page["candidates"][0]["id"]) == (2, "second")
    assert buyer_client.get("/api/discovery/search", params={"offset": 9}).json()["candidates"] == []
    assert (
        buyer_client.get("/api/discovery/search", params={"level": "index", "q": "сыр"}).json()["total"] == 0
    )
    assert buyer_client.get("/api/discovery/search", params={"q": "пробиотики"}).json()["total"] == 1
    assert (
        buyer_client.get("/api/discovery/search", params={"q": "пробиотики", "category": "Сырьё"}).json()[
            "total"
        ]
        == 0
    )
    for bad in ({"limit": 201}, {"offset": -1}, {"level": "fake"}):
        assert buyer_client.get("/api/discovery/search", params=bad).status_code == 422


def test_live_filters_health_cors_and_damaged_state(
    isolated_env: Path,
    buyer_client: TestClient,
) -> None:
    health = buyer_client.get("/healthz")
    assert health.status_code == 200
    assert health.json()["ready"] is True
    assert health.json()["authRequired"] is True

    assert buyer_client.get("/api/catalog").json() == sample_catalog()
    assert buyer_client.get("/api/discovery").json() == sample_discovery()
    assert (
        buyer_client.get(
            "/api/search",
            params={"q": "пекар", "product": "чай чер", "city": "Казань", "region": "Самара"},
        ).json()["total"]
        == 1
    )
    assert buyer_client.get("/api/search", params={"category": "Хлеб", "product": "чай"}).json()["total"] == 0
    assert buyer_client.get("/api/search", params={"city": "Самара"}).json()["total"] == 0

    status_data = buyer_client.get("/api/status").json()
    assert status_data["counts"]["products"] == 2
    assert status_data["counts"]["discoveryProfiles"] == 1
    assert status_data["schedule"]["nextAt"] is None
    assert status_data["lastAttempt"] is None
    assert buyer_client.get("/runtime-config.json").json() == {"apiBase": "./api"}
    assert "text/html" in buyer_client.get("/").headers["content-type"]

    allowed = buyer_client.get("/api/status", headers={"Origin": "https://horcag.github.io"})
    assert allowed.headers.get("access-control-allow-origin") == "https://horcag.github.io"
    foreign = buyer_client.get("/api/status", headers={"Origin": "https://other.invalid"})
    assert foreign.headers.get("access-control-allow-origin") is None

    assert buyer_client.get("/api/search", params={"q": "a" * 221}).status_code == 422
    assert buyer_client.post("/api/catalog").status_code == 405

    saved = state.load(isolated_env)
    saved["attempts"].append({"startedAt": state.now(), "status": "running", "stages": {}})
    state.write_json(isolated_env / "state.json", saved)
    app_module.load_revision.cache_clear()
    with (isolated_env / "refresh.lock").open("a+b") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        assert buyer_client.get("/api/status").json()["state"] == "running"
    assert buyer_client.get("/api/status").json()["state"] == "interrupted"

    (isolated_env / "state.json").write_text("{", encoding="utf-8")
    app_module.load_revision.cache_clear()
    for path in ("/healthz", "/api/catalog", "/api/status"):
        assert buyer_client.get(path).status_code == 503
