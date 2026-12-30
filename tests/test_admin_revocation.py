"""Use real signed browser cookies and the menu's Python block on a temporary host."""
import json
import subprocess
import sys
from contextlib import closing

import pytest

from test_restore_integration import SOURCE, installed, load_module

BASE = "https://panel.example.test"


@pytest.fixture
def panel(installed, monkeypatch):
    monkeypatch.setenv("PANEL_DB", str(installed.PANEL_DATABASE))
    monkeypatch.setenv("PANEL_SECRET_KEY", installed.SECRET_KEY.read_text())
    web = load_module("admin_revocation_web", "app.py")
    with closing(web.db()) as con:
        for name in ("manager", "other"):
            con.execute("INSERT INTO admins VALUES (?, ?)", (name, web.generate_password_hash("before")))
        con.commit()
    return web


def sign_in(web, name="manager", password="before"):
    client = web.app.test_client()
    client.get("/login", base_url=BASE)
    with client.session_transaction(base_url=BASE) as state:
        csrf = state["csrf"]
    response = client.post("/login", base_url=BASE, data={"username": name, "password": password, "csrf": csrf})
    assert response.status_code == 302 and response.location == "/"
    with client.session_transaction(base_url=BASE) as state:
        with closing(web.db()) as con:
            digest = con.execute("SELECT password_hash FROM admins WHERE username=?", (name,)).fetchone()[0]
        assert digest not in json.dumps(dict(state))
        return client, state["csrf"]


def test_web_password_invalidates_both_browsers_but_not_other_admin(panel):
    first, csrf = sign_in(panel)
    second, _ = sign_in(load_module("second_admin_worker", "app.py"))
    other, _ = sign_in(panel, "other")
    response = first.post("/api/admin/password", base_url=BASE, headers={"X-CSRF-Token": csrf},
                          json={"current": "before", "new": "updated test passphrase"})
    assert response.status_code == 200 and response.json["logout"]
    for session in (first, second):
        assert session.get("/api/state", base_url=BASE).status_code == 401
        assert session.get("/", base_url=BASE).location == "/login"
    assert other.get("/", base_url=BASE).status_code == 200
    sign_in(panel, password="updated test passphrase")


@pytest.mark.parametrize("operation", ["username", "password"])
def test_menu_revokes_sessions_and_keeps_encrypted_records(panel, installed, operation):
    h = installed
    client, _ = sign_in(panel)
    original = h.SECRET_KEY.read_bytes()
    h.NETWORK.write_text(json.dumps({"primary_host": "vpn.example.test"}))
    h.PASSWD.write_text("alice:*:fixture-hash\n")
    setup = h.setup_credentials("alice", h.setup_cipher().encrypt(b"vpn-password").decode())
    h.save_meta({"users": {"alice": {**setup, "profile_token": "P" * 43}}})
    node = h.node_action({"op": "add_node", "name": "west", "host": "node.example.test"})
    tunnel = h.tunnel_action({"op": "tunnel_enroll", "domain": "entry.example.test"})
    program = (SOURCE / "scripts/any-menu.sh").read_text().split("3<<'PY'\n", 1)[1].split("\nPY\n", 1)[0]
    program = program.replace("/etc/ocserv-panel/secret_key", str(h.SECRET_KEY))
    # Never read from the test runner's controlling terminal.
    program = "import getpass\ngetpass.getpass = input\n" + program
    changes = ["manager\nrenamed\n", "renamed\nmanager\n"] if operation == "username" else ["manager\nafter test phrase\nafter test phrase\n"]
    for data in changes:
        subprocess.run([sys.executable, "-c", program, str(h.PANEL_DATABASE), operation],
                       text=True, input=data, capture_output=True, timeout=10, check=True)
    assert client.get("/api/state", base_url=BASE).status_code == 401
    sign_in(panel, password="before" if operation == "username" else "after test phrase")
    assert h.SECRET_KEY.read_bytes() == original
    assert h.customer_setup(setup["setup_token"], skip_web_login=True)["password"] == "vpn-password"
    assert h.node_action({"op": "reveal_node_key", "id": node["id"]})["key"] == node["key"]
    assert h.tunnel_action({"op": "tunnel_key"})["key"] == tunnel["key"]


@pytest.mark.parametrize("failure", ["legacy", "bad_tag", "database_missing"])
def test_unverifiable_sessions_fail_closed(panel, failure):
    client, _ = sign_in(panel)
    if failure == "database_missing":
        panel.DB_PATH.unlink()
    else:
        with client.session_transaction(base_url=BASE) as state:
            state.pop("admin_tag")
            if failure == "bad_tag":
                state["admin_tag"] = "0" * 64
    assert client.get("/api/state", base_url=BASE).status_code == 401
    if failure == "database_missing":
        assert not panel.DB_PATH.exists()
