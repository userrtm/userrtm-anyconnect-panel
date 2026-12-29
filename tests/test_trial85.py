"""One/two hour keys use the same second-precision deadline in every consumer."""
import time
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from test_access56 import Control, row
from test_customer_integrity import customer, installed, load_module
from test_telegram_api import BASE, HEADERS, admin

USER = {"username": "trial", "password": "unpublished-test-password"}


def create(client, **options):
    return client.post("/api/users", base_url=BASE, headers=HEADERS, json={**USER, **options})


@pytest.mark.parametrize("bad", [
    {"test_hours": x} for x in (None, True, False, 0, -1, 3, 1.0, "2", "", [1], {})
] + [
    {"test_hours": 1, "days": None}, {"test_hours": 1, "days": 1},
    {"test_hours": 2, "expires_at": None}, {"test_hours": 2, "expires_at": 2_000_000_000},
])
def test_invalid_or_mixed_duration_never_reaches_helper(admin, monkeypatch, bad):
    panel, client = admin
    helper = Mock()
    monkeypatch.setattr(panel, "helper", helper)
    assert create(client, **bad).status_code == 400
    helper.assert_not_called()


def test_hours_are_only_for_panel_creation(admin, tmp_path, monkeypatch):
    panel, client = admin
    helper = Mock()
    monkeypatch.setattr(panel, "helper", helper)
    monkeypatch.setattr(panel, "API_TOKEN_FILE", tmp_path / "api-token")
    panel.API_TOKEN_FILE.write_text("test-only")
    data = {**USER, "test_hours": 1}
    assert client.post("/api/users", base_url=BASE, json=data).status_code == 400
    assert client.post("/api/v1/customers", base_url=BASE, headers={"Authorization": "Bearer test-only"},
                       json=data).status_code == 400
    helper.assert_not_called()


@pytest.fixture
def local(admin, customer, monkeypatch):
    panel, client = admin
    h = customer
    # Keep the application clock after sign-in without changing the host or Flask cookie clock.
    h.time = SimpleNamespace(**vars(time))
    h.time.time = lambda: h.now
    h.now = int(time.time()) + 15
    monkeypatch.setattr(panel, "time", h.time)
    monkeypatch.setattr(panel, "required_subscription_base", lambda: BASE)
    monkeypatch.setattr(panel, "helper", h.locked_action)
    return h, client


@pytest.mark.parametrize("hours", [1, 2])
def test_deadline_denies_profile_and_login_before_sweep_and_ends_only_trial_session(local, hours):
    h, client = local
    cutoff = h.now + hours * 3600
    response = create(client, test_hours=hours)
    assert response.status_code == 201
    token = response.json["profile_token"]
    assert USER["password"] not in response.text
    record = h.load_meta()["users"]["trial"]
    assert record["expires_at"] == cutoff and record["created_at"] == h.now
    control = Control(h, row("trial"), row("alice", pid=72))
    event = {"op": "session_admission", "admission": {"event": "connect", "username": "trial"}}
    h.now = cutoff - 1
    assert h.locked_action(event)["allowed"]
    assert h.active_customer(token, "profile_token")[0] == "trial"
    assert h.fast_expiry_sweep()["expired"] == []
    h.now = cutoff
    assert not h.locked_action(event)["allowed"]
    with pytest.raises(ValueError, match="expired"):
        h.active_customer(token, "profile_token")
    assert h.fast_expiry_sweep()["expired"] == ["trial"]
    assert h.load_meta()["users"]["trial"]["status"] == "expired"
    assert h.users_list()["trial"].rsplit(":", 1)[-1].startswith("!")
    assert [r["Username"] for r in control.rows] == ["alice"]


def test_node_enforces_original_deadline_even_with_old_snapshot(local, tmp_path):
    h, client = local
    assert create(client, test_hours=2).status_code == 201
    # Stand in for ocpasswd's encoded record, since the local fake only writes "HASH".
    h.PASSWD.write_text(h.PASSWD.read_text().replace("trial:*:HASH", "trial:*:$6$example$testAccount"))
    accounts, revision = h.node_accounts()
    assert accounts["trial"][1] == h.now + 7200
    node = load_module("node_trial85", "scripts/node-agent.py")
    node.validate_accounts(accounts, revision)
    node.time = h.time
    node.PASSWD, node.LIMITS, node.REVOCATIONS = tmp_path / "passwd", tmp_path / "limits", tmp_path / "revoke"
    node.CONFIG, node.SNAPSHOT = tmp_path / "config", tmp_path / "snapshot"
    node.PASSWD.touch()
    node.LIMITS.mkdir()
    node.write_json(node.CONFIG, {"admission": True})
    node.write_json(node.SNAPSHOT, {"accounts": accounts, "deadline": node.boot_seconds() + 60})
    node.fetch = Mock(return_value={"allowed": True})
    node.command = Mock(return_value=SimpleNamespace(returncode=3))
    connect = {"event": "connect", "username": "trial"}
    h.now += 7199
    node.apply_accounts(accounts)
    assert node.PASSWD.read_text().startswith("trial:")
    assert node.request_admission(connect)
    h.now += 1
    assert not node.request_admission(connect)
    node.fetch.assert_called_once()
    node.apply_accounts(accounts)
    assert not node.PASSWD.read_bytes() and not (node.LIMITS / "trial").exists()


def test_backup_keeps_deadline_and_extension_survives_old_cutoff(local, tmp_path):
    h, client = local
    result = create(client, test_hours=1)
    assert result.status_code == 201
    cutoff = h.now + 3600
    _, backup = h.create_backup(tmp_path / "active.zip")
    bundle, manifest = h.validate_backup_archive(backup)
    with bundle:
        row = h.validate_backup_payload(bundle, manifest)["users"]["trial"]
        assert row["expires_at"] == cutoff
    response = client.post("/api/users/trial/extend", base_url=BASE, headers=HEADERS,
                           json={"expected_profile": result.json["profile_token"], "renew_from": cutoff, "add_days": 30})
    assert response.status_code == 200
    h.now = cutoff
    assert h.fast_expiry_sweep()["expired"] == []
    assert h.load_meta()["users"]["trial"]["expires_at"] == cutoff + 30 * 86400


@pytest.mark.parametrize("options,seconds", [
    ({}, None), ({"days": None}, None), ({"expires_at": None}, None), ({"days": 30}, 30 * 86400),
])
def test_regular_creation_unchanged(local, options, seconds):
    h, client = local
    assert create(client, **options).status_code == 201
    assert h.load_meta()["users"]["trial"]["expires_at"] == (None if seconds is None else h.now + seconds)


def test_fixed_date_unchanged_and_name_collision_does_not_replace_account(local):
    h, client = local
    cutoff = h.now + 345678
    assert create(client, expires_at=cutoff).status_code == 201
    before = h.load_meta()["users"]["trial"]
    assert before["expires_at"] == cutoff
    assert create(client, test_hours=2).status_code in (400, 409)
    assert h.load_meta()["users"]["trial"] == before
