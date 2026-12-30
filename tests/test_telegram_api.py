"""Authenticated Flask boundary tests. No network, Telegram or systemd operations."""
import base64
import io
import json
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from admin_fixture import bind_admin_session

pytest.importorskip("flask")
BASE = "https://panel.example.test"
HEADERS = {"X-CSRF-Token": "csrf-test"}
SECRET = "offline testing passphrase"
TOKEN = "1234567:" + "a" * 36


@pytest.fixture
def admin(tmp_path, monkeypatch):
    monkeypatch.setenv("PANEL_DB", str(tmp_path / "panel.db"))
    monkeypatch.setenv("PANEL_SECRET_KEY", "isolated-test-key")
    import app as panel

    monkeypatch.setattr(panel, "DB_PATH", tmp_path / "panel.db")
    client = panel.app.test_client()
    with client.session_transaction(base_url=BASE) as session:
        bind_admin_session(panel, session, "test", "csrf-test")
    return panel, client


@pytest.mark.parametrize("phrase", [SECRET, "82740136", "ü" * 15, "z" * 256])
def test_new_key_preserves_schedule_and_only_enters_helper_stdin(admin, monkeypatch, phrase):
    panel, client = admin
    output = {"ok": True, "data": {"configured": True, "encryption_ready": True, "interval_hours": "10",
                                   "passphrase": phrase, "token": TOKEN, "encryption": {"key": phrase}}}
    run = Mock(return_value=SimpleNamespace(stdout=json.dumps(output), returncode=0))
    monkeypatch.setattr(panel.subprocess, "run", run)
    response = client.post("/api/backups/configure", base_url=BASE, headers=HEADERS,
                           json={"token": TOKEN, "passphrase": phrase, "op": "send_panel_backup"})
    assert response.status_code == 200 and response.cache_control.no_store
    assert response.get_json() == {"configured": True, "encryption_ready": True, "interval_hours": "10"}
    assert json.loads(run.call_args.kwargs["input"]) == {
        "op": "configure_telegram_backup", "token": TOKEN, "chat_id": "", "passphrase": phrase}
    for secret in (phrase, TOKEN):
        assert secret not in str(run.call_args.args)
        assert secret not in str(panel.recent_events())


@pytest.mark.parametrize("value", ["x" * 7, "y" * 257, None, False, " " + SECRET, SECRET + "\n", SECRET + "\x00"])
def test_invalid_secret_rejected_without_worker(admin, monkeypatch, value):
    panel, client = admin
    worker = Mock()
    monkeypatch.setattr(panel, "helper", worker)
    response = client.post("/api/backups/configure", base_url=BASE, headers=HEADERS, json={"passphrase": value})
    assert response.status_code == 400
    assert SECRET not in response.get_data(as_text=True)
    worker.assert_not_called()


@pytest.mark.parametrize("filename,passphrase,encrypted", [
    ("saved.ugbackup", SECRET, True), ("simple.ugbackup", "82740136", True),
    ("local.UGBACKUP", "", True), ("legacy.zip", "", False),
])
def test_restore_handoff(admin, monkeypatch, filename, passphrase, encrypted):
    panel, client = admin
    worker = Mock(return_value={"started": True, "restore_id": "job", "passphrase": SECRET})
    monkeypatch.setattr(panel, "helper", worker)
    response = client.post("/api/backups/restore", base_url=BASE, headers=HEADERS,
                           data={"backup": (io.BytesIO(b"archive"), filename), "passphrase": passphrase})
    assert response.get_json() == {"started": True, "restore_id": "job"}
    worker.assert_called_once_with({"op": "restore_panel_backup", "encrypted": encrypted,
                                    "archive_b64": base64.b64encode(b"archive").decode(), "passphrase": passphrase})


def test_backup_transport_csrf_and_format_checks(admin, monkeypatch):
    panel, client = admin
    worker = Mock()
    monkeypatch.setattr(panel, "helper", worker)
    for endpoint in ("configure", "send", "restore"):
        path = "/api/backups/" + endpoint
        assert client.post(path, base_url=BASE).status_code == 400
        assert client.post(path, base_url=BASE.replace("https:", "http:"), headers=HEADERS).status_code == 403
    for name in ("bad.zip", "bad.rar"):
        response = client.post("/api/backups/restore", base_url=BASE, headers=HEADERS,
                               data={"backup": (io.BytesIO(b"invalid"), name), "passphrase": SECRET})
        assert response.status_code == 400
    worker.assert_not_called()


def test_sensitive_worker_errors_and_legacy_job_data_do_not_leak(admin, monkeypatch):
    panel, client = admin
    worker = Mock(side_effect=RuntimeError(SECRET + TOKEN))
    monkeypatch.setattr(panel, "helper", worker)
    for endpoint in ("configure", "send"):
        response = client.post("/api/backups/" + endpoint, base_url=BASE, headers=HEADERS, json={})
        assert response.status_code == 400
        assert SECRET not in response.get_data(as_text=True)
    for endpoint in ("maintenance", "state", "customers"):
        state = {"backup_status": {"phase": "failed", "error": SECRET, "error_code": "delivery_failed"},
                 "telegram_backup": {"configured": True, "token": TOKEN, "encryption": {"key": SECRET}}}
        worker.side_effect = None
        worker.return_value = state if endpoint == "maintenance" else {"settings": state, "users": []}
        response = client.get("/api/" + endpoint, base_url=BASE)
        assert response.status_code == 200 and "delivery_failed" in response.get_data(as_text=True)
        for value in (TOKEN, SECRET):
            assert value not in response.get_data(as_text=True)
