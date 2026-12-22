"""Existing subscription expiry is a compare-and-set guard for adding days."""
import json
import time
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest

from test_restore_integration import installed, seed
from test_telegram_api import BASE, HEADERS, admin

NOW = 1_800_000_045
DAY = 86400
EXPIRY = NOW + 2 * DAY + 23456
PROFILE = "G" * 43
EXTEND = {"add_days": 11, "expected_profile": PROFILE, "renew_from": EXPIRY}
PATH = "/api/users/alice/extend"


@pytest.fixture
def account(installed):
    from test_devices_customers import CustomerTests

    h = installed
    commands = CustomerTests()
    commands.commands = []
    h.run = commands.fake_run
    seed(h, "alice")
    h.time = SimpleNamespace(**vars(time))
    h.time.time = lambda: NOW
    meta = h.load_meta()
    meta["users"]["alice"].update(profile_token=PROFILE, expires_at=EXPIRY)
    h.save_meta(meta)
    return h


def extend(h, **opts):
    return h.locked_action({"op": "extend_expiry", "username": "alice", **EXTEND, **opts})


def test_extend_preserves_time_of_day_and_simultaneous_submit_applies_once(account):
    h = account
    assert "extend_expiry" in h.CUSTOMER_OPERATIONS
    before = h.load_meta()["users"]["alice"]
    limits = h.USER_CONFIG_DIR / "alice"
    limits.write_text("max-same-clients = 10\nroute = 192.0.2.0/24\n")
    files = [h.PASSWD, limits]
    original = [p.read_bytes() for p in files]

    def submit():
        try:
            extend(h)
            return "OK"
        except ValueError as exc:
            return str(exc)

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: submit(), range(2)))
    assert sorted(results) == ["OK", "Subscription changed. Refresh the customer list."]
    assert h.load_meta()["users"]["alice"] == dict(before, expires_at=EXPIRY + 11 * DAY, updated_at=NOW)
    assert [p.read_bytes() for p in files] == original


@pytest.mark.parametrize("old_status", ["expired", "active", "disabled"])
def test_elapsed_term_starts_at_save_time_without_undoing_admin_pause(account, old_status):
    h = account
    meta = h.load_meta()
    if old_status != "active":
        h.disable_entry("alice", meta, old_status)
    meta["users"]["alice"]["expires_at"] = NOW - 30 * DAY
    h.save_meta(meta)
    extend(h, renew_from=NOW - 30 * DAY, add_days=3650)
    row = h.load_meta()["users"]["alice"]
    assert row["expires_at"] == NOW + 3650 * DAY
    assert row["status"] == ("disabled" if old_status == "disabled" else "active")
    assert h.PASSWD.read_text().split(":")[-1].startswith("!") == (old_status == "disabled")


def test_paused_keeps_remaining_term_and_password_lock(account):
    h = account
    meta = h.load_meta()
    h.disable_entry("alice", meta, "disabled")
    h.save_meta(meta)
    credentials = h.PASSWD.read_bytes()
    extend(h, add_days=1)
    row = h.load_meta()["users"]["alice"]
    assert row["expires_at"] == EXPIRY + DAY and row["status"] == "disabled"
    assert h.PASSWD.read_bytes() == credentials


def test_unlimited_cannot_be_converted_by_old_dialog(account):
    h = account
    h.locked_action({"op": "set_expiry", "username": "alice", "expires_at": None})
    with pytest.raises(ValueError, match="Subscription changed"):
        extend(h)
    assert h.load_meta()["users"]["alice"]["expires_at"] is None


def test_renewal_restores_original_credentials_if_save_fails(account):
    h = account
    meta = h.load_meta()
    h.disable_entry("alice", meta, "expired")
    meta["users"]["alice"]["expires_at"] = NOW - 1
    h.save_meta(meta)
    files = [h.PASSWD, h.USER_CONFIG_DIR / "alice", h.META]
    before = [p.read_bytes() for p in files]
    with patch.object(h, "save_meta", side_effect=OSError("disk full")), pytest.raises(OSError):
        extend(h, renew_from=NOW - 1)
    assert [p.read_bytes() for p in files] == before


@pytest.mark.parametrize("bad", [
    {"add_days": 0}, {"add_days": True}, {"add_days": 1.5}, {"add_days": -1},
    {"add_days": 3651}, {"add_days": "3"}, {"add_days": None}, {"expires_at": NOW},
    {"days": 22}, {"renew_from": False}, {"renew_from": None}, {"renew_from": -1},
    {"expected_profile": None},
])
def test_bad_panel_and_helper_inputs_are_not_applied(admin, account, bad, monkeypatch):
    app, client = admin
    helper = Mock()
    monkeypatch.setattr(app, "helper", helper)
    response = client.post(PATH, base_url=BASE, headers=HEADERS, json={**EXTEND, **bad})
    assert response.status_code == 400
    helper.assert_not_called()
    original = account.META.read_bytes()
    with pytest.raises(ValueError):
        extend(account, **bad)
    assert account.META.read_bytes() == original


def test_api_is_csrf_protected_and_rejects_replaced_accounts_and_stale_terms(admin, account, monkeypatch):
    app, client = admin
    monkeypatch.setattr(app, "helper", account.locked_action)

    def send(**params):
        return client.post(PATH, base_url=BASE, headers=HEADERS, json={**EXTEND, **params})

    assert client.post(PATH, base_url=BASE, json=EXTEND).status_code == 400
    assert client.post("/api/users/alice/expiry", base_url=BASE, json=EXTEND, headers=HEADERS).status_code == 400
    assert send(expected_profile="V" * 43).get_json()["code"] == "customer_changed"
    assert send(add_days=3650).get_json()["code"] == "expiry_range"
    assert account.load_meta()["users"]["alice"]["expires_at"] == EXPIRY
    assert send().status_code == 200
    stale = send()
    assert stale.status_code == 409 and stale.get_json()["code"] == "expiry_changed"
    assert account.load_meta()["users"]["alice"]["expires_at"] == EXPIRY + 11 * DAY


def test_audit_uses_actual_added_days_without_credentials(admin, monkeypatch):
    app, client = admin
    run = Mock(return_value=SimpleNamespace(stdout=json.dumps({"ok": True, "data": {}}), returncode=0))
    monkeypatch.setattr(app.subprocess, "run", run)
    assert client.post(PATH, base_url=BASE, headers=HEADERS, json=EXTEND).status_code == 200
    assert json.loads(run.call_args.kwargs["input"]) == {**EXTEND, "op": "extend_expiry", "username": "alice"}
    event, = app.recent_events()
    assert "+11 gün" in event["detail"] and PROFILE not in str(event)
