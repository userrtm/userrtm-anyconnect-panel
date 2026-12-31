"""Keep agent traffic independent of stale or slow external release checks."""
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from admin_fixture import bind_admin_session
from test_restore_integration import load_module

BASE = "https://panel.example.test"
KEY = "a" * 24 + "." + "b" * 43


@pytest.fixture
def web(tmp_path, monkeypatch):
    monkeypatch.setenv("PANEL_DB", str(tmp_path / "panel.db"))
    monkeypatch.setenv("PANEL_SECRET_KEY", "isolated-panel-test")
    module = load_module("resilience_panel", "app.py")
    # Keep this test's inter-process guard separate from other test runners.
    module.VERSION_FILE = tmp_path / "VERSION"
    module.VERSION_FILE.write_text(module.PANEL_VERSION)
    # Keep one cache interval, even when the suite runs on a quarter hour.
    module.time = SimpleNamespace(time=lambda: 1_800_000_100, monotonic=module.time.monotonic)
    module.read_status = lambda: {"phase": "failed", "stage": "rollback"}
    module.latest_release = Mock(return_value="1.9.4")
    module.helper = Mock(return_value={"ok": True})
    return module


def authenticated(web):
    client = web.app.test_client()
    with client.session_transaction(base_url=BASE) as cookie:
        bind_admin_session(web, cookie, "manager", csrf="fixture")
    return client


def test_second_worker_keeps_serving_while_release_check_is_stalled(web):
    second = load_module("resilience_second_worker", "app.py")
    second.time = web.time
    second.VERSION_FILE, second.read_status = web.VERSION_FILE, web.read_status
    second.latest_release = Mock(return_value="1.9.5")
    second.helper = Mock(return_value={"revision": "current"})
    first, other = authenticated(web), authenticated(second)
    entered, finish = Event(), Event()

    def stalled():
        entered.set()
        assert finish.wait(5)
        return "1.9.4"

    web.latest_release.side_effect = stalled
    with ThreadPoolExecutor(max_workers=1) as requests:
        pending = requests.submit(first.get, "/api/update", base_url=BASE)
        try:
            assert entered.wait(3)
            result = other.get("/api/update", base_url=BASE).json
            assert not result["available"] and result["latest"] is None and result["checked_at"] == 0
            assert result["status"] == web.read_status()
            second.latest_release.assert_not_called()
            assert other.get("/_local_health", base_url=BASE).status_code == 200
            sync = second.app.test_client().post("/api/nodes/sync", base_url=BASE,
                headers={"Authorization": "Bearer " + KEY}, json={"revision": "current"})
            assert sync.status_code == 200 and sync.json == {"revision": "current"}
        finally:
            finish.set()
        assert pending.result(timeout=3).json["latest"] == "1.9.4"
    # Lock contention must not become a 15-minute negative cache.
    assert other.get("/api/update", base_url=BASE).json["latest"] == "1.9.5"
    second.latest_release.assert_called_once_with()


def test_stalled_lookup_has_one_budget_and_cannot_authorize_node_update(web, monkeypatch):
    client = authenticated(web)
    entered, finish = Event(), Event()
    monkeypatch.setattr(web, "RELEASE_WAIT_SECONDS", 0.02, raising=False)

    def delayed():
        entered.set()
        assert finish.wait(5)
        return "1.9.4"

    web.latest_release.side_effect = delayed
    with ThreadPoolExecutor(max_workers=1) as requests:
        request = requests.submit(client.get, "/api/update", base_url=BASE)
        try:
            assert entered.wait(2)
            result = request.result(timeout=2).json
            assert result["latest"] is None and not result["available"] and not result["checked_at"]
            assert client.get("/api/update", base_url=BASE).json == result
            update = client.post("/api/nodes/" + "a" * 24 + "/update", base_url=BASE,
                                 headers={"X-CSRF-Token": "fixture"}, json={"version": "1.9.4"})
            assert update.status_code == 503
            web.helper.assert_not_called()
        finally:
            finish.set()
    # The slow verification finishes without blocking any subsequent requests.
    probe, _, _ = web._release_probe(int(web.time.time() // web.RELEASE_CACHE_SECONDS))
    assert probe.result(timeout=2)[0] == "1.9.4"
    ready = client.get("/api/update", base_url=BASE).json
    assert ready["latest"] == "1.9.4" and ready["available"] and ready["checked_at"]
    web.latest_release.assert_called_once_with()


def test_slow_check_respects_auth_manual_refresh_and_verification_failures(web):
    assert web.app.test_client().get("/api/update?refresh=1", base_url=BASE).status_code == 401
    web.latest_release.assert_not_called()
    client = authenticated(web)
    web.latest_release.side_effect = ["1.9.4", OSError("private failure"), "1.9.6"]
    assert client.get("/api/update", base_url=BASE).json["available"]
    failed = client.get("/api/update?refresh=1", base_url=BASE)
    assert failed.json["latest"] is None and not failed.json["available"]
    assert failed.json["checked_at"] and "private failure" not in failed.text
    assert client.get("/api/update", base_url=BASE).json == failed.json
    assert client.get("/api/update?refresh=1", base_url=BASE).json["latest"] == "1.9.6"
    assert web.latest_release.call_count == 3


@pytest.mark.parametrize("route,op,key", [
    ("nodes/sync", "sync_node", KEY),
    ("nodes/usage", "node_usage", KEY),
    ("nodes/intent", "node_intent", KEY),
    ("nodes/admission", "node_admission", KEY),
    ("tunnel/sync", "tunnel_sync", "c" * 43),
])
def test_agent_lock_contention_is_transient_and_does_not_revoke_credentials(web, route, op, key):
    client = web.app.test_client()
    path = "/api/" + route
    web.helper.side_effect = [RuntimeError("busy " + key), {"retry": "ok"}, None]
    headers = {"Authorization": "Bearer " + key}
    failed = client.post(path, base_url=BASE, headers=headers, json={})
    assert failed.status_code == 503 and key not in failed.text
    assert web.helper.call_args.args[0]["op"] == op
    assert client.post(path, base_url=BASE, headers=headers, json={}).json == {"retry": "ok"}
    assert client.post(path, base_url=BASE, headers=headers, json={}).status_code == 401


@pytest.mark.parametrize("route", [
    "state", "customers", "telemetry", "nodes", "nodes/access",
    "tunnel", "tunnel-metrics", "tunnel-policy", "v1/health", "v1/network", "v1/customers",
])
def test_busy_poll_is_retryable_and_does_not_change_permissions(web, route, tmp_path, monkeypatch):
    path = "/api/" + route
    client, headers = authenticated(web), {}
    if route.startswith("v1/"):
        monkeypatch.delenv("PANEL_API_POLICY", raising=False)
        web.API_TOKEN_FILE = tmp_path / "test-token"
        web.API_TOKEN_FILE.write_text("test-seller")
        headers = {"Authorization": "Bearer test-seller"}
    assert web.app.test_client().get(path, base_url=BASE).status_code == 401
    web.helper.assert_not_called()
    web.helper.side_effect = [RuntimeError("Panel temporarily busy."), RuntimeError("Other error")]
    busy = client.get(path, base_url=BASE, headers=headers)
    assert busy.status_code == 503 and busy.headers["Retry-After"] == "2"
    assert busy.cache_control.no_store
    bad = client.get(path, base_url=BASE, headers=headers)
    assert bad.status_code == 400 and "Retry-After" not in bad.headers


@pytest.mark.parametrize("failure", [False, True])
def test_manual_retry_keeps_pending_and_returns_unseen_result_once(web, monkeypatch, failure):
    client = authenticated(web)
    entered, finish = Event(), Event()
    monkeypatch.setattr(web, "RELEASE_WAIT_SECONDS", 0.02)

    def release():
        if web.latest_release.call_count > 1:
            return "1.9.7"
        entered.set()
        assert finish.wait(5)
        if failure:
            raise OSError("private network error")
        return "1.9.5"

    web.latest_release.side_effect = release
    manual = "/api/update?refresh=1"
    interval = int(web.time.time() // web.RELEASE_CACHE_SECONDS)
    try:
        assert client.get(manual, base_url=BASE).json["checked_at"] == 0
        assert entered.wait(2)
        original = web._release_probe(interval)[0]
        for _ in range(3):
            assert client.get(manual, base_url=BASE).json["checked_at"] == 0
            assert web._release_probe(interval)[0] is original
    finally:
        finish.set()
    original.result(timeout=2)
    # A Node request must not consume the result intended for the operator.
    reply = client.post("/api/nodes/" + "a" * 24 + "/update", base_url=BASE,
                        headers={"X-CSRF-Token": "fixture"}, json={"version": "1.9.4"})
    assert reply.status_code == (503 if failure else 409)
    web.helper.assert_not_called()
    first = client.get(manual, base_url=BASE)
    assert first.json["checked_at"] and first.json["status"] == web.read_status()
    assert first.json["latest"] == (None if failure else "1.9.5")
    assert first.json["available"] is not failure
    assert "private network error" not in first.text
    web.latest_release.assert_called_once_with()
    monkeypatch.setattr(web, "RELEASE_WAIT_SECONDS", 2)
    assert client.get(manual, base_url=BASE).json["latest"] == "1.9.7"
    assert web.latest_release.call_count == 2
