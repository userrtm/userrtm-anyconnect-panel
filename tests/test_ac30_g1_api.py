"""G1: offline Seller and admin requests through the real Flask authorization boundary."""
import io
import json
from contextlib import redirect_stdout
from hashlib import sha256
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from admin_fixture import bind_admin_session
from test_customer_integrity import customer, installed
from test_restore_integration import load_module

BASE = "https://panel.example.test"
ROOT = "/api/v1/customers"
SHARED = "fixture-shared"
OTHER = "fixture-other-" + "0" * 36
ADMIN = {"X-CSRF-Token": "csrf-fixture"}
CREDENTIAL = {"username": "demo", "password": "only in test fixture", "days": 7, "max_same_clients": 2}


def bearer(token=SHARED):
    return {"Authorization": "Bearer " + token}


@pytest.fixture
def web(customer, monkeypatch, tmp_path):
    h = customer
    monkeypatch.setenv("PANEL_DB", str(h.PANEL_DATABASE))
    monkeypatch.setenv("PANEL_SECRET_KEY", "local-session")
    monkeypatch.delenv("PANEL_API_POLICY", raising=False)
    w = load_module("ac30_g1_seller", "app.py")
    w.app.testing = True
    w.API_TOKEN_FILE = tmp_path / "api-token"
    w.API_TOKEN_FILE.write_text(SHARED + "\n")
    w.client = w.app.test_client()
    w.host = h
    h.NETWORK.write_text(json.dumps({"primary_host": "vpn.example.test", "subscription_base_url": BASE}))
    h.sys.argv = ["helper"]
    h.sys.stderr = io.StringIO()

    def local_run(args, **kw):
        assert args == ["sudo", "-n", w.HELPER]
        h.sys.stdin = io.StringIO(kw["input"])
        stream = io.StringIO()
        try:
            with redirect_stdout(stream):
                h.main()
        except ValueError as exc:
            return SimpleNamespace(returncode=1, stdout=json.dumps({"ok": False, "error": str(exc)}))
        return SimpleNamespace(returncode=0, stdout=stream.getvalue())

    w.runner = Mock(side_effect=local_run)
    w.subprocess = SimpleNamespace(run=w.runner, TimeoutExpired=w.subprocess.TimeoutExpired)
    return w


def bind(w):
    with w.client.session_transaction(base_url=BASE) as cookie:
        bind_admin_session(w, cookie, "manager", ADMIN["X-CSRF-Token"])


def create(w, headers=None):
    response = w.client.post(ROOT, base_url=BASE, headers=headers or bearer(), json=CREDENTIAL)
    assert response.status_code == 201
    assert "setup_token" not in response.json and "password" not in response.json
    assert response.json["profile_url"].endswith("/" + response.json["profile_token"] + ".xml")
    return response.json["profile_token"]


def policy(monkeypatch, *scopes):
    monkeypatch.setenv("PANEL_API_POLICY", json.dumps({
        "batch": {"sha256": sha256(OTHER.encode()).hexdigest(), "scopes": scopes}
    }))


@pytest.mark.parametrize("seller", [False, True])
def test_delete_and_replay_through_cookie_and_bearer(web, seller):
    bind(web)
    path, headers = (ROOT + "/demo", bearer()) if seller else ("/api/users/demo", ADMIN)

    def remove(token):
        return web.client.delete(path, base_url=BASE, headers=headers, json={"expected_profile": token})

    old = create(web)
    assert remove(old).status_code == 200
    assert bool(web.host.load_meta().get("management81", {}).get("trash")) is not seller
    assert remove(old).status_code == 409
    current = create(web)
    assert current != old
    stale = remove(old)
    assert stale.status_code == 409 and stale.json["code"] == "customer_changed"
    assert old not in stale.text and current not in stale.text
    assert web.host.load_meta()["users"]["demo"]["profile_token"] == current
    assert remove(current).status_code == 200
    actor = "api:shared" if seller else "manager"
    assert [row["actor"] for row in web.recent_events()] == [actor, "api:shared"] * 2
    assert all(value not in str(web.recent_events()) for value in (SHARED, old, current, CREDENTIAL["password"]))


@pytest.mark.parametrize("seller", [False, True])
def test_missing_identity_has_explicit_upgrade_path_and_never_uses_current_user(web, seller):
    bind(web)
    current = create(web)
    path, headers = (ROOT + "/demo", bearer()) if seller else ("/api/users/demo", ADMIN)
    web.runner.reset_mock()
    for body in (None, {}, {"force": True}, {"force": False}):
        res = web.client.delete(path, base_url=BASE, headers=headers, json=body)
        assert res.status_code == 428 and "expected_profile" in res.json["error"]
    for body in ({"expected_profile": None}, {"expected_profile": "short"},
                 {"expected_profile": current, "permanent": True}, {"op": "restart"}):
        assert web.client.delete(path, base_url=BASE, headers=headers, json=body).status_code == 400
    raw = '{"expected_profile":"wrong","expected_profile":"' + current + '"}'
    assert web.client.delete(path, base_url=BASE, headers=headers, data=raw,
                             content_type="application/json").status_code == 400
    web.runner.assert_not_called()
    assert web.client.delete(path, base_url=BASE, headers=headers,
                             json={"expected_profile": current}).status_code == 200


def test_seller_shared_key_preserves_customer_actions_and_ignores_actor_claims(web):
    bind(web)
    headers = {**bearer(), "X-Seller": "not-verified"}
    profile = create(web, headers)
    for endpoint, body in (("expiry", {"days": 5}), ("status", {"active": False}),
                           ("status", {"active": True}), ("limit", {"max_same_clients": 4}),
                           ("password", {"password": "new-credential"})):
        result = web.client.post(ROOT + "/demo/" + endpoint, base_url=BASE, headers=headers, json=body)
        assert result.status_code == 200
    assert "note" not in web.host.load_meta()["users"]["demo"]
    events = web.recent_events()
    assert len(events) == 6 and {event["actor"] for event in events} == {"api:shared"}
    assert all(v not in str(events) for v in (SHARED, profile, "new-credential", "not-verified"))
    assert web.client.post(ROOT, base_url=BASE, headers=headers,
                           json=dict(CREDENTIAL, seller="unverified")).status_code == 400


def test_shared_key_cannot_change_network_even_with_admin_cookie(web):
    bind(web)
    data = {"primary_host": "example.test"}
    assert web.client.post("/api/v1/network", headers=bearer(), base_url=BASE, json=data).status_code == 403
    web.runner.assert_not_called()
    assert web.client.post("/api/profile-settings", headers=ADMIN, base_url=BASE, json=data).status_code == 200
    assert web.recent_events()[0]["actor"] == "manager"


@pytest.mark.parametrize("path", ["/api/admin/password", "/api/profile-settings", "/api/restart",
                                  "/api/management81", "/api/users"])
def test_bearer_alone_cannot_act_as_panel_admin(web, path):
    response = web.client.post(path, headers=bearer(), base_url=BASE, json={})
    assert response.status_code in (400, 401, 403)
    web.runner.assert_not_called()


def test_explicit_scopes_are_checked_per_request_and_never_leak_credentials(web, monkeypatch):
    bind(web)
    policy(monkeypatch, "customers.create")
    profile = create(web, bearer(OTHER))
    web.runner.reset_mock()
    for path in ("/api/v1/health", "/api/v1/network", ROOT):
        assert web.client.get(path, base_url=BASE, headers=bearer(OTHER)).status_code == 403
    for path in ("/api/v1/network", *(ROOT + "/demo/" + op for op in ("password", "limit", "expiry", "status"))):
        assert web.client.post(path, base_url=BASE, headers=bearer(OTHER), json={}).status_code == 403
    assert web.client.delete(ROOT + "/demo", base_url=BASE, headers=bearer(OTHER),
                             json={"expected_profile": profile}).status_code == 403
    web.runner.assert_not_called()
    policy(monkeypatch, "customers.delete")
    assert web.client.delete(ROOT + "/demo", base_url=BASE, headers=bearer(OTHER),
                             json={"expected_profile": profile}).status_code == 200
    assert [event["actor"] for event in web.recent_events()] == ["api:batch", "api:batch"]
    assert OTHER not in str(web.recent_events()) and profile not in str(web.recent_events())


def test_network_writer_does_not_inherit_customer_or_helper_privileges(web, monkeypatch):
    policy(monkeypatch, "network.write")
    data = {"primary_host": "example.test"}
    for extra in ({"op": "restart"}, {"username": "private-value"}):
        assert web.client.post("/api/v1/network", headers=bearer(OTHER), base_url=BASE,
                               json=dict(data, **extra)).status_code == 400
    assert web.client.post(ROOT, headers=bearer(OTHER), base_url=BASE, json=CREDENTIAL).status_code == 403
    web.runner.assert_not_called()
    assert web.client.post("/api/v1/network", headers=bearer(OTHER), base_url=BASE, json=data).status_code == 200
    event, = web.recent_events()
    assert event["actor"] == "api:batch" and not event["detail"]


def test_shared_grants_can_be_narrowed_and_invalid_policy_never_grants_access(web, monkeypatch):
    monkeypatch.setenv("PANEL_API_POLICY", '{"shared":{"scopes":["customers.create"]}}')
    create(web)
    web.runner.reset_mock()
    assert web.client.post(ROOT + "/demo/password", headers=bearer(), base_url=BASE,
                           json={"password": "changed"}).status_code == 403
    for raw in ("", "[]", '{"shared":{"scopes":["unknown"]}}', '{"shared":{},"shared":{"scopes":[]}}',
                '{"shared":{"scopes":"customers.create"}}', '{"worker":{"sha256":null,"scopes":[]}}'):
        monkeypatch.setenv("PANEL_API_POLICY", raw)
        assert web.client.post(ROOT, headers=bearer(), base_url=BASE, json=CREDENTIAL).status_code == 503
    web.runner.assert_not_called()


def test_bad_bearer_and_cleartext_never_reach_helper(web):
    for token in ("", "wrong", "ü"):
        assert web.client.post(ROOT, base_url=BASE, headers=bearer(token), json=CREDENTIAL).status_code == 401
    assert web.client.post(ROOT, base_url=BASE.replace("https", "http"), headers=bearer(),
                           json=CREDENTIAL).status_code == 403
    web.runner.assert_not_called()


def test_delayed_seller_delete_cannot_remove_a_replacement_after_admin_deletion(web):
    bind(web)
    original = create(web)
    assert web.client.delete("/api/users/demo", base_url=BASE, headers=ADMIN,
                             json={"expected_profile": original}).status_code == 200
    replacement = create(web)
    assert original != replacement
    before = web.host.META.read_bytes(), web.host.PASSWD.read_bytes()
    delayed = web.client.delete(ROOT + "/demo", base_url=BASE, headers=bearer(),
                                json={"expected_profile": original})
    assert delayed.status_code == 409
    assert (web.host.META.read_bytes(), web.host.PASSWD.read_bytes()) == before
    assert len(web.recent_events()) == 3


def test_seller_health_list_network_and_read_only_key_keep_original_contract(web, monkeypatch):
    profile = create(web)
    row = web.host.load_meta()["users"]["demo"]
    web.host.add_service_state = lambda data: dict(data, service={"active": "active"})
    policy(monkeypatch, "health.read", "network.read", "customers.read")
    for headers in (bearer(), bearer(OTHER)):
        health = web.client.get("/api/v1/health", headers=headers, base_url=BASE)
        assert health.status_code == 200 and health.json["ok"] and health.json["version"] == web.PANEL_VERSION
        network = web.client.get("/api/v1/network", headers=headers, base_url=BASE)
        assert network.status_code == 200 and network.json["primary_host"] == "vpn.example.test"
        listing = web.client.get(ROOT, headers=headers, base_url=BASE)
        assert listing.status_code == 200 and listing.cache_control.no_store
        entry = next(c for c in listing.json["customers"] if c["username"] == "demo")
        assert entry["profile_url"] == BASE + "/customer-profile/" + profile + ".xml"
        for value in (SHARED, OTHER, row["setup_token"], CREDENTIAL["password"]):
            assert value not in listing.text + health.text + network.text
    web.runner.reset_mock()
    denied = web.client.post(ROOT, headers=bearer(OTHER), base_url=BASE, json=CREDENTIAL)
    assert denied.status_code == 403
    web.runner.assert_not_called()
    assert len(web.recent_events()) == 1


def test_privileged_dispatch_is_limited_even_if_a_route_requests_an_unrelated_action(web):
    with web.app.test_request_context(ROOT, base_url=BASE, headers=bearer()):
        def api_v1_customers():
            return web.helper({"op": "restart"})
        with pytest.raises(RuntimeError, match="not permitted"):
            web.api_token_required(api_v1_customers)()
    web.runner.assert_not_called()


def test_restore_and_purge_log_only_the_admin_and_nonsecret_item_id(web):
    bind(web)
    management = "/api/management81"
    for action in ("restore", "purge"):
        original = create(web)
        assert web.client.delete("/api/users/demo", base_url=BASE, headers=ADMIN,
                                 json={"expected_profile": original}).status_code == 200
        item, = web.host.load_meta()["management81"]["trash"]
        body = {"action": action, "id": item["id"]}
        if action == "restore":
            body["password"] = "restore only credential"
        assert web.client.post(management, base_url=BASE, headers=ADMIN, json=body).status_code == 200
        log = web.recent_events()
        assert log[0]["actor"] == "manager" and log[0]["detail"] == item["id"]
        assert original not in str(log) and "restore only credential" not in str(log)
        if action == "restore":
            restored = web.host.load_meta()["users"]["demo"]["profile_token"]
            assert restored != original
            assert web.client.delete(ROOT + "/demo", base_url=BASE, headers=bearer(),
                                     json={"expected_profile": restored}).status_code == 200
