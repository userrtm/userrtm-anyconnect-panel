"""G1: real Flask cookies and temporary SQLite databases, no panel services."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from types import SimpleNamespace

import pytest

from test_restore_integration import load_module


BASE = "https://panel.example.test"
OLD = "existing test passphrase"
NEW = "Älemgoşar ýyldyzy"


@pytest.fixture
def panel(tmp_path, monkeypatch):
    monkeypatch.setenv("PANEL_DB", str(tmp_path / "panel.db"))
    monkeypatch.setenv("PANEL_SECRET_KEY", "synthetic-g1-session-key")
    web = load_module("ac30_g1_web", "app.py")
    web.app.testing = True
    with closing(web.db()) as con:
        for name, password in (("primary", OLD), ("other", "old"), ("x" * 32, "ä" * 256)):
            digest = web.generate_password_hash(password, method="pbkdf2:sha256:2000")
            con.execute("INSERT INTO admins VALUES (?,?)", (name, digest))
        con.commit()
    return web


def attempt(panel, host=1, name="primary", password=OLD):
    client = panel.app.test_client()
    with client.session_transaction(base_url=BASE) as cookie:
        cookie["csrf"] = "fixture"
    response = client.post("/login", base_url=BASE,
                           environ_overrides={"REMOTE_ADDR": f"192.0.2.{host}"},
                           data={"csrf": "fixture", "username": name, "password": password})
    return client, response


def change(client, new, current=OLD):
    with client.session_transaction(base_url=BASE) as cookie:
        token = cookie["csrf"]
    return client.post("/api/admin/password", base_url=BASE, headers={"X-CSRF-Token": token},
                       json={"current": current, "new": new})


def test_account_limit_across_workers_expires_without_extending(panel):
    other_worker = load_module("ac30_g1_second", "app.py")
    now = panel.time.time()
    panel.time = other_worker.time = SimpleNamespace(time=lambda: now)
    for i in range(10):
        assert attempt(panel if i % 2 else other_worker, i + 1, password="wrong")[1].status_code == 401
    _, blocked = attempt(other_worker, 42)
    assert blocked.status_code == 429 and blocked.headers["Retry-After"] == "900"
    assert attempt(panel, 42, "other", "old")[1].status_code == 302
    now += 899
    assert attempt(panel, 43, password="wrong")[1].headers["Retry-After"] == "1"
    now += 1
    assert attempt(other_worker, 43)[1].status_code == 302


def test_ip_limit_applies_across_names_and_expires(panel):
    now = panel.time.time()
    panel.time = SimpleNamespace(time=lambda: now)
    for i in range(5):
        assert attempt(panel, name=f"absent{i}")[1].status_code == 401
    assert attempt(panel)[1].status_code == 429
    assert attempt(panel, 2)[1].status_code == 302
    now += 900
    assert attempt(panel)[1].status_code == 302


def test_success_resets_failures_for_that_account(panel):
    for _ in range(2):
        for i in range(9):
            assert attempt(panel, i + 1, password="wrong")[1].status_code == 401
        assert attempt(panel, 33)[1].status_code == 302


def test_concurrent_failures_are_counted_once_each(panel):
    with ThreadPoolExecutor(max_workers=5) as pool:
        codes = list(pool.map(lambda ip: attempt(panel, ip, password="wrong")[1].status_code, range(1, 13)))
    assert sorted(codes) == [401] * 10 + [429] * 2
    assert attempt(panel, 55)[1].status_code == 429


def test_login_does_not_hold_write_lock_during_hash_or_accept_changed_record(panel):
    verify = panel.check_password_hash

    def replace_before_commit(digest, password):
        valid = verify(digest, password)
        with closing(panel.db(timeout=0.05)) as con:
            con.execute("DELETE FROM admins WHERE username='primary'")
            con.commit()
        return valid

    panel.check_password_hash = replace_before_commit
    client, response = attempt(panel)
    assert response.status_code == 401
    assert client.get("/", base_url=BASE).location == "/login"


def test_temporarily_busy_db_denies_login_without_consuming_attempt(panel):
    connect = panel.db
    panel.db = lambda **kwargs: connect(timeout=0.05)
    with closing(connect()) as blocker:
        blocker.execute("BEGIN IMMEDIATE")
        client, response = attempt(panel)
        assert response.status_code == 503
        assert client.get("/", base_url=BASE).location == "/login"
        assert not blocker.execute("SELECT * FROM login_attempts").fetchall()
    assert attempt(panel)[1].status_code == 302


def test_do_not_silently_truncate_login_fields(panel):
    assert attempt(panel, name="x" * 33, password="ä" * 256)[1].status_code == 401
    assert attempt(panel, name="x" * 32, password="ä" * 257)[1].status_code == 401
    assert attempt(panel, name="x" * 32, password="ä" * 256)[1].status_code == 302


@pytest.mark.parametrize("new", ["123", "one too short!", " " * 18, "x" * 22, OLD,
                                 NEW + "\0", NEW + "\n", NEW + "\t", "äö" * 129, None])
def test_reject_invalid_new_password_without_changing_account(panel, new):
    client, _ = attempt(panel)
    assert change(client, new).status_code == 400
    assert not panel.recent_events()
    assert client.get("/", base_url=BASE).status_code == 200
    assert attempt(panel)[1].status_code == 302


@pytest.mark.parametrize("new", ["sürüm denemesi!", NEW, "ö🌲" * 128])
def test_password_change_keeps_key_and_revokes_only_target_sessions(panel, new):
    assert 15 <= len(new) <= 256
    first, _ = attempt(panel)
    second, _ = attempt(panel)
    other, _ = attempt(panel, name="other", password="old")
    key = panel.app.secret_key
    assert change(first, new).status_code == 200
    assert panel.app.secret_key == key
    for client in (first, second):
        assert client.get("/", base_url=BASE).location == "/login"
    assert other.get("/", base_url=BASE).status_code == 200
    assert attempt(panel)[1].status_code == 401
    assert attempt(panel, password=new)[1].status_code == 302
    event, = panel.recent_events()
    assert event["actor"] == "primary" and not event["detail"]
    assert new not in str(event) and OLD not in str(event)


def test_admin_password_and_event_commit_together(panel):
    client, _ = attempt(panel)
    with closing(panel.db()) as con, con:
        con.execute("CREATE TRIGGER reject_event BEFORE INSERT ON admin_events "
                    "BEGIN SELECT RAISE(ABORT, 'fixture-error'); END")
    response = change(client, NEW)
    assert response.status_code == 503 and b"fixture-error" not in response.data
    assert client.get("/", base_url=BASE).status_code == 200
    assert attempt(panel)[1].status_code == 302
    assert attempt(panel, password=NEW)[1].status_code == 401


def test_signed_in_admin_can_reset_an_account_lock_but_not_an_ip_lock(panel):
    client, _ = attempt(panel)
    for ip in [1] * 5 + [2] * 5:
        assert attempt(panel, ip, password="wrong")[1].status_code == 401
    assert attempt(panel, 3)[1].status_code == 429
    assert change(client, NEW).status_code == 200
    assert attempt(panel, 3, password=NEW)[1].status_code == 302
    assert attempt(panel, 1, password=NEW)[1].status_code == 429


def test_bootstrap_also_rejects_short_new_credentials(panel, monkeypatch):
    monkeypatch.setattr("builtins.input", lambda prompt: "newadmin")
    monkeypatch.setattr("getpass.getpass", lambda prompt: "123")
    with pytest.raises(SystemExit):
        panel.bootstrap()
    assert attempt(panel, name="newadmin", password="123")[1].status_code == 401
    monkeypatch.setattr("getpass.getpass", lambda prompt: NEW)
    panel.bootstrap()
    assert attempt(panel, name="newadmin", password=NEW)[1].status_code == 302
    with pytest.raises(SystemExit):
        panel.bootstrap()
    event, = panel.recent_events()
    assert event["actor"] == "system:bootstrap" and event["detail"] == "newadmin"
