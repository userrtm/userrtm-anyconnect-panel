"""Merged backup, password-rotation and Node-admission regressions on a synthetic host."""
import fcntl
import sqlite3
from contextlib import closing
from types import SimpleNamespace

import pytest

from test_admin_revocation import BASE, panel, sign_in
from test_session_admission import fleet, gated, hook, installed


@pytest.mark.parametrize("migration", [False, True])
def test_rollback_readers_release_both_databases_before_archive_io(installed, panel, tmp_path, migration):
    h = installed
    h.META.write_text('{"users":{"alice":{"status":"active","max_same_clients":1}}}')
    h.PASSWD.write_text('alice:*:fixture\n')
    (h.USER_CONFIG_DIR / "alice").write_text("max-same-clients = 1\n")
    traffic = h.META.with_name("traffic.db")
    with closing(sqlite3.connect(traffic)) as db:
        db.execute("PRAGMA page_size=8192")
        db.execute("CREATE TABLE usage (username TEXT PRIMARY KEY, up INTEGER, down INTEGER)")
        db.execute("INSERT INTO usage VALUES ('alice', 123, 456)")
        db.commit()
    with closing(panel.db()) as db:
        assert db.execute("PRAGMA journal_mode=delete").fetchone()[0] == "delete"
        old = db.execute("SELECT password_hash FROM admins WHERE username='manager'").fetchone()[0]
    admin, token = sign_in(panel)
    second, _ = sign_in(panel)
    copy = h.backup_database_bytes
    writes = []

    def while_exporting(path, **kwargs):
        if path == traffic:
            with h.CUSTOMER_LOCK.open("a") as lock:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            with closing(sqlite3.connect(traffic, timeout=0.1)) as db:
                db.execute("UPDATE usage SET up=999")
                db.commit()
            reply = admin.post("/api/admin/password", base_url=BASE, headers={"X-CSRF-Token": token},
                               json={"current": "before", "new": "Updated-fixture-42!"})
            assert reply.status_code == 200 and reply.json["logout"]
            assert second.get("/api/state", base_url=BASE).status_code == 401
            writes.append(path)
        return copy(path, **kwargs)

    h.backup_database_bytes = while_exporting
    payload = h.migration_sources() if migration else h.create_backup(live=True)[1]
    assert writes == [traffic]
    with closing(panel.db()) as db:
        assert db.execute("PRAGMA journal_mode").fetchone()[0] == "delete"
        assert db.execute("SELECT password_hash FROM admins WHERE username='manager'").fetchone()[0] != old
    archive, _ = h.validate_backup_archive(payload, migration=migration)
    with archive:
        for name, query, expected in (
            (h.BACKUP_PANEL_DB, "SELECT password_hash FROM admins WHERE username='manager'", old),
            (h.BACKUP_TRAFFIC_DB, "SELECT up FROM usage WHERE username='alice'", 123),
        ):
            saved = tmp_path / name.split("/")[-1]
            saved.write_bytes(archive.read("root/" + name))
            with closing(sqlite3.connect(saved)) as db:
                assert db.execute("PRAGMA integrity_check").fetchone() == ("ok",)
                assert db.execute(query).fetchone() == (expected,)


def test_portable_export_keeps_device_limit_while_admitting_node(gated):
    h, local, (node, _), _ = gated
    (h.USER_CONFIG_DIR / "alice").write_text("max-same-clients = 1\n")
    copy = h.backup_database_bytes
    admitted = []

    def during_snapshot(path, **kwargs):
        if path == h.PANEL_DATABASE:
            assert hook(node.traffic, 101)
            assert not hook(local, 102)
            admitted.append(path)
        return copy(path, **kwargs)

    h.backup_database_bytes = during_snapshot
    assert h.migration_sources()
    assert admitted == [h.PANEL_DATABASE]
    assert hook(node.traffic, 101, event="disconnect")
    assert hook(local, 102)


def test_stalled_rollback_snapshot_fails_closed_and_releases_writer(gated):
    h, _, (node, _), _ = gated
    (h.USER_CONFIG_DIR / "alice").write_text("max-same-clients = 1\n")
    h.time = SimpleNamespace(**vars(h.time))
    clock = iter((0, 3))
    h.time.monotonic = lambda: next(clock, 3)
    with pytest.raises(RuntimeError, match="SQLite backup in time"):
        h.create_backup(live=True)
    assert not list(h.BACKUP_DIR.glob("*.zip"))
    with closing(sqlite3.connect(h.PANEL_DATABASE, timeout=0.1)) as db:
        db.execute("BEGIN EXCLUSIVE")
    assert hook(node.traffic, 101)
