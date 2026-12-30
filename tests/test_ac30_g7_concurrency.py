"""K1 through K6 on the same customer data, without host services or remote calls."""
import runpy
import sqlite3
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from threading import Event
from types import SimpleNamespace
from urllib.error import HTTPError

import pytest

import update_panel as updater
from test_update_integrity95 import boot, crash_on
from test_update_safety import ROOT, installation
from test_admin_revocation import BASE, SOURCE, panel, sign_in
from test_node_isolation import record
from test_node_sync_rejection import rejection
from test_session_admission import fleet, gated, hook, installed


def rename_admin(h):
    # Run only the menu's SQLite operation against the synthetic host.
    code = (SOURCE / "scripts/any-menu.sh").read_text().split("3<<'PY'\n", 1)[1].split("\nPY\n", 1)[0]
    code = code.replace("/etc/ocserv-panel/secret_key", str(h.SECRET_KEY))
    subprocess.run([sys.executable, "-c", code, str(h.PANEL_DATABASE), "username"],
                   text=True, input="manager\nrenamed\n", capture_output=True, check=True, timeout=10)


@pytest.mark.parametrize("change", ["menu", "web"])
def test_encrypted_snapshot_during_admin_rotation_and_node_outage(installation, gated, panel, tmp_path,
                                                               change, monkeypatch):
    h, local, (east, west), worker = gated
    worker.DB_PATH = panel.DB_PATH
    worker.app.secret_key = panel.app.secret_key
    h.BACKUP_CUSTOMER_FILES = 1  # Exactly one customer limit file in this fixture.
    (h.USER_CONFIG_DIR / "alice").write_text("max-same-clients = 1\n")
    first, csrf = sign_in(panel)
    second, _ = sign_in(worker)
    assert hook(local, 99, name="bob")  # Already connected before the snapshot.
    original_key = h.SECRET_KEY.read_bytes()
    with closing(panel.db()) as db:
        assert db.execute("PRAGMA journal_mode=WAL").fetchone()[0] == "wal"
        before = db.execute("SELECT password_hash FROM admins WHERE username='manager'").fetchone()[0]

    settings = {"token": "test", "chat_id": "test", "encryption": h.new_telegram_key("fixture-only")}
    h.telegram_settings = lambda: settings
    delivered = []
    h.telegram_send_document = lambda token, chat, path, data: delivered.append((path, data))
    copying, resume = Event(), Event()
    copy_database = h.backup_database_bytes

    def slow_copy(path, **kwargs):
        if path == h.PANEL_DATABASE:
            copying.set()
            assert resume.wait(20)
        return copy_database(path, **kwargs)

    h.backup_database_bytes = slow_copy
    with ThreadPoolExecutor(max_workers=1) as pool:
        job = pool.submit(h.send_panel_backup)
        try:
            assert copying.wait(5)
            agent = east.agent
            send = agent.fetch
            cached = agent.SNAPSHOT.read_bytes()
            record(east, "alice", 37, "Example")

            def unavailable(config, report, *, action="sync"):
                if action == "sync":
                    raise rejection(b"Temporary gateway failure")
                return send(config, report, action=action)

            agent.fetch = unavailable
            with pytest.raises(HTTPError):
                agent.synchronize()
            assert agent.SNAPSHOT.read_bytes() == cached
            assert hook(east.traffic, 101)
            if change == "menu":
                rename_admin(h)
            else:
                reply = first.post("/api/admin/password", base_url=BASE, headers={"X-CSRF-Token": csrf},
                                   json={"current": "before", "new": "Updated-fixture-42!"})
                assert reply.status_code == 200 and reply.json["logout"]
            for browser in (first, second):
                assert browser.get("/api/state", base_url=BASE).status_code == 401
            assert h.SECRET_KEY.read_bytes() == original_key
            assert h.node_action({"op": "reveal_node_key", "id": east.id})["key"] == east.key
            agent.fetch = send
            agent.synchronize()
            assert h.read_node_usage(east.id)["users"]["alice"]["upload"] == 37
            assert not hook(local, 102)  # Sync recovery must preserve the occupied slot.
            assert hook(east.traffic, 101, event="disconnect")
            assert hook(west.traffic, 103)
            assert not job.done()
        finally:
            resume.set()
        assert job.result(timeout=10)["encrypted"]

    # The archive is from before rotation, even though its SQLite copy finished later.
    [(path, payload)] = delivered
    assert path.read_bytes() == payload
    archive = h.open_backup_upload(payload, "fixture-only", encrypted=True)
    bundle, manifest = h.validate_backup_archive(archive)
    with bundle:
        h.validate_backup_payload(bundle, manifest)
        saved = tmp_path / "snapshot.db"
        saved.write_bytes(bundle.read("root/" + h.BACKUP_PANEL_DB))
    with closing(sqlite3.connect(saved)) as db:
        assert db.execute("SELECT password_hash FROM admins WHERE username='manager'").fetchone() == (before,)
    # The update uses this same host's data rather than the updater fixture's
    # canned payload. The child exits without unwinding after the first app write.
    h.backup_database_bytes = copy_database
    monkeypatch.setattr(updater, "CONFIG_LOCK", h.CONFIG_LOCK)

    def load(path, *args, **kwargs):
        if str(path).endswith("ocserv-panel-helper"):
            return vars(h)
        return runpy.run_path(path, *args, **kwargs)

    monkeypatch.setattr(updater, "runpy", SimpleNamespace(run_path=load))
    crash_on(installation, "app.py", "--local", str(ROOT))
    safety, = h.BACKUP_DIR.glob("userrtm-panel-pre-update-*.ugbackup")
    backup = safety.read_bytes()
    checked, metadata = h.validate_backup_archive(h.open_backup_upload(backup, encrypted=True))
    with checked:
        h.validate_backup_payload(checked, metadata)
    boot()
    assert not updater.pending_marker().exists() and updater.read_status()["phase"] == "rolled_back"
    assert all(p.read_bytes() == data for p, data in installation.original.items())
    assert path.read_bytes() == payload and safety.read_bytes() == backup
    assert h.SECRET_KEY.read_bytes() == original_key
    assert h.read_node_usage(east.id)["users"]["alice"]["upload"] == 37
    for browser in (first, second):
        assert browser.get("/api/state", base_url=BASE).status_code == 401
    if change == "menu":
        sign_in(panel, name="renamed")
    else:
        sign_in(panel, password="Updated-fixture-42!")
    assert not hook(local, 104)
    assert not hook(east.traffic, 105, name="bob")
    assert hook(local, 99, name="bob", event="disconnect")
    assert hook(east.traffic, 106, name="bob")


def diagnose_admission_during_migration_export(gated):
    """Run separately with -o python_functions=diagnose_* to check the export lock."""
    h, _, (node, _), _ = gated
    (h.USER_CONFIG_DIR / "alice").write_text("max-same-clients = 1\n")
    started, release = Event(), Event()
    copy = h.backup_database_bytes

    def slow_copy(path, **kwargs):
        if path == h.PANEL_DATABASE:
            started.set()
            assert release.wait(10)
        return copy(path, **kwargs)

    h.backup_database_bytes = slow_copy
    with ThreadPoolExecutor(max_workers=1) as pool:
        export = pool.submit(h.migration_sources)
        try:
            assert started.wait(5)
            allowed = hook(node.traffic, 101)
        finally:
            release.set()
        assert export.result(timeout=10)
    if not allowed:
        assert hook(node.traffic, 101), "Fixture must admit this client after export"
    assert allowed, "A valid Node admission timed out while copying the migration database"
