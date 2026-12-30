"""Authenticated Seller requests and the real helper on disposable panel data."""
import json
import time
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from test_ac30_g1_api import (ADMIN, BASE, CREDENTIAL, OTHER, ROOT, bearer, bind, create, customer,
                              installed, policy, web)

DEALER = {"name": "  Örnek Bayi  ", "username": "ornek_bayi-73"}
PRIVATE = ("Örnek Bayi", DEALER["username"], "Oluşturan bayi")


def post(w, payload, headers=None):
    return w.client.post(ROOT, base_url=BASE, headers=headers or bearer(), json=payload)


def test_one_creation_writes_utc_note_only_to_admin_and_preserves_api_identity(web, monkeypatch):
    h = web.host
    policy(monkeypatch, "customers.create", "customers.read")
    h.time = SimpleNamespace(**vars(time))
    h.time.time = lambda: datetime(2026, 12, 28, 17, 18, 59, tzinfo=timezone.utc).timestamp()
    expected = "Oluşturan bayi — Örnek Bayi (ornek_bayi-73) · 28.12.2026 17.18 UTC"
    response = post(web, dict(CREDENTIAL, dealer=DEALER), bearer(OTHER))
    assert response.status_code == 201
    assert [json.loads(c.kwargs["input"])["op"] for c in web.runner.call_args_list] == ["network", "add_user"]
    created = h.load_meta()["users"]["demo"]
    token = response.json["profile_token"]
    assert created["profile_token"] == token and created["note"] == expected
    assert created["created_at"] == h.time.time() and "dealer" not in created
    assert response.json["profile_url"] == f"{BASE}/customer-profile/{token}.xml"
    event, = web.recent_events()
    assert event["actor"] == "api:batch"
    h.add_service_state = lambda data: dict(data, service={"active": "active"})
    listing = web.client.get(ROOT, base_url=BASE, headers=bearer(OTHER))
    profile = web.client.get(f"/customer-profile/{token}.xml", base_url=BASE)
    assert listing.status_code == profile.status_code == 200
    setup = h.locked_action({"op": "customer_setup", "token": created["setup_token"]})
    exposed = json.dumps([response.json, listing.json, event, setup], ensure_ascii=False) + profile.text
    assert not any(value in exposed for value in PRIVATE)
    assert not any(key in response.json for key in ("dealer", "note", "setup_token", "password"))
    bind(web)
    admin = web.client.get("/api/customers", base_url=BASE)
    assert admin.status_code == 200
    row, = [item for item in admin.json["users"] if item["username"] == "demo"]
    assert row["note"] == expected and row["profile_token"] == token
    _, backup = h.create_backup()
    bundle, manifest = h.validate_backup_archive(backup)
    with bundle:
        assert h.validate_backup_payload(bundle, manifest)["users"]["demo"]["note"] == expected


def test_renewal_manual_note_and_reused_name_are_independent(web):
    bind(web)
    created = post(web, dict(CREDENTIAL, dealer=DEALER))
    assert created.status_code == 201
    old = created.json["profile_token"]
    original = web.host.load_meta()["users"]["demo"]["note"]
    expiry = ROOT + "/demo/expiry"
    assert web.client.post(expiry, base_url=BASE, headers=bearer(), json={"days": 28}).status_code == 200
    assert web.host.load_meta()["users"]["demo"]["note"] == original
    assert web.client.post(expiry, base_url=BASE, headers=bearer(),
                           json={"days": 2, "dealer": DEALER}).status_code == 400
    note = {"expected_profile": old, "note": "Özel yönetici notu"}
    assert web.client.post("/api/users/demo/note", base_url=BASE, headers=ADMIN, json=note).status_code == 200
    assert post(web, dict(CREDENTIAL, dealer=dict(DEALER, username="other"))).status_code == 400
    assert web.client.post(expiry, base_url=BASE, headers=bearer(), json={"days": 7}).status_code == 200
    assert web.host.load_meta()["users"]["demo"]["note"] == note["note"]

    def delete(body):
        return web.client.delete(ROOT + "/demo", base_url=BASE, headers=bearer(), json=body)

    assert delete({"dealer": DEALER, "expected_profile": old}).status_code == 400
    assert delete({}).status_code == 428
    assert delete({"expected_profile": old}).status_code == 200
    assert not web.host.load_meta().get("management81", {}).get("trash")
    new = create(web, {**bearer(), "X-Seller": "not-a-dealer", "X-Dealer": "not-a-dealer"})
    assert new != old and delete({"expected_profile": old}).status_code == 409
    assert web.client.post("/api/users/demo/note", base_url=BASE, headers=ADMIN, json=note).status_code == 409
    replacement = web.host.load_meta()["users"]["demo"]
    assert replacement["profile_token"] == new and "note" not in replacement and "dealer" not in replacement


@pytest.mark.parametrize("dealer", [
    None, True, 23, "example", [], {}, {"name": "Example"}, {"username": "seller"},
    dict(DEALER, name="   "), dict(DEALER, name="u"*49), dict(DEALER, name="a\nb"),
    dict(DEALER, name="a\u202eb"), dict(DEALER, name=1), dict(DEALER, username=False),
    dict(DEALER, username=""), dict(DEALER, username="two words"), dict(DEALER, username="a"*33),
    dict(DEALER, password="unwanted-credential"), dict(DEALER, created_at=1),
])
def test_malformed_dealer_fails_before_customer_writes(web, dealer):
    response = post(web, dict(CREDENTIAL, dealer=dealer))
    assert response.status_code == 400 and "unwanted-credential" not in response.text
    web.runner.assert_not_called()
    with pytest.raises(ValueError):
        web.host.locked_action(dict(CREDENTIAL, dealer=dealer, op="add_user"))
    assert "demo" not in web.host.load_meta()["users"] and "demo" not in web.host.users_list()


def test_no_claim_can_grant_permissions_or_set_free_form_notes(web, monkeypatch):
    body = dict(CREDENTIAL, dealer=DEALER)
    policy(monkeypatch, "customers.read")
    assert post(web, body, bearer(OTHER)).status_code == 403
    assert post(web, body, bearer("wrong")).status_code == 401
    for extra in ({"seller": "other"}, {"note": "manual"}, {"op": "set_customer_note"},
                  {"expected_profile": "a"*43}, {"dealer_password": "unwanted"}):
        assert post(web, dict(body, **extra)).status_code == 400
    for raw in ('{"name":"A","name":"B","username":"u"}',
                '{"name":"A","username":"u","username":"v"}',
                '{"name":"A","username":"u"},"dealer":{"name":"B","username":"v"}'):
        data = json.dumps(CREDENTIAL)[:-1] + ',"dealer":' + raw + '}'
        assert web.client.post(ROOT, base_url=BASE, headers=bearer(), data=data,
                               content_type="application/json").status_code == 400
    web.runner.assert_not_called()


def test_dealer_note_failure_rolls_back_creation(customer):
    h = customer
    original = h.META.read_bytes(), h.PASSWD.read_bytes()

    def fail(meta):
        assert meta["users"]["demo"]["note"].startswith("Oluşturan bayi — Örnek Bayi")
        raise OSError("no space")

    with patch.object(h, "save_meta", side_effect=fail), pytest.raises(OSError, match="no space"):
        h.locked_action(dict(CREDENTIAL, op="add_user", dealer=DEALER))
    assert (h.META.read_bytes(), h.PASSWD.read_bytes()) == original
    assert not (h.USER_CONFIG_DIR / "demo").exists()
