import hmac
import importlib
import json
import os
import re
import tempfile
import unittest
from unittest.mock import patch
from html import escape, unescape
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import parse_qs, urlencode, urlparse

TEMP = tempfile.TemporaryDirectory()
os.environ["PANEL_DB"] = str(Path(TEMP.name) / "panel.db")
os.environ["PANEL_SECRET_KEY"] = "test-only-secret-key"
try:
    from werkzeug.security import generate_password_hash
    panel = importlib.import_module("app")
    FLASK_AVAILABLE = True
except ModuleNotFoundError:
    FLASK_AVAILABLE = False


@unittest.skipUnless(FLASK_AVAILABLE, "Flask/Werkzeug dependencies are not installed in this test environment")
class PanelRouteTests(unittest.TestCase):
    def setUp(self):
        con = panel.db()
        con.execute("DELETE FROM admins")
        con.execute("DELETE FROM login_attempts")
        con.execute("INSERT INTO admins(username,password_hash) VALUES(?,?)", ("admin", generate_password_hash("correct-horse-battery")))
        con.commit()
        con.close()
        self.client = panel.app.test_client()
        self.base = "https://panel.example.test"

    def sign_in(self):
        page = self.client.get("/login", base_url=self.base)
        with self.client.session_transaction(base_url=self.base) as session:
            csrf = session["csrf"]
        response = self.client.post("/login", base_url=self.base, data={
            "username": "admin", "password": "correct-horse-battery", "csrf": csrf,
        })
        self.assertEqual(response.status_code, 302)
        with self.client.session_transaction(base_url=self.base) as session:
            return session["csrf"]

    def test_local_health_checks_real_database_access(self):
        path = "/_local_health"
        self.assertEqual(self.client.get(path, base_url=self.base).status_code, 200)
        with tempfile.TemporaryDirectory() as directory:
            broken = Path(directory) / "panel.db"
            broken.write_bytes(b"invalid sqlite data")
            with patch.object(panel, "DB_PATH", broken):
                self.assertEqual(self.client.get(path, base_url=self.base).status_code, 503)
            self.assertEqual(broken.read_bytes(), b"invalid sqlite data")
        self.assertEqual(self.client.get(path, base_url=self.base,
            environ_overrides={"REMOTE_ADDR": "192.0.2.1"}).status_code, 404)

    def test_customer_device_limit_accepts_ten_and_rejects_out_of_range(self):
        csrf = self.sign_in()
        path = "/api/users/customer/limit"
        reference = {"expected_profile": "P" * 43}
        with patch.object(panel, "helper", return_value={"max_same_clients": 10}) as helper:
            response = self.client.post(path, base_url=self.base, json={**reference, "max_same_clients": 10}, headers={"X-CSRF-Token": csrf})
            self.assertEqual(response.status_code, 200)
            helper.assert_called_once_with({**reference, "op": "set_limit", "username": "customer", "max_same_clients": 10})
            for value in (0, 11, True, 2.5):
                response = self.client.post(path, base_url=self.base, json={**reference, "max_same_clients": value}, headers={"X-CSRF-Token": csrf})
                self.assertEqual(response.status_code, 400)
            self.assertEqual(helper.call_count, 1)

    def test_panel_edits_pin_original_customer_even_after_refresh(self):
        headers = {"X-CSRF-Token": self.sign_in()}
        reference = {"expected_profile": "Q" * 43}
        for path, op, data in (
            ("limit", "set_limit", {"max_same_clients": 2}),
            ("password", "reset_password", {"password": "test"}),
            ("expiry", "set_expiry", {"days": 7, "expected_expiry": None}),
            ("expiry", "set_expiry", {"expires_at": None, "expected_expiry": 123}),
            ("expiry", "set_expiry", {"renew_from": 123}),
            ("status", "enable_user", {"active": True}),
            ("status", "disable_user", {"active": False}),
            ("disconnect", "disconnect_user_sessions", {}),
        ):
            url = "/api/users/alice/" + path
            with self.subTest(path=path, op=op), patch.object(panel, "helper", return_value={}) as helper:
                for invalid in ({}, {"expected_profile": None}, {"expected_profile": []}, {"expected_profile": "short"}):
                    response = self.client.post(url, base_url=self.base, headers=headers, json={**data, **invalid})
                    self.assertEqual(response.status_code, 400)
                helper.assert_not_called()
                body = {**data, **reference}
                self.assertEqual(self.client.post(url, base_url=self.base, headers=headers, json=body).status_code, 200)
                helper.assert_called_once_with({"op": op, "username": "alice", **reference,
                                                **(data if path != "status" else {})})
                helper.side_effect = RuntimeError("Customer changed. Refresh the customer list.")
                stale = self.client.post(url, base_url=self.base, headers=headers, json=body)
                self.assertEqual(stale.status_code, 409)
                self.assertEqual(stale.get_json()["code"], "customer_changed")
                self.assertNotIn(reference["expected_profile"], stale.get_data(as_text=True))

    def test_token_api_keeps_username_based_edits(self):
        token_file = SimpleNamespace(read_text=lambda **kwargs: "test-token")
        with patch.object(panel, "helper", return_value={}) as helper, patch.object(panel, "API_TOKEN_FILE", token_file):
            result = self.client.post("/api/v1/customers/alice/limit", base_url=self.base,
                                      headers={"Authorization": "Bearer test-token"}, json={"max_same_clients": 10})
            self.assertEqual(result.status_code, 200)
            helper.assert_called_once_with({"op": "set_limit", "username": "alice", "max_same_clients": 10})

    def test_login_and_authentication_required(self):
        response = self.client.get("/api/state", base_url=self.base)
        self.assertEqual(response.status_code, 401)
        csrf = self.sign_in()
        response = self.client.get("/", base_url=self.base)
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"M\xc3\xbc\xc5\x9fteriler", response.data)
        self.assertTrue(csrf)

    def test_admin_session_persists_on_reopen_and_expires_30_days_after_login(self):
        self.sign_in()
        with self.client.session_transaction(base_url=self.base) as session:
            started = session["login_at"]
            self.assertTrue(session.permanent)
        cookie = self.client.get_cookie(panel.app.config["SESSION_COOKIE_NAME"], domain="panel.example.test")
        self.assertAlmostEqual(cookie.expires.timestamp(), started + 30 * 86400, delta=3)
        self.assertTrue(cookie.secure and cookie.http_only)
        self.assertEqual(cookie.same_site, "Lax")
        reopened = panel.app.test_client()
        reopened.set_cookie(cookie.key, cookie.value, domain="panel.example.test")
        self.assertFalse(panel.app.config["SESSION_REFRESH_EACH_REQUEST"])
        with patch.object(panel.time, "time", return_value=started + 30 * 86400 - 1):
            response = reopened.get("/login", base_url=self.base)
            self.assertEqual(response.location, "/")
            self.assertNotIn("Set-Cookie", response.headers)
            self.assertEqual(reopened.get("/", base_url=self.base).status_code, 200)
        with patch.object(panel.time, "time", return_value=started + 30 * 86400):
            self.assertEqual(reopened.get("/api/state", base_url=self.base).status_code, 401)

    def test_speed_test_job_requires_admin_and_csrf(self):
        path = "/api/diagnostics/tunnel-speed?gateway=relay.example.test"
        self.assertEqual(self.client.get(path, base_url=self.base).status_code, 401)
        csrf = self.sign_in()
        self.assertEqual(self.client.post(path, base_url=self.base, json={}).status_code, 400)
        with patch.object(panel, "helper", return_value={"phase": "queued"}) as helper:
            response = self.client.post(path, base_url=self.base, json={}, headers={"X-CSRF-Token": csrf})
            self.assertEqual(response.get_json(), {"phase": "queued"})
            helper.assert_called_once_with({"op": "tunnel_speed_start", "gateway": "relay.example.test"})

    def test_manual_update_check_bypasses_the_cached_github_version(self):
        self.sign_in()
        panel.available_release.cache_clear()
        self.addCleanup(panel.available_release.cache_clear)
        with patch.object(panel, "PANEL_VERSION", "1.5.1"), \
                patch.object(panel, "latest_release", side_effect=["1.5.0", "1.5.2"]) as lookup:
            old = self.client.get("/api/update", base_url=self.base).get_json()
            cached = self.client.get("/api/update", base_url=self.base).get_json()
            fresh = self.client.get("/api/update?refresh=1", base_url=self.base).get_json()
        self.assertEqual(old["latest"], "1.5.0")
        self.assertEqual(cached["checked_at"], old["checked_at"])
        self.assertEqual(fresh["latest"], "1.5.2")
        self.assertTrue(fresh["available"])
        self.assertEqual(lookup.call_count, 2)

    def test_interrupted_release_can_be_rechecked_without_offering_a_downgrade(self):
        self.sign_in()
        with patch.object(panel, "PANEL_VERSION", "1.8.95"), patch.object(panel, "helper") as helper:
            for phase, stage, latest, offered in (
                ("interrupted", "installing", "1.8.95", True),
                ("failed", "health", "1.8.95", True),
                ("failed", "rollback", "1.8.95", False),
                ("interrupted", "installing", "1.8.94", False),
                ("interrupted", "installing", None, False),
                ("installed", "complete", "1.8.95", False),
                ("interrupted", "installing", "1.8.97", True),
            ):
                status = {"phase": phase, "stage": stage}
                with self.subTest(status=status, latest=latest), patch.object(panel, "read_status", return_value=status), \
                        patch.object(panel, "available_release", return_value=(latest, 1)):
                    result = self.client.get("/api/update", base_url=self.base).get_json()
                    self.assertIs(result["available"], offered)
                    self.assertEqual(result["status"], status)
            helper.assert_not_called()

    def test_dns_repair_requires_csrf_and_uses_the_fixed_helper_operation(self):
        csrf = self.sign_in()
        path = "/api/diagnostics/repair-dns"
        with patch.object(panel, "helper", return_value={"changed": True, "dns": ["1.1.1.1"]}) as helper:
            self.assertEqual(self.client.post(path, base_url=self.base).status_code, 400)
            result = self.client.post(path, base_url=self.base, headers={"X-CSRF-Token": csrf})
        self.assertEqual(result.status_code, 200)
        helper.assert_called_once_with({"op": "repair_dns"})

    def test_disconnect_session_requires_admin_and_csrf(self):
        path = "/api/users/alice/disconnect"
        self.client.get("/login", base_url=self.base)
        with self.client.session_transaction(base_url=self.base) as session:
            visitor_csrf = session["csrf"]
        self.assertEqual(self.client.post(path, base_url=self.base,
                                         headers={"X-CSRF-Token": visitor_csrf}).status_code, 401)
        csrf = self.sign_in()
        with patch.object(panel, "helper", return_value={"disconnected": 1}) as helper:
            self.assertEqual(self.client.post(path, base_url=self.base).status_code, 400)
            result = self.client.post(path, base_url=self.base, headers={"X-CSRF-Token": csrf})
        self.assertEqual(result.status_code, 200)
        helper.assert_called_once_with({"op": "disconnect_user_sessions", "username": "alice"})

    def test_update_progress_does_not_query_github(self):
        path = "/api/update/status"
        self.assertEqual(self.client.get(path, base_url=self.base).status_code, 401)
        self.sign_in()
        status = {"phase": "running", "stage": "downloading", "run_id": "sample"}
        with patch.object(panel, "read_status", return_value=status), patch.object(panel, "latest_release") as lookup:
            result = self.client.get(path, base_url=self.base)
        self.assertEqual(result.get_json()["status"], status)
        lookup.assert_not_called()

    def test_csrf_rejects_mutation(self):
        self.sign_in()
        response = self.client.post("/api/users", base_url=self.base, json={"username": "valid", "password": "long-password"})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.get_json()["code"], "invalid_csrf")

    def test_expired_login_form_returns_fresh_html_without_authenticating(self):
        self.client.get("/login", base_url=self.base)
        with self.client.session_transaction(base_url=self.base) as session:
            stale_token = session.pop("csrf")
        form = {"username": "admin", "password": "correct-horse-battery", "csrf": stale_token}
        response = self.client.post("/login", base_url=self.base, data=form, follow_redirects=True)
        self.assertEqual(response.history[0].status_code, 303)
        self.assertEqual(response.request.path, "/login")
        self.assertIn("Giriş sayfası yenilendi", response.get_data(as_text=True))
        self.assertEqual(response.headers["Cache-Control"], "no-store, private")
        self.assertEqual(response.history[0].headers["Cache-Control"], "no-store, private")
        with self.client.session_transaction(base_url=self.base) as session:
            self.assertNotIn("admin", session)
            self.assertNotEqual(session["csrf"], stale_token)
        self.sign_in()
        self.assertEqual(self.client.get("/", base_url=self.base).headers["Cache-Control"], "no-store, private")

    def test_stale_logout_form_keeps_session_and_returns_to_panel(self):
        token = self.sign_in()
        stale = self.client.post("/logout", base_url=self.base, data={"csrf": "stale"})
        self.assertEqual(stale.status_code, 303)
        self.assertEqual(stale.location, "/")
        self.assertEqual(self.client.get("/", base_url=self.base).status_code, 200)
        self.client.post("/logout", base_url=self.base, data={"csrf": token})
        self.assertEqual(self.client.get("/api/state", base_url=self.base).status_code, 401)

    def test_node_management_requires_admin_session_and_csrf(self):
        path = "/api/nodes"
        new_node = {"name": "Standby", "host": "standby.example.test", "port": "443", "op": "state"}
        self.assertEqual(self.client.get(path, base_url=self.base).status_code, 401)
        csrf = self.sign_in()
        self.assertEqual(self.client.post(path, base_url=self.base, json=new_node).status_code, 400)
        with patch.object(panel, "helper", return_value={"key": "fixture-key"}) as helper:
            response = self.client.post(path, base_url=self.base, json=new_node, headers={"X-CSRF-Token": csrf})
            self.assertEqual(response.get_json(), {"key": "fixture-key"})
            self.assertIn("no-store", response.headers["Cache-Control"])
            helper.assert_called_once_with({"op": "add_node", "name": new_node["name"], "host": new_node["host"], "port": "443"})

    def test_tunnel_sync_uses_its_own_secret_and_admin_routes_require_csrf(self):
        self.assertEqual(self.client.get("/api/tunnel", base_url=self.base).status_code, 401)
        csrf = self.sign_in()
        self.assertEqual(self.client.post("/api/tunnel/route", base_url=self.base, json={}).status_code, 400)
        self.assertEqual(self.client.post("/api/tunnel/remove", base_url=self.base, json={}).status_code, 400)
        with patch.object(panel, "helper", return_value={"status": {"domain": None}}) as helper:
            result = self.client.post("/api/tunnel/remove", base_url=self.base,
                                      json={"op": "tunnel_key", "gateway": "relay.example.test", "force": True},
                                      headers={"X-CSRF-Token": csrf})
            self.assertEqual(result.status_code, 200)
            helper.assert_called_once_with({"op": "tunnel_remove", "gateway": "relay.example.test", "force": True})
        path = "/api/tunnel/sync"
        key = "a" * 43
        with patch.object(panel, "helper", return_value={"desired": None}) as helper:
            self.assertEqual(self.client.post(path, base_url=self.base, json={}).status_code, 401)
            result = self.client.post(path, base_url=self.base, json={"applied": "b" * 24, "peer_config": True},
                                      headers={"Authorization": f"Bearer {key}"})
            self.assertEqual(result.status_code, 200)
        helper.assert_called_once_with({"op": "tunnel_sync", "key": key, "applied": "b" * 24,
                                        "attempt": None, "error": None, "peer_config": True,
                                        "wireguard_key": None, "forwarding_ready": None})

    def test_tunnel_policy_and_user_transfer_require_admin_and_guarded_references(self):
        path, single = "/api/tunnel-policy", "/api/users/alice/tunnel"
        self.assertEqual(self.client.get(path, base_url=self.base).status_code, 401)
        headers = {"X-CSRF-Token": self.sign_in()}
        member = {"username": "alice", "expected_profile": "A" * 43}
        policy = {"gateway": "one.example.test", "managed": True, "members": [member],
                  "default": "one.example.test", "revision": "b" * 64}
        transfer = {"tunnel": "two.example.test", "expected_profile": member["expected_profile"],
                    "revision": policy["revision"]}
        with patch.object(panel, "helper", return_value={"gateways": []}) as helper:
            response = self.client.get(path, base_url=self.base)
            self.assertEqual(response.get_json(), {"gateways": []})
            self.assertIn("no-store", response.headers["Cache-Control"])
            helper.assert_called_once_with({"op": "tunnel_policy"})
            for url, data, operation in ((path, policy, {"op": "set_tunnel_policy"}),
                                         (single, transfer, {"op": "set_user_tunnel", "username": "alice"})):
                helper.reset_mock()
                self.assertEqual(self.client.post(url, base_url=self.base, json=data).status_code, 400)
                for bad in ({"op": "delete_user"}, {"username": "other"}, {"revision": None}, {"revision": ""}):
                    response = self.client.post(url, base_url=self.base, json={**data, **bad}, headers=headers)
                    self.assertEqual(response.get_json()["code"], "tunnel_invalid")
                helper.assert_not_called()
                self.assertEqual(self.client.post(url, base_url=self.base, json=data, headers=headers).status_code, 200)
                helper.assert_called_once_with({**operation, **data})
            for bad in ({"gateway": ""}, {"managed": 1}, {"default": False}, {"members": None},
                        {"members": [member, member]}, {"members": [{"username": "alice"}]},
                        {"members": [{**member, "key": "other"}]}, {"members": ["alice"]}):
                response = self.client.post(path, base_url=self.base, json={**policy, **bad}, headers=headers)
                self.assertEqual(response.get_json()["code"], "tunnel_invalid")
            for bad in ({"tunnel": []}, {"expected_profile": "short"}, {"tunnel": None}):
                response = self.client.post(single, base_url=self.base, json={**transfer, **bad}, headers=headers)
                self.assertEqual(response.get_json()["code"], "tunnel_invalid")
            self.assertEqual(helper.call_count, 1)
            bulk = {**policy, "members": [{"username": f"client{i}", "expected_profile": f"{i:043d}"}
                                         for i in range(120)]}
            response = self.client.post(path, base_url=self.base, json=bulk, headers=headers)
            self.assertEqual(response.status_code, 200)
            helper.assert_called_with({"op": "set_tunnel_policy", **bulk})
            helper.side_effect = RuntimeError("tunnel_changed")
            response = self.client.post(single, base_url=self.base, json={**transfer, "tunnel": ""}, headers=headers)
            self.assertEqual(response.status_code, 409)
            self.assertEqual(response.get_json()["code"], "tunnel_changed")
            self.assertEqual(helper.call_args.args[0]["tunnel"], "")
        with panel.app.test_request_context():
            panel.record_event({"op": "set_tunnel_policy", **policy})
            panel.record_event({"op": "set_user_tunnel", "username": "alice", **transfer})
            events = panel.recent_events(2)
            self.assertIn("alice", events[0]["detail"])
            self.assertIn(transfer["tunnel"], events[0]["detail"])
            self.assertIn(policy["gateway"], events[1]["detail"])
            self.assertNotIn(member["expected_profile"], str(events))
            self.assertNotIn(policy["revision"], str(events))

    def test_customer_creation_supports_explicit_and_default_tunnels_for_admin_and_reseller(self):
        routes = [("/api/users", {"X-CSRF-Token": self.sign_in()}),
                  ("/api/v1/customers", {"Authorization": "Bearer test-token"})]
        token_file = SimpleNamespace(read_text=lambda **kwargs: "test-token")
        credential = {"username": "alice", "password": "test-password"}
        assignment = {"tunnel": "first.example.test", "tunnel_domain": "new.example.test"}
        account = {"profile_token": "P" * 43, "setup_token": "S" * 43, **assignment}
        network = {"subscription_base_url": self.base}
        with patch.object(panel, "API_TOKEN_FILE", token_file):
            for path, headers in routes:
                for options in ({}, {"tunnel": assignment["tunnel"], "tunnel_revision": "e" * 64}):
                    with patch.object(panel, "helper", side_effect=[network, dict(account)]) as helper:
                        res = self.client.post(path, base_url=self.base, json={**credential, **options}, headers=headers)
                        self.assertEqual(res.status_code, 201)
                        data = res.get_json()
                        self.assertEqual(data["tunnel_domain"], assignment["tunnel_domain"])
                        self.assertNotIn("shared_profile_url", data)
                        self.assertNotIn("setup_token", data)
                        self.assertNotIn("password", data)
                        self.assertEqual("setup_url" in data, path == "/api/users")
                        helper.assert_called_with({"op": "add_user", **credential, "days": None,
                                                   "max_same_clients": 1, **options})
                with patch.object(panel, "helper", side_effect=[network, RuntimeError("tunnel_unavailable")]) as helper:
                    for bad in ({"tunnel": None}, {"tunnel": ["other"]}, {"tunnel_revision": False}):
                        response = self.client.post(path, base_url=self.base, json={**credential, **bad}, headers=headers)
                        self.assertEqual(response.get_json()["code"], "tunnel_invalid")
                    helper.assert_not_called()
                    response = self.client.post(path, base_url=self.base, json=credential, headers=headers)
                    self.assertEqual(response.status_code, 409)
                    self.assertEqual(response.get_json()["code"], "tunnel_unavailable")
            state = {"users": [{"username": "alice", **account}], "settings": network,
                     "tunnel_policy": {"default": assignment["tunnel"], "revision": "r" * 64}}
            with patch.object(panel, "helper", return_value=state):
                data = self.client.get("/api/v1/customers", base_url=self.base, headers=routes[1][1]).get_json()
            self.assertEqual(data["customers"][0]["tunnel"], assignment["tunnel"])
            self.assertEqual(data["customers"][0]["tunnel_domain"], assignment["tunnel_domain"])
            self.assertNotIn("tunnel_policy", data)
            self.assertNotIn(account["setup_token"], str(data))

    def test_node_update_requires_csrf_and_the_confirmed_published_version(self):
        csrf = self.sign_in()
        path = f"/api/nodes/{'a' * 24}/update"
        headers = {"X-CSRF-Token": csrf}
        with patch.object(panel, "available_release", return_value=("1.7.5", 1)), \
                patch.object(panel, "helper", return_value={"phase": "queued", "version": "1.7.5"}) as helper:
            self.assertEqual(self.client.post(path, base_url=self.base, json={"version": "1.7.5"}).status_code, 400)
            self.assertEqual(self.client.post(path, base_url=self.base, headers=headers,
                                             json={"version": "1.7.6"}).status_code, 409)
            result = self.client.post(path, base_url=self.base, headers=headers, json={"version": "1.7.5"})
        self.assertEqual(result.status_code, 200)
        helper.assert_called_once_with({"op": "queue_node_update", "id": "a" * 24, "version": "1.7.5"})

    def test_node_sync_accepts_only_a_well_formed_bearer_key_over_tls(self):
        path = "/api/nodes/sync"
        key = "d" * 24 + "." + "x" * 43
        header = {"Authorization": f"Bearer {key}"}
        with patch.object(panel, "helper", return_value=None) as helper:
            self.assertEqual(self.client.post(path, base_url=self.base, json={}).status_code, 401)
            self.assertEqual(self.client.post(path, base_url="http://panel.example.test", headers=header, json={}).status_code, 401)
            helper.assert_not_called()
            self.assertEqual(self.client.post(path, base_url=self.base, headers=header, json={}).status_code, 401)
            self.assertEqual(helper.call_args.args[0]["key"], key)
            self.assertEqual(helper.call_args.args[0]["op"], "sync_node")
        with patch.object(panel, "helper", return_value={"host": "node.example.test"}):
            result = self.client.post(path, base_url=self.base, headers=header, json={})
            self.assertEqual(result.status_code, 200)
            self.assertIn("no-store", result.headers["Cache-Control"])

    def test_node_key_requires_login_csrf_and_disables_caching(self):
        path = "/api/nodes/fixture/key"
        csrf = self.sign_in()
        self.assertEqual(self.client.post(path, base_url=self.base).status_code, 400)
        with patch.object(panel, "helper", return_value={"key": "fixture-key"}) as helper:
            answer = self.client.post(path, base_url=self.base, headers={"X-CSRF-Token": csrf})
            self.assertEqual(answer.get_json(), {"key": "fixture-key"})
            self.assertIn("no-store", answer.headers["Cache-Control"])
            helper.assert_called_once_with({"op": "reveal_node_key", "id": "fixture"})

    def test_node_usage_allows_larger_authenticated_reports_without_admin_csrf(self):
        path = "/api/nodes/usage"
        report = {"sample_time": 10, "users": {f"user_{i}": {"upload": 50, "device_history": [{"model": "Galaxy S24"}] * 50} for i in range(1000)}}
        key = "a" * 24 + "." + "b" * 43
        self.assertEqual(self.client.post(path, base_url=self.base, json=report).status_code, 401)
        with patch.object(panel, "helper", return_value={"received": True}) as helper:
            response = self.client.post(path, base_url=self.base, json=report, headers={"Authorization": f"Bearer {key}"})
            self.assertEqual(response.get_json(), {"received": True})
            helper.assert_called_once_with({"op": "node_usage", "key": key, "usage": report})

    def test_login_has_only_the_new_brand_heading(self):
        page = self.client.get("/login", base_url=self.base)
        self.assertIn(b'<h1 class="login-brand">UserrTM Servers</h1>', page.data)
        self.assertNotIn(b'brand-mark', page.data)
        self.assertNotIn(b'login-help', page.data)

    def test_password_change_requires_current_password(self):
        csrf = self.sign_in()
        response = self.client.post("/api/admin/password", base_url=self.base, json={
            "current": "wrong", "new": "replacement-password",
        }, headers={"X-CSRF-Token": csrf})
        self.assertEqual(response.status_code, 400)
        self.assertIn("Mevcut", response.get_json()["error"])

    def test_admin_rejects_a_short_password_and_retains_current_credentials(self):
        csrf = self.sign_in()
        response = self.client.post("/api/admin/password", base_url=self.base, json={
            "current": "correct-horse-battery", "new": "123",
        }, headers={"X-CSRF-Token": csrf})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.get_json()["code"], "admin_password_policy")
        con = panel.db()
        row = con.execute("SELECT password_hash FROM admins WHERE username='admin'").fetchone()
        con.close()
        self.assertFalse(panel.check_password_hash(row["password_hash"], "123"))
        self.assertTrue(panel.check_password_hash(row["password_hash"], "correct-horse-battery"))

    def test_customer_profile_url_serves_their_server_profile(self):
        profile = {"username": "alice", "endpoints": [{"host": "vpn.example.com", "port": 443}]}
        with patch.object(panel, "helper", return_value=profile):
            response = self.client.get("/customer-profile/" + "A" * 43 + ".xml", base_url=self.base)
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"vpn.example.com", response.data)
        namespace = {"a": "http://schemas.xmlsoap.org/encoding/"}
        profile_xml = panel.ET.fromstring(response.data)
        reconnect = profile_xml.find("a:ClientInitialization/a:AutoReconnect", namespace)
        self.assertEqual(reconnect.text, "true")
        self.assertEqual(reconnect.find("a:AutoReconnectBehavior", namespace).text, "ReconnectAfterResume")
        self.assertIsNone(profile_xml.find(".//a:AlwaysOn", namespace))
        self.assertEqual(response.headers["Cache-Control"], "no-store, private")

    def test_assigned_customer_xml_and_mobile_links_never_expose_alternative_tunnels(self):
        setup = "/setup/" + "S" * 43
        xml = "/customer-profile/" + "P" * 43 + ".xml"
        for domain in ("one.example.test", "renamed.example.test", "two.example.test"):
            details = {"network": {"subscription_base_url": self.base, "backup_host": "spare.example.test"},
                       "username": "alice", "profile_token": "P" * 43, "tunnel": "original.example.test",
                       "tunnel_domain": domain, "endpoints": [{"host": domain, "port": 443}]}
            with patch.object(panel, "helper", return_value=details):
                profile = self.client.get(xml, base_url=self.base)
                servers = panel.ET.fromstring(profile.data).findall(".//{*}HostAddress")
                self.assertEqual([server.text for server in servers], [domain])
                for client in ("cisco", "openconnect"):
                    response = self.client.get(setup, query_string={"client": client}, base_url=self.base)
                    text = response.get_data(as_text=True)
                    self.assertEqual(response.status_code, 200)
                    self.assertIn(domain, text)
                    self.assertNotIn("spare.example.test", text)
                    self.assertNotIn("original.example.test", text)
                    self.assertNotIn('id="setup-backups-title"', text)
        for endpoints in ([], [{"host": "spare.example.test"}], [*details["endpoints"], {"host": "spare.example.test"}]):
            with patch.object(panel, "helper", return_value={**details, "endpoints": endpoints}), \
                    patch.object(panel.app.logger, "exception"):
                for path in (xml, setup + "?client=openconnect", setup + "?client=cisco"):
                    response = self.client.get(path, base_url=self.base)
                    self.assertEqual(response.status_code, 503)
                    self.assertNotIn(b"spare.example.test", response.data)

    def test_removed_local_routes_do_not_appear_in_profiles_or_setup(self):
        setup_token, profile_token = "S" * 43, "P" * 43
        setup = {
            "network": {"subscription_base_url": self.base, "local_routes_enabled": True},
            "endpoints": [{"host": "vpn.example.test", "port": 443}],
            "username": "alice", "password": "test-password", "profile_token": profile_token,
        }
        android = {"User-Agent": "Mozilla/5.0 (Android 16)"}
        profile_path = "/customer-profile/" + profile_token + ".xml"
        with patch.object(panel, "helper", return_value=setup):
            for path in ("/profile.xml", profile_path):
                xml = self.client.get(path, base_url=self.base)
                self.assertEqual(xml.status_code, 200)
                root = panel.ET.fromstring(xml.data)
                self.assertIsNone(root.find("{*}ClientInitialization/{*}LocalLanAccess"))
                download = self.client.get(path + "?download=1", base_url=self.base)
                self.assertEqual(download.data, xml.data)
                self.assertTrue(download.headers["Content-Disposition"].startswith("attachment;"))
            page = self.client.get("/setup/" + setup_token, query_string={"client": "cisco"}, base_url=self.base, headers=android)
            self.assertNotIn(b'class="setup-route-profile"', page.data)
            self.assertEqual(page.data.count(b'href="anyconnect:import?'), 1)

    def test_create_and_copy_use_the_primary_subscription_url_even_after_switching_vpn(self):
        csrf = self.sign_in()
        tokens = {"alice": "A" * 43, "bob": "B" * 43}
        setup_tokens = {"alice": "C" * 43, "bob": "D" * 43}
        sub_base = "https://sub.example.test:8443"
        profile_path = f"/customer-profile/{tokens['alice']}.xml"
        shared_path = "/profile.xml"
        vpn_host = "vpn-primary.example.test"

        def helper(payload):
            nonlocal sub_base
            if payload["op"] == "save_network":
                sub_base = payload["subscription_base_url"]
                return {"settings": {"subscription_base_url": sub_base}}
            if payload["op"] == "network":
                return {"subscription_base_url": sub_base}
            if payload["op"] == "add_user":
                name = payload["username"]
                return {"profile_token": tokens[name], "setup_token": setup_tokens[name]}
            if payload["op"] == "state":
                return {
                    "settings": {"subscription_base_url": sub_base, "primary_host": vpn_host},
                    "users": [{"username": name, "profile_token": token, "setup_token": setup_tokens[name]}
                              for name, token in tokens.items()],
                }
            if payload["op"] == "customer_profile":
                return {"username": "alice", "endpoints": [{"host": vpn_host, "port": 443}]}
            if payload["op"] == "profile":
                return {"endpoints": [{"host": vpn_host, "port": 443}, {"host": "vpn-spare.example.test", "port": 4443}]}
            self.fail(f"Unexpected helper operation: {payload['op']}")

        credentials = {"username": "alice", "password": "test-password"}
        token_file = SimpleNamespace(read_text=lambda **kwargs: "test-token")
        with patch.object(panel, "helper", side_effect=helper), patch.object(panel, "API_TOKEN_FILE", token_file):
            sellers = {"Authorization": "Bearer test-token"}
            for path, headers in [("/api/users", {"X-CSRF-Token": csrf}), ("/api/v1/customers", sellers)]:
                response = self.client.post(path, base_url=self.base, json=credentials, headers=headers)
                self.assertEqual(response.status_code, 201)
                self.assertEqual(response.get_json()["profile_url"], sub_base + profile_path)
                if path == "/api/users":
                    self.assertEqual(response.get_json()["shared_profile_url"], sub_base + shared_path)
                    self.assertEqual(response.get_json()["setup_url"], sub_base + "/setup/" + setup_tokens["alice"])
            second = self.client.post("/api/users", base_url=self.base, json={**credentials, "username": "bob"},
                                      headers={"X-CSRF-Token": csrf})
            self.assertEqual(second.status_code, 201)
            self.assertEqual(second.get_json()["shared_profile_url"], sub_base + shared_path)
            self.assertEqual(second.get_json()["setup_url"], sub_base + "/setup/" + setup_tokens["bob"])

            anonymous = panel.app.test_client()
            result = anonymous.get(shared_path, base_url=sub_base)
            self.assertEqual(result.status_code, 200)
            self.assertIn(b"vpn-primary.example.test", result.data)
            self.assertIn(b"vpn-spare.example.test:4443", result.data)
            self.assertNotIn(b"test-password", result.data)
            self.assertNotIn(b"alice", result.data)
            self.assertEqual(result.headers["Cache-Control"], "no-store")

            vpn_host = "vpn-backup.example.test"
            for path, key, headers in [("/api/state", "users", {}), ("/api/v1/customers", "customers", sellers)]:
                response = self.client.get(path, base_url=self.base, headers=headers)
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.get_json()[key][0]["profile_url"], sub_base + profile_path)
                if path == "/api/state":
                    self.assertEqual(response.get_json()["shared_profile_url"], sub_base + shared_path)
                    self.assertEqual(response.get_json()["shared_setup_url"], sub_base + "/setup")
                    self.assertEqual(response.get_json()["users"][0]["setup_url"], sub_base + "/setup/" + setup_tokens["alice"])
            shared = anonymous.get(shared_path, base_url=sub_base)
            self.assertIn(b"vpn-backup.example.test", shared.data)
            self.assertNotIn(b"vpn-primary.example.test", shared.data)
            result = self.client.get(profile_path, base_url=sub_base)
            self.assertEqual(result.status_code, 200)
            self.assertIn(b"vpn-backup.example.test", result.data)

            new_base = "https://subscriptions.example.test"
            updated = self.client.post("/api/profile-settings", base_url=self.base,
                                       headers={"X-CSRF-Token": csrf},
                                       json={"subscription_base_url": new_base})
            self.assertEqual(updated.status_code, 200)
            state = self.client.get("/api/state", base_url=self.base).get_json()
            self.assertEqual(state["shared_setup_url"], new_base + "/setup")
            self.assertEqual(state["users"][0]["setup_url"], new_base + "/setup/" + setup_tokens["alice"])
            self.assertEqual(state["users"][0]["profile_url"], new_base + profile_path)

    def test_public_profile_origin_challenge_does_not_read_customer_data(self):
        nonce = "1" * 32
        key = panel.app.secret_key.encode()
        expected = hmac.new(key, ("subscription-origin:" + nonce).encode(), "sha256").hexdigest().encode()
        with patch.object(panel, "helper") as helper:
            response = self.client.get("/profile.xml", base_url=self.base,
                                       query_string={"verify_subscription": nonce})
            malformed = self.client.get("/profile.xml?verify_subscription=invalid", base_url=self.base)
            helper.assert_not_called()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data, expected)
        self.assertEqual(response.headers["Cache-Control"], "no-store, private")
        self.assertEqual(malformed.status_code, 400)

    def test_openconnect_setup_model_reaches_customer_list(self):
        account = {"username": "modeltest", "network": {"subscription_base_url": self.base},
                   "endpoints": [{"host": "vpn.example.test"}], "profile_token": "P" * 43}
        headers = {"Sec-CH-UA-Model": '"SM-S948B"', "Sec-CH-UA-Platform": '"Android"'}
        self.sign_in()
        with patch.object(panel, "helper", return_value=account):
            page = self.client.get("/setup/" + "S" * 43 + "?client=openconnect",
                                   base_url=self.base, headers=headers)
            self.assertEqual(page.status_code, 200)
            self.assertNotIn("const modelEndpoint", page.get_data(as_text=True))
            headers["Sec-CH-UA-Model"] = '"Android"'
            fallback = self.client.get("/setup/" + "S" * 43 + "?client=openconnect",
                                       base_url=self.base, headers=headers)
            self.assertIn("const modelEndpoint", fallback.get_data(as_text=True))
        with patch.object(panel, "helper", return_value={"users": [{"username": "modeltest", "setup_token": "S" * 43}, {"username": "other"}]}):
            customers = self.client.get("/api/customers", base_url=self.base).get_json()["users"]
        self.assertEqual(customers[0]["setup_device_model"], "SM-S948B")
        self.assertEqual(customers[0]["setup_device_platform"], "Android")
        self.assertNotIn("setup_device_model", customers[1])

    def test_openconnect_android_browser_model_is_explicit_and_personal(self):
        token = "Q" * 43
        account = {"username": "modelua", "network": {"subscription_base_url": self.base},
                   "endpoints": [{"host": "vpn.example.test"}], "profile_token": "P" * 43}
        personal = "/setup/" + token
        ua = "Mozilla/5.0 (Linux; Android 14; tr-TR; Redmi Note 12 Pro Build/UP1A.231005.007; wv)"
        with patch.object(panel, "helper", return_value=account), patch.object(panel, "save_setup_model") as save:
            for path in ("/setup?client=openconnect", personal, personal + "?client=cisco"):
                page = self.client.get(path, base_url=self.base, headers={"User-Agent": ua})
                self.assertEqual(page.status_code, 200)
                self.assertNotIn(b"const modelEndpoint", page.data)
            save.assert_not_called()
            path = personal + "?client=openconnect"
            for headers in ({}, {"User-Agent": ua.replace("Redmi Note 12 Pro", "K")},
                            {"User-Agent": "Mozilla/5.0 (Linux; Android 10; K)"},
                            {"User-Agent": ua, "Sec-CH-UA-Platform": '"Windows"'},
                            {"User-Agent": "Mozilla/5.0 (iPhone)", "Sec-CH-UA-Model": '"Pixel 8"',
                             "Sec-CH-UA-Platform": '"Android"'}):
                page = self.client.get(path, base_url=self.base, headers=headers)
                self.assertIn(b"const modelEndpoint", page.data)
                self.assertNotIn(b"reportDeviceModel('',", page.data)
            save.assert_not_called()
            for hint, expected in (("", "Redmi Note 12 Pro"), ("SM-S948B", "SM-S948B")):
                page = self.client.get(path, base_url=self.base,
                                       headers={"User-Agent": ua, "Sec-CH-UA-Model": f'"{hint}"'})
                self.assertNotIn(b"const modelEndpoint", page.data)
                self.assertIn(b"setup-device-model-note", page.data)
                save.assert_called_once_with("modelua", expected, "Android", token)
                save.reset_mock()

    def test_openconnect_javascript_report_rejects_platform_conflicts_and_revoked_token(self):
        token = "O" * 43
        path = "/setup/" + token + "/device-info"
        headers = {"Origin": self.base, "User-Agent": "Mozilla/5.0 (Linux; Android 10; K)"}
        with patch.object(panel, "helper", return_value={"username": "jsuser"}) as helper, \
                patch.object(panel, "save_setup_model") as save:
            for data in ({"model": ""}, {"model": "Pixel 9", "platform": "iOS"}):
                self.assertEqual(self.client.post(path, base_url=self.base, headers=headers, json=data).status_code, 400)
            helper.assert_not_called()
            helper.side_effect = panel.CustomerProfileNotFound()
            data = {"model": "Pixel 9"}
            self.assertEqual(self.client.post(path, base_url=self.base, headers=headers, json=data).status_code, 404)
            save.assert_not_called()
            helper.side_effect = None
            self.assertEqual(self.client.post(path, base_url=self.base, headers=headers, json=data).status_code, 204)
            helper.assert_called_with({"op": "customer_status", "token": token, "device_report": True})
            save.assert_called_once_with("jsuser", "Pixel 9", "Android", token)

    def test_setup_reports_are_scoped_to_account_even_on_same_second_reuse(self):
        for value in ("K", "Android SDK built for x86", "sdk_gphone64_x86_64", "emulator",
                      "generic_x86", "Linux", "Windows NT 10.0", "UP1A.231005.007", "Build/SM-S948B"):
            self.assertEqual(panel.valid_setup_model(value), "")
        for value in ("Android 14", "Android phone", "Android 15 tablet", "iOS 18.1", "iphone os 17_0", "phone", "unknown", "null", "(none)", "N/A"):
            self.assertEqual(panel.valid_setup_model(value), "")
        panel.save_setup_model("repeat", "Pixel 9", "Android", "A"*43)
        new_user = {"username": "repeat", "setup_token": "B"*43}
        panel.add_customer_profile_urls({"users": [new_user]})
        self.assertNotIn("setup_device_model", new_user)
        with panel.app.test_request_context():
            # A delayed audit write for the old account cannot erase the new report.
            panel.save_setup_model("repeat", "Pixel 9", "Android", new_user["setup_token"])
            panel.record_event({"op": "delete_user", "username": "repeat", "expected_profile": "A"*43})
        con = panel.db()
        try:
            report = con.execute("SELECT setup_hash FROM setup_device_reports WHERE username='repeat'").fetchone()
            self.assertEqual(report["setup_hash"], panel.sha256(new_user["setup_token"].encode()).hexdigest())
        finally:
            con.close()

    def test_single_delete_checks_csrf_and_passes_the_selected_profile(self):
        path = "/api/users/alice"
        headers = {"X-CSRF-Token": self.sign_in()}
        reference = {"expected_profile": "A" * 43}
        with patch.object(panel, "helper", return_value={"message": "ok"}) as helper:
            self.assertEqual(self.client.delete(path, base_url=self.base, json=reference).status_code, 400)
            for body in ({"force": "true"}, {"force": 1}, {"force": None}, {"all": True},
                         {"expected_profile": ""}, {"expected_profile": None}, {"expected_profile": ["A"*43]}):
                self.assertEqual(self.client.delete(path, base_url=self.base, headers=headers,
                                                    json=body).status_code, 400)
            helper.assert_not_called()
            self.assertEqual(self.client.delete(path, base_url=self.base, headers=headers, json=reference).status_code, 200)
            helper.assert_called_once_with({"op": "delete_user", "username": "alice", **reference})
            # An old page cannot safely select the current owner by username.
            for body in (None, {"force": True}, {"force": False}):
                response = self.client.delete(path, base_url=self.base, headers=headers, json=body)
                self.assertEqual(response.status_code, 428)
                self.assertEqual(response.get_json()["code"], "customer_changed")
            helper.assert_called_once_with({"op": "delete_user", "username": "alice", **reference})

    def test_profile_names_and_alternate_addresses(self):
        profile = panel.ET.fromstring(panel.build_profile([
            {"host": "one.example.test", "port": 443, "name": "Primary"},
            {"host": "two.example.test", "port": 443, "name": "Backup"},
        ]))
        self.assertEqual([x.text for x in profile.findall(".//{*}HostName")],
                         ["UserrTM Servers", "UserrTM Servers · two.example.test"])
        self.assertEqual([x.text for x in profile.findall(".//{*}HostAddress")],
                         ["one.example.test", "two.example.test"])

    def test_setup_pages_link_to_the_correct_xml_and_only_personal_pages_show_credentials(self):
        network = {"subscription_base_url": "https://sub.example.test:8443"}
        setup_token = "S" * 43
        profile_token = "P" * 43
        password = 'private<&"secret'
        configuration = {"network": network, "endpoints": [
            {"host": "2001:db8::10", "port": 4443}, {"host": "backup.example.test", "port": 443},
        ]}
        details = {**configuration, "username": "alice", "password": password, "profile_token": profile_token}
        with patch.object(panel, "helper", side_effect=[configuration, details]) as helper:
            shared = self.client.get("/setup", query_string={"client": "cisco"}, base_url=self.base)
            personal = self.client.get("/setup/" + setup_token, query_string={"client": "cisco"}, base_url=self.base)
        self.assertEqual(helper.call_args_list[0].args[0], {"op": "profile"})
        self.assertEqual(helper.call_args_list[1].args[0],
                         {"op": "customer_setup", "token": setup_token, "include_usage": False})
        self.assertNotIn("VPN giriş bilgileri", shared.get_data(as_text=True))
        self.assertIn('value="alice"', personal.get_data(as_text=True))
        self.assertIn("private&lt;&amp;&#34;secret", personal.get_data(as_text=True))
        for response, path in ((shared, "/profile.xml"), (personal, f"/customer-profile/{profile_token}.xml")):
            if response is personal:
                path += "?pick=" + panel.endpoint_key(configuration["endpoints"][0])
            self.assertEqual(response.status_code, 200)
            uri = "anyconnect:import?" + urlencode({"type": "profile", "uri": network["subscription_base_url"] + path})
            self.assertEqual(response.get_data(as_text=True).count(f'href="{escape(uri)}"'), 1)
            params = {"host": "[2001:db8::10]:4443"}
            if response is personal:
                params["prefill_username"] = "alice"
            text = response.get_data(as_text=True)
            nonce = re.search(r"'nonce-([^']+)'", response.headers["Content-Security-Policy"])
            self.assertIsNotNone(nonce)
            self.assertIn(f'<script nonce="{nonce[1]}">', text)
            connect = re.search(r'class="setup-connect" href="([^"]+)"', text)
            self.assertIsNotNone(connect)
            parsed = urlparse(unescape(connect[1]))
            self.assertEqual((parsed.scheme, parsed.path), ("anyconnect", "connect"))
            query = parse_qs(parsed.query)
            self.assertRegex(query.pop("name")[0], r"^UserrTM Servers [A-F0-9]{8}$")
            self.assertEqual(query, {key: [value] for key, value in params.items()})
            self.assertNotIn("prefill_password", text)
            self.assertEqual(response.headers["Cache-Control"], "no-store, private")
            self.assertEqual(response.headers["Referrer-Policy"], "no-referrer")

    def test_openconnect_offers_configured_alternates_on_both_setup_pages(self):
        endpoints = [{"host": "vpn.example.test"}, {"host": "standby.example.test", "port": 8443},
                     {"host": "2001:db8::10", "port": 443}]
        config = {"network": {"subscription_base_url": self.base}, "endpoints": endpoints}
        account = {**config, "username": "alice", "password": "personal-password", "profile_token": "P" * 43}
        for path, data in (("/setup", config), ("/setup/" + "S" * 43, account)):
            for lang in ("tr", "tk", "ru", "en"):
                with self.subTest(path=path, lang=lang), patch.object(panel, "helper", return_value=data):
                    response = self.client.get(path, base_url=self.base, query_string={"client": "openconnect"},
                                               headers={"Accept-Language": lang})
                    self.assertEqual(response.status_code, 200)
                    page = response.get_data(as_text=True)
                    self.assertIn(panel.SETUP_CLIENT_COPY[lang]["backup_servers"], page)
                    self.assertIn(panel.SETUP_CLIENT_COPY[lang]["backup_steps"], page)
                    self.assertIn(panel.SETUP_CLIENT_COPY[lang]["openconnect_add"], page)
                    self.assertIn(panel.SETUP_CLIENT_COPY[lang]["openconnect_note"], page)
                    self.assertIn('aria-describedby="setup-openconnect-target"', page)
                    self.assertIn("Connect → Selected server", page)
                    self.assertLess(page.index('id="setup-openconnect-target"'), page.index('href="openconnect://'))
                    links = re.findall(r'href="openconnect://([^"]+)" data-openconnect', page)
                    self.assertEqual(links, ["vpn.example.test", "standby.example.test:8443", "[2001:db8::10]"])
                    self.assertEqual("personal-password" in page, data is account)

    def test_openconnect_reopening_personal_link_uses_current_alternates(self):
        primary = {"host": "vpn.example.test"}
        standby = {"host": "alt.example.test", "port": 8443}
        account = {"network": {"subscription_base_url": self.base}, "username": "alice", "profile_token": "P" * 43}
        path = "/setup/" + "S" * 43 + "?client=openconnect"
        for endpoints, expected in (([primary, standby], ["vpn.example.test", "alt.example.test:8443"]),
                                    ([standby, primary], ["alt.example.test:8443", "vpn.example.test"]),
                                    ([standby], ["alt.example.test:8443"]),
                                    ([{"host": "2001:db8::1", "port": 4443}], ["[2001:db8::1]:4443"])):
            with patch.object(panel, "helper", return_value={**account, "endpoints": endpoints}):
                response = self.client.get(path, base_url=self.base)
            self.assertEqual(response.status_code, 200)
            page = response.get_data(as_text=True)
            self.assertEqual(re.findall(r'href="openconnect://([^"]+)"', page), expected)
            target = page.split('id="setup-openconnect-target"', 1)[1].split('</p>', 1)[0]
            self.assertIn(f'<strong dir="ltr">{expected[0]}</strong>', target)
            self.assertTrue(all(address not in target for address in expected[1:]))
            self.assertNotIn("alice", target)
            self.assertEqual(response.headers["Cache-Control"], "no-store, private")
            self.assertEqual('id="setup-backups-title"' in page, len(endpoints) > 1)
            self.assertEqual(panel.SETUP_CLIENT_COPY["tr"]["loopback_help"] in page, len(endpoints) == 1)

    def test_one_tap_connection_uses_latest_vpn_server_from_the_same_setup_link(self):
        configuration = {
            "network": {"subscription_base_url": self.base},
            "endpoints": [{"host": "active.example.test", "port": 4443},
                          {"host": "backup.example.test", "port": 443}],
        }
        token = "S" * 43
        setup_path = f"/setup/{token}"
        saved = {**configuration, "username": "alice", "profile_token": "P" * 43, "password": "test-password"}
        switched = {**saved, "endpoints": list(reversed(saved["endpoints"]))}
        legacy = {**saved, "password": None}
        android_headers = {"User-Agent": "Mozilla/5.0 (Linux; Android 16; Pixel)"}
        iphone_headers = {"User-Agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X)"}
        with patch.object(panel, "helper", side_effect=[configuration, saved, switched, legacy]):
            shared = self.client.get("/setup", query_string={"client": "cisco"}, base_url=self.base, headers=android_headers)
            personal = self.client.get(setup_path, query_string={"client": "cisco"}, base_url=self.base, headers=iphone_headers)
            after_switch = self.client.get(setup_path, query_string={"client": "cisco"}, base_url=self.base, headers=iphone_headers)
            missing_password = self.client.get(setup_path, query_string={"client": "cisco"}, base_url=self.base, headers=android_headers)
        names = []
        for response, server in ((shared, "active.example.test:4443"), (personal, "active.example.test:4443"),
                                 (after_switch, "backup.example.test"), (missing_password, "active.example.test:4443")):
            page = response.get_data(as_text=True)
            connect_links = re.findall(r'href="(anyconnect:connect\?[^"]+)"', page)
            self.assertEqual(len(connect_links), 1)
            params = parse_qs(urlparse(unescape(connect_links[0])).query)
            self.assertEqual(params["host"], [server])
            names.append(params["name"][0])
            self.assertIn(f'id="setup-server-address" value="{server}"', page)
            self.assertNotIn("AnyConnect’e ekle", page)
            self.assertNotIn("Sunucu adresi değiştiyse", page)
            self.assertNotIn("anyconnect://create", page)
            self.assertEqual(page.count('href="anyconnect:import?'), 1)
            self.assertNotIn("prefill_password", page)
        self.assertEqual(names[0], names[1])
        self.assertEqual(names[0], names[3])
        self.assertNotEqual(names[1], names[2])
        self.assertNotIn(b'id="setup-password"', shared.data)
        self.assertNotIn(b'id="setup-copy-password"', shared.data)
        self.assertIn(b"<code>active.example.test:4443</code>", after_switch.data)
        self.assertIn(b'id="setup-password" value="test-password"', personal.data)
        self.assertIn(b'id="setup-copy-password" data-copy="setup-password"', personal.data)
        self.assertIn(b'id="setup-password" value=""', missing_password.data)
        self.assertIn(b'id="setup-copy-password" disabled', missing_password.data)
        self.assertIn('placeholder="Parola kaydı yok"', missing_password.get_data(as_text=True))

    def test_setup_balance_only_on_private_choice_and_credentials_only_on_private_client(self):
        now = 1800000000
        account = {"username": "alice", "network": {"subscription_base_url": self.base},
                   "endpoints": [{"host": "vpn.example.test"}], "profile_token": "P" * 43,
                   "password": "test-manual-password", "expires_at": now + 3 * 86400 + 4 * 3600,
                   "usage": {"bytes": 1250000000, "partial": False}}
        cases = (("tr", "Kalan süre", "3 gün 4 sa", "Kullanılan trafik", "1,25 GB"),
                 ("tk", "Galan wagt", "3 gün 4 sag", "Ulanylan trafik", "1,25 GB"),
                 ("ru", "Осталось времени", "3 дн. 4 ч", "Расход трафика", "1,25 GB"),
                 ("en", "Time left", "3 d 4 h", "Data used", "1.25 GB"))
        with patch.object(panel, "helper", return_value=account) as helper, patch.object(panel.time, "time", return_value=now):
            for suffix in ("", "?client=cisco", "?client=openconnect"):
                shared = self.client.get("/setup" + suffix, base_url=self.base)
                self.assertNotIn(b'subscription-card', shared.data)
                self.assertNotIn(b'id="setup-password"', shared.data)
                self.assertNotIn(account["password"].encode(), shared.data)
                for language, *labels in cases:
                    response = self.client.get("/setup/" + "S" * 43 + suffix, base_url=self.base,
                                               headers={"Accept-Language": language})
                    body = response.get_data(as_text=True)
                    self.assertEqual(response.status_code, 200)
                    self.assertIn("no-store", response.headers["Cache-Control"])
                    if suffix:
                        self.assertIs(helper.call_args.args[0]["include_usage"], False)
                    else:
                        helper.assert_called_with({"op": "customer_status", "token": "S" * 43, "landing": True})
                    self.assertEqual('class="subscription-card"' in body, not suffix)
                    for label in labels:
                        self.assertEqual(f">{label}<" in body, not suffix)
                    self.assertEqual(account["password"] in body, bool(suffix))
                    if suffix:
                        self.assertNotIn("setup-summary", body)
                        self.assertNotIn('id="setup-reveal"', body)
                        self.assertNotIn("showSubscription(", body)

    def test_setup_balance_unlimited_last_hour_partial_and_unknown_values(self):
        with patch.object(panel.time, "time", return_value=100):
            self.assertEqual(panel.setup_summary({"expires_at": None, "usage": {"bytes": 0}}, "tk"),
                             {"remaining": "Möhletsiz", "used": "0 B"})
            self.assertEqual(panel.setup_summary({"expires_at": 105}, "tr"),
                             {"remaining": "1 dk", "used": "—"})
            self.assertEqual(panel.setup_summary({"expires_at": 3760, "usage": {"bytes": 5000, "partial": True}}, "en"),
                             {"remaining": "1 h 1 min", "used": "≥ 5 KB"})

    def test_personal_setup_offers_both_clients_before_showing_connection_details(self):
        token = "S" * 43
        account = {"username": "alice", "network": {"subscription_base_url": self.base},
                   "endpoints": [{"host": "vpn.example.test"}], "profile_token": "P" * 43,
                   "password": "test-manual-password"}
        with patch.object(panel, "helper", return_value=account):
            page = self.client.get("/setup/" + token, base_url=self.base)
        self.assertEqual(page.status_code, 200)
        for client in ("cisco", "openconnect"):
            self.assertIn(f'href="/setup/{token}?client={client}"', page.get_data(as_text=True))
        self.assertNotIn(b"test-manual-password", page.data)

    def test_setup_store_links_follow_device_and_language(self):
        setup = {
            "network": {"subscription_base_url": self.base},
            "endpoints": [{"host": "vpn.example.test", "port": 443}],
            "username": "alice", "password": "test-password", "profile_token": "P" * 43,
        }
        cases = (
            ("Linux; Android 16", "tr", "İndir", ("Google Play",), "/setup"),
            ("iPhone", "ru", "Скачать в", ("App Store",), "/setup/" + "S" * 43),
            ("iPad", "tk", "Ýükläp al", ("App Store",), "/setup"),
            ("Windows NT", "en", "Download on", ("Google Play", "App Store"), "/setup"),
        )
        stores = {
            "Google Play": "https://play.google.com/store/apps/details?id=com.cisco.anyconnect.vpn.android.avf",
            "App Store": "https://apps.apple.com/app/id1135064690",
        }
        with patch.object(panel, "helper", return_value=setup):
            for device, language, label, expected_stores, path in cases:
                with self.subTest(device=device, language=language):
                    response = self.client.get(path, query_string={"client": "cisco"}, base_url=self.base, headers={
                        "User-Agent": f"Mozilla/5.0 ({device})", "Accept-Language": language,
                    })
                    self.assertEqual(response.status_code, 200)
                    markup = response.get_data(as_text=True)
                    header = markup.split('<div class="setup-card-header">', 1)[1]
                    downloads = header.split('<details class="setup-language">', 1)[0]
                    self.assertEqual(downloads.count(f"<small>{label}</small>"), len(expected_stores))
                    for store, url in stores.items():
                        link = f'href="{url}" rel="noreferrer"'
                        self.assertEqual(link in downloads, store in expected_stores)
                    self.assertEqual(response.headers["Referrer-Policy"], "no-referrer")

    def test_invalid_personal_setup_link_shows_no_credentials(self):
        with patch.object(panel, "helper", side_effect=panel.CustomerProfileNotFound()):
            response = self.client.get("/setup/expired-link", base_url=self.base)
        self.assertEqual(response.status_code, 404)
        self.assertNotIn(b"anyconnect:import", response.data)
        self.assertNotIn(b"anyconnect:connect", response.data)

    def test_web_login_prefills_the_one_time_code_only_on_a_personal_page(self):
        data = {
            "network": {"subscription_base_url": self.base},
            "endpoints": [{"host": "vpn.example.test", "port": 443}],
            "username": "alice", "password": "test-manual-password", "profile_token": "P" * 43,
            "web_login_code": "test-one-time-code", "web_login_refresh_seconds": 90,
        }
        with patch.object(panel, "helper", return_value=data):
            personal = self.client.get("/setup/" + "S" * 43, query_string={"client": "cisco"}, base_url=self.base)
            shared = self.client.get("/setup", query_string={"client": "cisco"}, base_url=self.base)
        text = personal.get_data(as_text=True)
        link = re.search(r'class="setup-connect" href="([^"]+)"', text)
        params = parse_qs(urlparse(unescape(link[1])).query)
        self.assertEqual(params["prefill_username"], ["alice"])
        self.assertEqual(params["prefill_password"], ["test-one-time-code"])
        self.assertNotIn("test-manual-password", link[1])
        self.assertIn('value="test-manual-password"', text)
        self.assertIn("Giriş kodu otomatik doldurulur.", text)
        self.assertEqual(personal.headers["Cache-Control"], "no-store, private")
        self.assertNotIn(b"test-one-time-code", shared.data)
        self.assertNotIn(b"test-manual-password", shared.data)

    def test_setup_language_follows_browser_preferences_and_remembers_menu_choice(self):
        configuration = {
            "network": {"subscription_base_url": self.base},
            "endpoints": [{"host": "vpn.example.test", "port": 443}],
        }
        with patch.object(panel, "helper", return_value=configuration) as helper:
            for header, code, label in (
                ("ru-RU,en;q=0.8", "ru", "Подключиться через AnyConnect"),
                ("en-US", "en", "Connect with AnyConnect"),
                ("tr-TR", "tr", "AnyConnect’e bağlan"),
                ("de-DE,tk-TM;q=0.9,ru;q=0.4", "tk", "AnyConnect-e birik"),
                ("ru;q=0,es-ES", "tr", "AnyConnect’e bağlan"),
            ):
                response = self.client.get("/setup", query_string={"client": "cisco"}, base_url=self.base, headers={"Accept-Language": header})
                self.assertEqual(response.headers["Content-Language"], code)
                text = response.get_data(as_text=True)
                self.assertIn(f'<html lang="{code}">', text)
                self.assertIn(label, text)
                self.assertRegex(text, r'href="anyconnect:connect\?name=UserrTM%20Servers%20[A-F0-9]{8}&amp;host=vpn\.example\.test"')
            previous_calls = helper.call_count
            personal_path = "/setup/" + "S" * 43
            redirect = self.client.get(personal_path + "?lang=tk", base_url=self.base)
            self.assertEqual(redirect.status_code, 303)
            self.assertEqual(redirect.headers["Location"], personal_path)
            self.assertIn("Path=/setup", redirect.headers["Set-Cookie"])
            self.assertEqual(redirect.headers["Referrer-Policy"], "no-referrer")
            self.assertEqual(helper.call_count, previous_calls)
            response = self.client.get("/setup?lang=invalid", base_url=self.base, headers={"Accept-Language": "en-US"})
            self.assertEqual(response.headers["Content-Language"], "tk")

    def test_setup_opens_the_guide_for_the_detected_phone_and_hides_the_setup_logo(self):
        configuration = {
            "network": {"subscription_base_url": self.base},
            "endpoints": [{"host": "vpn.example.test", "port": 443}],
        }
        guide = '<details class="setup-guide" data-platform="{}"'
        iphone = guide.format("ios")
        android = guide.format("android")
        with patch.object(panel, "helper", return_value=configuration):
            response = self.client.get("/setup", query_string={"client": "cisco"}, base_url=self.base, headers={
                "User-Agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X)",
                "Accept-Language": "ru-RU",
            })
            text = response.get_data(as_text=True)
            self.assertIn(iphone + " open>", text)
            self.assertIn(android + ">", text)
            self.assertLess(text.index(iphone), text.index(android))
            self.assertIn("нажмите «Настройки» внизу экрана", text)
            self.assertIn("«Внешнее управление» выберите «Подсказка»", text)
            self.assertNotIn('class="brand-mark"', text)

            response = self.client.get("/setup", query_string={"client": "cisco"}, base_url=self.base, headers={
                "User-Agent": "Mozilla/5.0 (Linux; Android 16; Pixel)",
                "Accept-Language": "en",
            })
            text = response.get_data(as_text=True)
            self.assertIn(android + " open>", text)
            self.assertIn(iphone + ">", text)
            self.assertLess(text.index(android), text.index(iphone))
            self.assertIn("tap the ⋮ menu and choose Settings", text)

            text = self.client.get("/setup", query_string={"client": "cisco"}, base_url=self.base).get_data(as_text=True)
            self.assertIn(android + ">", text)
            self.assertIn(iphone + ">", text)
    def test_missing_primary_subscription_is_reported_before_creating_customer(self):
        csrf = self.sign_in()
        with patch.object(panel, "helper", return_value={"subscription_base_url": ""}) as helper:
            response = self.client.post("/api/users", base_url=self.base, headers={"X-CSRF-Token": csrf}, json={
                "username": "alice", "password": "test-password",
            })
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.get_json()["code"], "subscription_not_configured")
        helper.assert_called_once_with({"op": "network"})

    def test_customer_profile_rejects_revoked_urls(self):
        helper_response = SimpleNamespace(
            returncode=1,
            stdout=json.dumps({"ok": False, "error": "Profile is inactive or expired."}),
            stderr="",
        )
        with patch.object(panel.subprocess, "run", return_value=helper_response):
            response = self.client.get("/customer-profile/" + "A" * 43 + ".xml", base_url=self.base)
        self.assertEqual(response.status_code, 404)

    def test_customer_profile_hides_internal_errors(self):
        with patch.object(panel, "helper", side_effect=RuntimeError("/etc/private/path")):
            for path in ("/profile.xml", "/customer-profile/" + "A" * 43 + ".xml"):
                response = self.client.get(path, base_url=self.base)
                self.assertEqual(response.status_code, 503)
                self.assertNotIn(b"/etc/private/path", response.data)


if __name__ == "__main__":
    unittest.main()
