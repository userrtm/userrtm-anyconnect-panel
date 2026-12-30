"""Exercise the installed backup worker with real files and loopback TLS.

Only the host paths, privileged operations, service manager and external
Telegram transport are replaced. No production service or chat is contacted.
"""
import base64
import hashlib
import io
import itertools
import json
import os
import sqlite3
import threading
import time
import zipfile
from contextlib import closing
from email import policy
from email.parser import BytesParser
from functools import partial
from importlib.machinery import SourceFileLoader
from importlib.util import module_from_spec, spec_from_loader
from pathlib import Path
from types import SimpleNamespace

import pytest
from werkzeug.serving import make_server, make_ssl_devcert

SOURCE = Path(__file__).resolve().parents[1]
PANEL, VPN = "ocserv-panel.service", "ocserv.service"


def load_module(name, filename):
    loader = SourceFileLoader(name, str(SOURCE / filename))
    module = module_from_spec(spec_from_loader(name, loader))
    loader.exec_module(module)
    return module


@pytest.fixture
def installed(tmp_path):
    root = tmp_path / "host"

    class HostPath(type(Path())):
        # The production walker builds archive names relative to the host root.
        def relative_to(self, *parts, **kwargs):
            if parts == ("/",) and self.is_relative_to(root):
                parts = (root,)
            return super().relative_to(*parts, **kwargs)

    def rooted(path):
        path = Path(path)
        if path.is_absolute() and (path == Path("/") or path.parts[1] in ("etc", "opt", "run", "var", "usr")):
            return HostPath(root / path.relative_to("/"))
        return HostPath(path)

    helper = load_module("restore_helper", "helper/ocserv-panel-helper")
    for key, value in vars(helper).items():
        if isinstance(value, Path):
            local = rooted(value)
            if key == 'CUSTOMER_LOCK':
                local = type(value)(local)
            setattr(helper, key, local)
    helper.Path = rooted
    helper.TRAFFIC = str(SOURCE / "helper/panel-traffic")
    helper.os = SimpleNamespace(**vars(os))
    helper.os.fchown = lambda *args: None
    helper.os.geteuid = lambda: 0
    helper.apply_backup_archive = partial(helper.apply_backup_archive, root=root)
    helper.sys = SimpleNamespace(argv=[])
    helper.run = lambda args, **kw: pytest.fail(f"Unexpected host command {args[0]}")
    for path in (helper.CONFIG, helper.META, helper.PANEL_DATABASE, helper.CONFIG_LOCK):
        path.parent.mkdir(parents=True, exist_ok=True)
    helper.USER_CONFIG_DIR.mkdir()
    helper.CONFIG.write_text("tcp-port = 443\nudp-port = 443\n")
    helper.SECRET_KEY.write_text("integration-secret")
    version = rooted("/opt/ocserv-panel/VERSION")
    version.parent.mkdir(parents=True)
    version.write_bytes((SOURCE / "VERSION").read_bytes())
    return helper


def seed(h, name):
    h.META.write_text(json.dumps({"users": {name: {"status": "active", "max_same_clients": 10}}}))
    h.PASSWD.write_text(f"{name}:*:test-{name}\n")
    (h.USER_CONFIG_DIR / name).write_text("max-same-clients = 10\n")
    with closing(sqlite3.connect(h.PANEL_DATABASE)) as db:
        db.execute("CREATE TABLE admins (username TEXT PRIMARY KEY, password_hash TEXT NOT NULL)")
        db.execute("INSERT INTO admins VALUES (?, 'hash')", (name,))
        db.commit()


def test_both_databases_include_committed_wal_without_sidecars(installed, tmp_path):
    h = installed
    seed(h, "alice")
    traffic = h.META.with_name("traffic.db")
    with closing(sqlite3.connect(h.PANEL_DATABASE)) as admin, closing(sqlite3.connect(traffic)) as usage:
        usage.execute("CREATE TABLE usage (username TEXT PRIMARY KEY, up INTEGER, down INTEGER)")
        for db in (admin, usage):
            assert db.execute("PRAGMA journal_mode=WAL").fetchone() == ("wal",)
            db.execute("PRAGMA wal_autocheckpoint=0")
            db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        admin.execute("UPDATE admins SET password_hash='committed'")
        usage.execute("INSERT INTO usage VALUES ('alice', 12345, 67890)")
        admin.commit()
        usage.commit()
        usage.execute("INSERT INTO usage VALUES ('uncommitted', 1, 2)")
        for path in (h.PANEL_DATABASE, traffic):
            assert Path(str(path) + "-wal").stat().st_size > 32
        with closing(sqlite3.connect(traffic.as_uri() + "?immutable=1", uri=True)) as raw:
            assert raw.execute("SELECT * FROM usage").fetchall() == []
        archive, _ = h.create_backup()
    with zipfile.ZipFile(archive) as bundle:
        assert bundle.testzip() is None
        assert not any(name.endswith(("-wal", "-shm")) for name in bundle.namelist())
        for name, query, expected in (
            (h.BACKUP_PANEL_DB, "SELECT * FROM admins", [("alice", "committed")]),
            (h.BACKUP_TRAFFIC_DB, "SELECT * FROM usage", [("alice", 12345, 67890)]),
        ):
            restored = tmp_path / Path(name).name
            restored.write_bytes(bundle.read("root/" + name))
            with closing(sqlite3.connect(restored)) as db:
                assert db.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
                assert db.execute(query).fetchall() == expected


@pytest.mark.parametrize("failure", [None, "db", "cert"])
def test_restore_worker_https_health_and_rollback(installed, tmp_path, monkeypatch, failure):
    h = installed
    seed(h, "restored")
    _, payload = h.create_backup(tmp_path / "incoming.zip")
    h.PANEL_DATABASE.unlink()
    (h.USER_CONFIG_DIR / "restored").unlink()
    seed(h, "previous")
    traffic = h.META.with_name("traffic.db")
    with closing(sqlite3.connect(traffic)) as db:
        db.execute("CREATE TABLE usage (username TEXT PRIMARY KEY, up INTEGER, down INTEGER)")
        db.execute("INSERT INTO usage VALUES ('previous', 40, 50)")
        db.commit()
    node = "a" * 24
    h.NODES.write_text(json.dumps({"nodes": {node: {"name": "old", "host": "old.example.test",
        "port": 443, "token_digest": "a" * 64}}, "active": node, "standby": ""}))
    usage = h.META.parent / "node-usage" / (node + ".json")
    usage.parent.mkdir()
    usage.write_text(json.dumps({"sample_time": 1, "users": {"previous": {"upload": 7}}}))

    monkeypatch.setenv("PANEL_DB", str(h.PANEL_DATABASE))
    monkeypatch.setenv("PANEL_SECRET_KEY", "loopback-secret")
    panel = load_module("restore_panel", "app.py")
    responses = []

    @panel.app.after_request
    def capture(response):
        responses.append(response.status_code)
        return response

    cert = make_ssl_devcert(str(tmp_path / "loopback"), host="localhost")
    server = make_server("127.0.0.1", 0, panel.app, ssl_context=cert)
    unit = h.Path("/etc/systemd/system/ocserv-panel.service")
    unit.parent.mkdir(parents=True)
    other_cert = make_ssl_devcert(str(tmp_path / "other"), host="localhost")[0] if failure == "cert" else None

    def configure_cert(leaf):
        unit.write_text(f"ExecStart=gunicorn --bind 0.0.0.0:{server.server_port} --certfile {leaf} app:app\n")

    configure_cert(cert[0])
    updater = load_module("restore_updater", "update_panel.py")
    updater.Path = h.Path
    updater.PANEL_UNIT = unit
    # Shorten retry delay only. Every probe still uses HTTPS and the actual Flask handler.
    updater.time = SimpleNamespace(monotonic=itertools.count(step=13).__next__, sleep=lambda _: None)
    h.runpy = SimpleNamespace(run_path=lambda path: vars(updater))
    services = {PANEL} if failure else {PANEL, VPN}
    original = services.copy()
    jobs = []

    def run(args, **kw):
        if args[0] == "systemd-run":
            jobs.append(args[-3:])
        elif args[:3] == ["ocserv", "-t", "-c"]:
            assert "tcp-port = 443" in Path(args[3]).read_text()
        else:
            assert args[0] == "systemctl"
            _, action, service = args
            if action == "is-active":
                return SimpleNamespace(returncode=0 if service in services else 3)
            if action == "stop":
                services.remove(service)
            else:
                assert action == "start" and service in original
                services.add(service)
                if service == PANEL:
                    # Misconfigure DB access or serve the wrong leaf until rollback.
                    bad = failure if "restored" in h.users_list() else None
                    panel.DB_PATH = tmp_path / "missing.db" if bad == "db" else h.PANEL_DATABASE
                    configure_cert(other_cert if bad == "cert" else cert[0])
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    h.run = run
    thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02})
    thread.start()
    try:
        job = h.action({"op": "restore_panel_backup", "archive_b64": base64.b64encode(payload).decode()})
        assert job["started"] and len(jobs) == 1
        h.sys.argv = jobs[0]
        if failure:
            with pytest.raises(RuntimeError, match="previous files and service states restored"):
                h.main()
        else:
            h.main()
    finally:
        server.shutdown()
        thread.join()
        server.server_close()
    status = json.loads(h.RESTORE_STATUS.read_text())
    assert status["phase"] == ("failed" if failure else "restored")
    assert not Path(jobs[0][-1]).exists()
    # Certificate mismatch must be caught before the first HTTP request.
    assert responses == ([503, 200] if failure == "db" else [200])
    assert services == original
    expected = "previous" if failure else "restored"
    assert h.PASSWD.read_text() == f"{expected}:*:test-{expected}\n"
    assert set(h.load_meta()["users"]) == {expected}
    assert [p.name for p in h.USER_CONFIG_DIR.iterdir()] == [expected]
    with closing(sqlite3.connect(h.PANEL_DATABASE)) as db:
        assert db.execute("SELECT username FROM admins").fetchall() == [(expected,)]
    for path in (usage, traffic, h.NODES):
        assert path.exists() is bool(failure)
    if failure:
        with closing(sqlite3.connect(traffic)) as db:
            assert db.execute("SELECT * FROM usage").fetchall() == [("previous", 40, 50)]
    [safety] = h.BACKUP_DIR.glob("userrtm-panel-*.zip")
    with zipfile.ZipFile(safety) as bundle:
        assert bundle.testzip() is None
        assert bundle.read("root/" + h.BACKUP_PASSWORDS) == b"previous:*:test-previous\n"


@pytest.mark.parametrize("file", ["zip", "json", "sqlite", "digest"])
def test_worker_rejects_bad_backup_before_service_stop(installed, file):
    h = installed
    seed(h, "alice")
    _, raw = h.create_backup()
    if file == "zip":
        raw = raw[:-30]
    else:
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            files = {name: z.read(name) for name in z.namelist()}
        target = h.BACKUP_PANEL_DB if file == "sqlite" else h.BACKUP_META
        files["root/" + target] = b"broken"
        if file != "digest":
            # Make the outer integrity checks pass so that content validation runs.
            manifest = json.loads(files["manifest.json"])
            manifest["files"][target]["sha256"] = hashlib.sha256(b"broken").hexdigest()
            files["manifest.json"] = json.dumps(manifest)
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w") as z:
            for name, content in files.items():
                z.writestr(name, content)
        raw = out.getvalue()
    with pytest.raises(ValueError):
        h.apply_backup_archive(raw)
    assert h.PASSWD.read_text() == "alice:*:test-alice\n"


@pytest.mark.parametrize("hours", ["off", "5", "10", "24"])
def test_telegram_worker_sends_valid_multipart_only_when_due(installed, monkeypatch, hours):
    h = installed
    seed(h, "alice")
    token = "123456:" + "A" * 32
    settings = {"token": token, "chat_id": "-123", "interval_hours": hours, "configured_at": int(time.time()),
                "encryption": h.new_telegram_key("correct-test-passphrase")}
    h.save_telegram_settings(settings)
    sent = []

    def accept(req, timeout):
        assert req.full_url == f"https://api.telegram.org/bot{token}/sendDocument"
        header = "Content-Type: " + req.get_header("Content-type") + "\r\n\r\n"
        message = BytesParser(policy=policy.default).parsebytes(header.encode() + req.data)
        fields = {p.get_param("name", header="content-disposition"): p for p in message.iter_parts()}
        assert fields["chat_id"].get_content() == "-123"
        assert fields["document"].get_filename().endswith(".ugbackup")
        assert fields["document"].get_content_type() == "application/octet-stream"
        sent.append(fields["document"].get_payload(decode=True))
        return io.BytesIO(b'{"ok":true,"result":{"message_id":1,"chat":{"id":-123}}}')

    monkeypatch.setattr(h.urllib.request, "urlopen", accept)
    h.sys.argv = ["helper", "--telegram-backup"]
    h.main()
    assert sent == []
    if hours == "off":
        h.sys.argv.append("--force")
    else:
        settings["configured_at"] -= int(hours) * 3600 + 1
        h.save_telegram_settings(settings)
    h.main()
    h.sys.argv = ["helper", "--telegram-backup"]
    h.main()
    [content] = sent
    assert json.loads(h.BACKUP_STATUS.read_text())["phase"] == "sent"
    assert json.loads(h.TELEGRAM_BACKUP.read_text())["interval_hours"] == hours
    assert content.startswith(h.TELEGRAM_MAGIC) and not zipfile.is_zipfile(io.BytesIO(content))
    bundle, manifest = h.validate_backup_archive(h.open_backup_upload(content))
    with bundle:
        assert "alice" in h.validate_backup_payload(bundle, manifest)["users"]
        assert not any("telegram-backup" in name for name in bundle.namelist())
        assert all(token.encode() not in bundle.read(name) for name in bundle.namelist())


def test_restore_two_nodes_rejects_replayed_legacy_usage_for_same_username(installed, tmp_path):
    h = installed
    seed(h, "alice")

    def run(args, **kw):
        if args == [h.TRAFFIC, "--live"]:
            return SimpleNamespace(returncode=0, stdout='{"available":true,"users":{}}')
        if args[:3] == ["ocserv", "-t", "-c"]:
            return SimpleNamespace(returncode=0)
        assert args[:2] == ["systemctl", "is-active"]  # Both services must remain inactive.
        return SimpleNamespace(returncode=3, stdout="inactive")

    h.run = run
    keys = [h.action({"op": "add_node", "name": label, "host": f"{label}.example.test"})["key"]
            for label in ("first", "second")]

    def legacy(key, count):
        report = {"sample_time": count, "available": True, "recording": True,
                  "users": {"alice": {"upload": count, "download": count * 2,
                                      "last_device": {"model": f"phone-{count}"}}}}
        return h.action({"op": "node_usage", "key": key, "usage": report})["received"]

    for i, key in enumerate(keys, 1):
        h.action({"op": "sync_node", "key": key})
        assert legacy(key, i)
    live_nodes = h.NODES.read_bytes()
    registry = json.loads(live_nodes)
    for node in registry["nodes"].values():
        node["slot_samples"] = {"at": int(time.time()), "used": 25}
        node.update(awaiting_endpoint_sync=True, path_down=True, path_since=1, at_client_limit=True)
    h.NODES.write_text(json.dumps(registry))
    _, archive = h.create_backup(tmp_path / "before.zip")
    h.NODES.write_bytes(live_nodes)
    # These are counters from a different account using the same login on the same nodes.
    h.PASSWD.write_text("alice:*:different-credentials\n")
    for i, key in enumerate(keys, 1):
        assert legacy(key, i * 1000)
    assert h.fleet_usage()["users"]["alice"]["upload"] == 3000
    assert h.apply_backup_archive(archive)["restored"]
    assert h.PASSWD.read_text() == "alice:*:test-alice\n"
    restored = json.loads(h.NODES.read_bytes())
    assert restored["nodes"].keys() == registry["nodes"].keys()
    for node in restored["nodes"].values():
        assert {"slot_samples", "awaiting_endpoint_sync", "path_down", "path_since", "at_client_limit"}.isdisjoint(node)
    results = []
    for i, key in enumerate(keys, 1):
        h.action({"op": "sync_node", "key": key})
        results.append(legacy(key, i * 1000))
    alice = h.fleet_usage()["users"]["alice"]
    assert (alice["upload"], alice["download"]) == (3, 6)
    assert alice["last_device"]["model"] in ("phone-1", "phone-2")
    assert results == [False, False]
