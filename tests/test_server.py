import fcntl
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from contextlib import contextmanager
from importlib.util import find_spec
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from server import refresh, state


def catalog(name="Пекарня"):
    return {"updatedAt": "2026-02-01", "suppliers": [{
        "id": "bakery", "name": name, "city": "Казань", "categories": ["Хлеб", "Напитки"],
        "products": ["Батон нарезной", "Чай чёрный"],
        "productsByCategory": {"Хлеб": ["Батон нарезной"], "Напитки": ["Чай чёрный"]},
        "regions": ["Самара"],
    }]}


def discovery():
    candidate = {**catalog()["suppliers"][0], "id": "candidate", "level": "profile"}
    return {"updatedAt": "2026-02-01", "candidates": [
        candidate, {"id": "second", "name": "Поставка сырья", "city": None, "level": "index",
                    "categories": ["Сырьё"], "regions": [], "products": ["Молочное сырьё"],
                    "descriptionTerms": ["пробиотики"]},
    ]}


def seeds(folder):
    folder.mkdir()
    state.write_json(folder / "catalog.json", catalog())
    state.write_json(folder / "discovery.json", discovery())
    return folder


class RefreshTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        base = Path(self.temp.name)
        self.directory = base / "state"
        self.seeds = seeds(base / "seeds")

    def run_refresh(self, function):
        return refresh.refresh(self.directory, self.seeds, runner=function)

    def test_partial_refresh_retains_failed_stage_and_records_other_change(self):
        def runner(part, work, current):
            if part == "discovery":
                raise subprocess.TimeoutExpired("discover", 420)
            return catalog("Новая пекарня")

        self.assertEqual(self.run_refresh(runner), 1)
        saved = state.load(self.directory)
        self.assertEqual(saved["catalog"]["suppliers"][0]["name"], "Новая пекарня")
        self.assertEqual(saved["discovery"], discovery())
        self.assertEqual(saved["attempts"][-1]["status"], "partial")
        self.assertIn("420", saved["attempts"][-1]["stages"]["discovery"]["reason"])
        self.assertIsNone(saved["lastSuccessfulAt"])

    def test_complete_then_both_failed_keeps_last_good_and_history_after_restart(self):
        def success(part, work, current):
            return catalog("Сохранённая пекарня") if part == "catalog" else discovery()

        self.assertEqual(self.run_refresh(success), 0)
        good = state.load(self.directory)
        self.assertIsNotNone(good["lastSuccessfulAt"])
        with patch("sys.stderr"):
            self.assertEqual(self.run_refresh(lambda *_: {}), 1)
        after = state.load(self.directory)
        self.assertEqual(after["catalog"], good["catalog"])
        self.assertEqual(after["discovery"], good["discovery"])
        self.assertEqual([attempt["status"] for attempt in after["attempts"]], ["ok", "failed"])
        self.assertEqual(after["lastSuccessfulAt"], good["lastSuccessfulAt"])

    def test_source_partial_keeps_own_date_and_does_not_count_as_full_success(self):
        partial = catalog()
        partial["quality"] = {"status": "partial", "stale": 1}
        partial["suppliers"][0].update(sourceStatus="stale", checkedAt="2026-01-02")
        self.assertEqual(self.run_refresh(lambda part, *_: partial if part == "catalog" else discovery()), 1)
        saved = state.load(self.directory)
        self.assertEqual(saved["catalog"]["suppliers"][0]["checkedAt"], "2026-01-02")
        self.assertEqual(saved["attempts"][-1]["stages"]["catalog"]["status"], "partial")

    def test_writer_lock_refuses_competing_run_and_recovers_interrupted_attempt(self):
        self.directory.mkdir()
        with (self.directory / "refresh.lock").open("a+b") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            self.assertEqual(self.run_refresh(lambda *_: self.fail("duplicate launched")), 75)
        self.assertFalse((self.directory / "state.json").exists())
        before = state.load(self.directory, self.seeds)
        before["attempts"].append({"startedAt": "2026-02-01T04:00:00+00:00", "finishedAt": None, "status": "running"})
        state.write_json(self.directory / "state.json", before)
        self.run_refresh(lambda part, *_: catalog() if part == "catalog" else discovery())
        attempts = state.load(self.directory)["attempts"]
        self.assertEqual([item["status"] for item in attempts], ["interrupted", "ok"])
        self.assertIsNone(attempts[0]["finishedAt"])

    def test_discovery_process_receives_durable_previous_and_fresh_verified_catalog(self):
        fresh = catalog("Изменённый каталог")
        current = {"catalog": fresh, "discovery": discovery()}
        with tempfile.TemporaryDirectory() as work:
            def invoke(command, **opts):
                previous = Path(command[command.index("--previous") + 1])
                known = Path(command[command.index("--catalog") + 1])
                output = Path(command[command.index("--output") + 1])
                self.assertEqual(state.read_json(previous), current["discovery"])
                self.assertEqual(state.read_json(known), fresh)
                self.assertNotEqual(output, previous)
                self.assertEqual(opts["timeout"], refresh.TIMEOUT)
                state.write_json(output, discovery())
                return subprocess.CompletedProcess(command, 0, "", "")

            with patch.object(subprocess, "run", side_effect=invoke):
                self.assertEqual(refresh.run_stage("discovery", Path(work), current), discovery())

    def test_success_without_new_catalog_file_is_rejected(self):
        current = {"catalog": catalog(), "discovery": discovery()}
        with tempfile.TemporaryDirectory() as work, patch.object(
            subprocess, "run", return_value=subprocess.CompletedProcess([], 0, "", "")
        ), self.assertRaisesRegex(ValueError, "не записал"):
            refresh.run_stage("catalog", Path(work), current)


@contextmanager
def serve(directory):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        url = f"http://127.0.0.1:{sock.getsockname()[1]}"
        process = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "server.app:app", "--fd", str(sock.fileno()), "--log-level", "warning"],
            cwd=state.ROOT, pass_fds=(sock.fileno(),),
            env={**os.environ, "CATALOG_STATE_DIR": str(directory), "CATALOG_SYSTEMD_TIMER": "0",
                 "CATALOG_CORS_ORIGINS": "https://horcag.github.io"},
        )
        try:
            for _ in range(100):
                if process.poll() is not None:
                    raise RuntimeError(f"Uvicorn exited {process.returncode}")
                try:
                    with urlopen(url + "/runtime-config.json", timeout=1):
                        break
                except (URLError, TimeoutError):
                    time.sleep(.05)
            else:
                raise RuntimeError("Uvicorn readiness timed out")
            yield url
        finally:
            process.terminate()
            process.wait(timeout=10)


@unittest.skipUnless(find_spec("fastapi") and find_spec("uvicorn"), "install requirements/runtime.txt for HTTP checks")
class HttpTests(unittest.TestCase):
    def test_category_product_boundaries_cheese_and_paged_discovery(self):
        wholesale = catalog()["suppliers"][0]
        wholesale.update(categories=["Орехи и сухофрукты", "Бакалея", "Молочная продукция"],
                         products=["Гречка", "Макароны", "Орехи", "Сыры"],
                         productsByCategory={"Орехи и сухофрукты": ["Орехи"], "Бакалея": ["Гречка", "Макароны"],
                                             "Молочная продукция": ["Сыры"]}, description="Гречка и сыры в наличии")
        with tempfile.TemporaryDirectory() as folder:
            directory = Path(folder)
            saved = state.load(directory, seeds(directory / "seeds"))
            saved["catalog"]["suppliers"] = [wholesale]
            saved["discovery"]["candidates"][0].update(wholesale, originRegion="Республика Татарстан")
            state.write_json(directory / "state.json", saved)
            with serve(directory) as url:
                def query(endpoint, **fields):
                    with urlopen(url + endpoint + "?" + urlencode(fields), timeout=2) as reply:
                        return json.load(reply)

                for endpoint in ("/api/search", "/api/discovery/search"):
                    for param in ("product", "q"):
                        for word in ("Гречка", "Макароны"):
                            self.assertEqual(query(endpoint, category="Орехи и сухофрукты", **{param: word})["total"], 0)
                            self.assertEqual(query(endpoint, category="Бакалея", **{param: word})["total"], 1)
                        self.assertEqual(query(endpoint, **{param: "сыр"})["total"], 1)
                self.assertEqual(query("/api/discovery/search", q="Татарстан")["total"], 1)
                filtered = query("/api/discovery/search", city="Казань", level="profile", q="сыр")
                self.assertEqual([row["name"] for row in filtered["candidates"]], ["Пекарня"])
                page = query("/api/discovery/search", limit=1, offset=1)
                self.assertEqual((page["total"], page["candidates"][0]["id"]), (2, "second"))
                self.assertEqual(query("/api/discovery/search", offset=9)["candidates"], [])
                self.assertEqual(query("/api/discovery/search", level="index", q="сыр")["total"], 0)
                self.assertEqual(query("/api/discovery/search", q="пробиотики")["total"], 1)
                self.assertEqual(query("/api/discovery/search", q="пробиотики", category="Сырьё")["total"], 0)
                for bad in ({"limit": 201}, {"offset": -1}, {"level": "fake"}):
                    with self.assertRaises(HTTPError) as error:
                        query("/api/discovery/search", **bad)
                    self.assertEqual(error.exception.code, 422)

    def test_live_filters_health_cors_static_and_read_only(self):
        with tempfile.TemporaryDirectory() as folder:
            directory = Path(folder)
            saved = state.load(directory, seeds(directory / "seeds"))
            state.write_json(directory / "state.json", saved)
            with serve(directory) as url:
                def get(path, **params):
                    full = url + path + ("?" + urlencode(params) if params else "")
                    with urlopen(full, timeout=2) as reply:
                        return json.load(reply)

                self.assertTrue(get("/healthz")["ready"])
                self.assertEqual(get("/api/catalog"), saved["catalog"])
                self.assertEqual(get("/api/discovery"), discovery())
                self.assertEqual(get("/api/search", q="пекар", product="чай чер", city="Казань", region="Самара")["total"], 1)
                self.assertEqual(get("/api/search", category="Хлеб", product="чай")["total"], 0)
                self.assertEqual(get("/api/search", city="Самара")["total"], 0)
                status = get("/api/status")
                self.assertEqual(status["counts"]["products"], 2)
                self.assertEqual(status["counts"]["discoveryProfiles"], 1)
                self.assertIsNone(status["schedule"]["nextAt"])
                self.assertIsNone(status["lastAttempt"])
                self.assertEqual(get("/runtime-config.json"), {"apiBase": "./api"})
                with urlopen(url + "/", timeout=2) as page:
                    self.assertIn("text/html", page.headers["Content-Type"])
                for origin, expected in [("https://horcag.github.io", "https://horcag.github.io"), ("https://other.invalid", None)]:
                    with urlopen(Request(url + "/api/status", headers={"Origin": origin}), timeout=2) as response:
                        self.assertEqual(response.headers.get("Access-Control-Allow-Origin"), expected)
                for path, method, expected in [("/api/search?q=" + "a" * 221, "GET", 422), ("/api/catalog", "POST", 405),
                                               ("/state.json", "GET", 404)]:
                    with self.assertRaises(HTTPError) as error:
                        urlopen(Request(url + path, method=method), timeout=2)
                    self.assertEqual(error.exception.code, expected)
                saved["attempts"].append({"startedAt": state.now(), "status": "running", "stages": {}})
                state.write_json(directory / "state.json", saved)
                with (directory / "refresh.lock").open("a+b") as lock:
                    fcntl.flock(lock, fcntl.LOCK_EX)
                    self.assertEqual(get("/api/status")["state"], "running")
                self.assertEqual(get("/api/status")["state"], "interrupted")
                # An actual damaged durable state must not appear as a fresh seed.
                (directory / "state.json").write_text("{")
                for path in ("/healthz", "/api/catalog", "/api/status"):
                    with self.assertRaises(HTTPError) as error:
                        get(path)
                    self.assertEqual(error.exception.code, 503)
