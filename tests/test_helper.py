import hmac
import importlib.machinery
import importlib.util
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch


HELPER_PATH = Path(__file__).resolve().parents[1] / "helper" / "ocserv-panel-helper"
loader = importlib.machinery.SourceFileLoader("ocserv_panel_helper", str(HELPER_PATH))
spec = importlib.util.spec_from_loader(loader.name, loader)
helper = importlib.util.module_from_spec(spec)
loader.exec_module(helper)


class HelperTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        root = Path(self.temp.name)
        helper.CONFIG = root / "ocserv.conf"
        helper.CONFIG_LOCK = root / "configuration.lock"
        # Recovery uses the backup settings lock even with no configured key.
        helper.TELEGRAM_BACKUP = root / "telegram-backup.json"
        helper.PASSWD = root / "ocpasswd"
        helper.USER_CONFIG_DIR = root / "config-per-user"
        helper.NETWORK = root / "panel" / "network.json"
        helper.PANEL_CERTIFICATE = root / "panel-certificate.pem"
        helper.META = root / "panel" / "users.json"
        helper.NODES = root / "panel" / "nodes.json"
        helper.TRAFFIC = str(HELPER_PATH.with_name("panel-traffic"))
        helper.SECRET_KEY = root / "secret_key"
        helper.SECRET_KEY.write_text("test-panel-secret")
        helper.CUSTOMER_LOCK = root / "customers.lock"
        helper.VPN_DOMAIN = root / "panel" / "vpn-domain"
        helper.WEB_PAM_FILE = root / "pam-ocserv"
        helper.DEFAULT_PAM_FILE = root / "default-ocserv-pam"
        helper.DEFAULT_PAM_BACKUP = root / "original-ocserv-pam"
        helper.CONFIG.write_text(
            "server-cert = /etc/letsencrypt/live/vpn.example.com/fullchain.pem\n"
            "server-key = /etc/letsencrypt/live/vpn.example.com/privkey.pem\n"
            "tcp-port = 443\ndns = 1.1.1.1\nroute = default\nmtu = 1320\n",
            encoding="utf-8",
        )
        self.original_run = helper.run
        helper.run = self.fake_run

    def tearDown(self):
        helper.run = self.original_run
        self.temp.cleanup()

    def fake_run(self, args, input_text=None, timeout=30):
        if args[0] == "ocpasswd":
            passwd = Path(args[args.index("-c") + 1])
            username = args[-1]
            lines = passwd.read_text().splitlines() if passwd.exists() else []
            entries = {line.split(":", 1)[0]: line.split(":", 1)[1] for line in lines}
            if "-d" in args:
                entries.pop(username, None)
            elif "-l" in args:
                entries[username] = "!" + entries[username].lstrip("!")
            elif "-u" in args:
                entries[username] = entries[username].lstrip("!")
            else:
                entries[username] = "testhash"
            passwd.write_text("".join(f"{name}:{value}\n" for name, value in entries.items()))
            return SimpleNamespace(returncode=0, stdout="", stderr="")
        if args == [helper.NAT, "--check"] or args == ["ss", "-H", "-lnup", "sport = :443"]:
            return SimpleNamespace(returncode=0, stdout="", stderr="")
        if Path(args[0]).name == "ufw" and args[1:] == ["status"]:
            return SimpleNamespace(returncode=0, stdout="Status: inactive", stderr="")
        if args[0] == "ocserv":
            return SimpleNamespace(returncode=0, stdout="valid", stderr="")
        if args[0] == "systemctl":
            return SimpleNamespace(returncode=0, stdout="active\n", stderr="")
        if args[:3] == ["occtl", "terminate", "user"]:
            return SimpleNamespace(returncode=1, stdout="", stderr="Unknown command")
        if args == ["occtl", "--json", "show", "users"]:
            return SimpleNamespace(returncode=0, stdout="[]", stderr="")
        if args[0] == "journalctl":
            return SimpleNamespace(returncode=0, stdout="", stderr="")
        self.fail(f"Unexpected command: {args}")

    def test_customer_lifecycle_and_locking(self):
        helper.action({"op": "add_user", "username": "customer_1", "password": "long-password", "days": 30})
        self.assertEqual(helper.snapshot(helper.load_meta())[0]["status"], "active")
        helper.action({"op": "disable_user", "username": "customer_1"})
        self.assertIn("!testhash", helper.PASSWD.read_text())
        self.assertEqual(helper.snapshot(helper.load_meta())[0]["status"], "disabled")
        helper.action({"op": "enable_user", "username": "customer_1"})
        self.assertEqual(helper.PASSWD.read_text().strip(), "customer_1:testhash")
        helper.action({"op": "delete_user", "username": "customer_1"})
        self.assertEqual(helper.PASSWD.read_text(), "")
        self.assertEqual(helper.snapshot(helper.load_meta()), [])

    def test_renewal_preserves_remaining_time_and_rejects_repeated_click(self):
        helper.locked_action({'op': 'add_user', 'username': 'soon', 'password': 'test', 'days': 3})
        before = helper.load_meta()['users']['soon']['expires_at']
        request = {'op': 'set_expiry', 'username': 'soon', 'renew_from': before}
        helper.locked_action(request)
        with self.assertRaisesRegex(ValueError, 'Subscription changed'):
            helper.locked_action(request)
        self.assertEqual(helper.load_meta()['users']['soon']['expires_at'], before + 30 * 86400)

    def test_customer_can_use_a_simple_password(self):
        helper.action({"op": "add_user", "username": "simple", "password": "123", "days": None})
        self.assertEqual(helper.snapshot(helper.load_meta())[0]["username"], "simple")

    def test_personal_setup_counts_only_own_history_live_sessions_and_node_totals(self):
        created = helper.locked_action({"op": "add_user", "username": "alice", "password": "p", "days": 14})
        request = {"op": "customer_setup", "token": created["setup_token"], "username": "bob", "include_usage": True}
        helper.CONFIG.write_text(helper.CONFIG.read_text() + f"disconnect-script = {helper.TRAFFIC}\n")
        db = helper.META.with_name("traffic.db")
        db.unlink(missing_ok=True)
        self.assertEqual(helper.locked_action(request)["usage"], {"bytes": 0, "partial": False})
        self.assertFalse(db.exists())
        with sqlite3.connect(db) as con:
            con.execute("CREATE TABLE usage (username TEXT PRIMARY KEY, up INTEGER, down INTEGER)")
            con.executemany("INSERT INTO usage VALUES(?,?,?)", [("alice", 10, 20), ("bob", 999, 999)])
        node = "a" * 32
        now = int(helper.time.time())
        helper.NODES.write_text(json.dumps({**helper.load_nodes(), "nodes": {node: {"last_seen": now}}}))
        path = helper.node_usage_path(node)
        path.parent.mkdir(exist_ok=True)
        report = {"recording": True, "available": True, "received_at": now, "users": {
            "alice": {"upload": 5, "download": 25, "live_counters": {"id": [5, 25]}},
            "bob": {"upload": 999, "download": 999}}}
        path.write_text(json.dumps(report))
        sessions = [{"State": "connected", "Username": "alice", "RX": "2", "TX": 3},
                    {"State": "connected", "Username": "alice", "RX": 1, "TX": 4},
                    {"State": "connected", "Username": "bob", "RX": 999, "TX": 999},
                    {"State": "disconnected", "Username": "alice", "RX": 10, "TX": 20}]
        with patch.object(helper, "read_tunnel_sessions", return_value=sessions) as sample:
            details = helper.locked_action(request)
            self.assertEqual(details["usage"], {"bytes": 70, "partial": False})
            self.assertEqual(details["expires_at"], helper.load_meta()["users"]["alice"]["expires_at"])
            path.write_text(json.dumps({**report, "received_at": now - helper.NODE_HEARTBEAT_MAX_AGE - 1}))
            self.assertEqual(helper.locked_action(request)["usage"], {"bytes": 70, "partial": True})
            sample.reset_mock()
            with self.assertRaises(ValueError):
                helper.locked_action({**request, "token": created["profile_token"]})
            sample.assert_not_called()
        self.assertNotIn("usage", helper.locked_action({"op": "profile"}))
        self.assertNotIn("usage", helper.locked_action({"op": "customer_profile", "token": created["profile_token"]}))

    def test_personal_setup_works_when_stats_are_unavailable(self):
        created = helper.locked_action({"op": "add_user", "username": "alice", "password": "p"})
        helper.META.with_name("traffic.db").write_bytes(b"bad database")
        with patch.object(helper, "read_tunnel_sessions", side_effect=ValueError("tunnel_sessions")):
            details = helper.locked_action({"op": "customer_setup", "token": created["setup_token"], "include_usage": True})
        self.assertEqual(details["password"], "p")
        self.assertIsNone(details["expires_at"])
        self.assertEqual(details["usage"], {"bytes": None, "partial": True})

    def test_personal_setup_keeps_password_encrypted_and_rotates_the_link_on_reset(self):
        created = helper.locked_action({"op": "add_user", "username": "customer", "password": "initial-secret"})
        profile_token, token = created["profile_token"], created["setup_token"]
        self.assertNotEqual(token, profile_token)
        self.assertNotIn("initial-secret", helper.META.read_text())
        self.assertEqual(helper.META.stat().st_mode & 0o777, 0o600)
        request = {"op": "customer_setup", "token": token}
        details = helper.locked_action(request)
        self.assertEqual(details["password"], "initial-secret")
        self.assertEqual(details["endpoints"], helper.action({"op": "profile"})["endpoints"])
        with self.assertRaisesRegex(ValueError, "Profile not found"):
            helper.locked_action({"op": "customer_setup", "token": profile_token})

        helper.locked_action({"op": "reset_password", "username": "customer", "password": "updated-secret"})
        with self.assertRaisesRegex(ValueError, "Profile not found"):
            helper.locked_action(request)
        row = helper.locked_action({"op": "state"})["users"][0]
        self.assertEqual(row["profile_token"], profile_token)
        request["token"] = row["setup_token"]
        self.assertEqual(helper.locked_action(request)["password"], "updated-secret")
        helper.PASSWD.write_text("customer:externally-replaced-hash\n")
        self.assertIsNone(helper.locked_action(request)["password"])
        self.assertFalse(helper.locked_action({"op": "state"})["users"][0]["setup_password_saved"])
        helper.locked_action({"op": "disable_user", "username": "customer"})
        with self.assertRaisesRegex(ValueError, "inactive"):
            helper.locked_action(request)

    def test_preexisting_account_needs_a_saved_password_to_display_it_on_setup(self):
        helper.PASSWD.write_text("legacy:some-password-hash\n")
        row = helper.locked_action({"op": "state"})["users"][0]
        self.assertFalse(row["setup_password_saved"])
        result = helper.locked_action({"op": "customer_setup", "token": row["setup_token"]})
        self.assertEqual(result["username"], "legacy")
        self.assertIsNone(result["password"])
        helper.locked_action({"op": "reset_password", "username": "legacy", "password": "current-password"})
        latest = helper.locked_action({"op": "state"})["users"][0]
        self.assertTrue(latest["setup_password_saved"])
        self.assertNotIn("setup_password", latest)
        self.assertEqual(latest["profile_token"], row["profile_token"])
        self.assertNotEqual(latest["setup_token"], row["setup_token"])
        request = {"op": "customer_setup", "token": latest["setup_token"]}
        self.assertEqual(helper.locked_action(request)["password"], "current-password")

    def test_empty_password_is_rejected(self):
        with self.assertRaises(ValueError):
            helper.action({"op": "add_user", "username": "simple", "password": "", "days": None})

    def test_proxy_subscription_verifies_https_origin_before_saving(self):
        helper.PANEL_CERTIFICATE.touch()
        challenge = "1" * 32
        signature = hmac.new(helper.SECRET_KEY.read_bytes(), ("subscription-origin:" + challenge).encode(),
                             "sha256").hexdigest()
        answers = [
            SimpleNamespace(returncode=1, stdout=""),
            SimpleNamespace(returncode=0, stdout="127.0.0.1 STREAM\n1.1.1.1 STREAM\n1.1.1.1 DGRAM\n"),
            SimpleNamespace(returncode=0, stdout=signature),
        ]
        payload = {"primary_host": "vpn.example.com", "subscription_base_url": "https://sub.example.com/"}
        with patch.object(helper, "run", side_effect=answers) as commands, \
                patch.object(helper.secrets, "token_hex", return_value=challenge):
            settings = helper.save_network_settings(payload)
        curl = commands.call_args.args[0]
        self.assertEqual(curl[-2:], ["sub.example.com:443:1.1.1.1",
                                     f"https://sub.example.com/profile.xml?verify_subscription={challenge}"])
        self.assertNotIn("--insecure", curl)
        self.assertNotIn("--location", curl)
        self.assertEqual(settings["subscription_base_url"], "https://sub.example.com")
        self.assertEqual(settings["primary_host"], "vpn.example.com")
        with patch.object(helper, "verify_subscription_origin") as verify:
            helper.save_network_settings({**payload, "primary_host": "backup.example.com"})
        verify.assert_not_called()

    def test_failed_proxy_verification_retains_previous_network_settings(self):
        payload = {"primary_host": "vpn.example.com", "subscription_base_url": "https://sub.example.com"}
        with patch.object(helper, "verify_subscription_origin"):
            helper.save_network_settings(payload)
        previous = helper.NETWORK.read_bytes()
        changed = {**payload, "subscription_base_url": "https://wrong.example.com"}
        public = SimpleNamespace(returncode=0, stdout="1.1.1.1 STREAM\n")
        for reply in (SimpleNamespace(returncode=60, stdout=""),
                      SimpleNamespace(returncode=0, stdout="0" * 64)):
            with patch.object(helper, "run", side_effect=[public, reply]), \
                    self.assertRaisesRegex(ValueError, "Could not verify"):
                helper.save_network_settings(changed)
            self.assertEqual(helper.NETWORK.read_bytes(), previous)
        private = SimpleNamespace(returncode=0, stdout="::ffff:127.0.0.1 STREAM\n10.10.0.1 STREAM\n")
        with patch.object(helper, "run", return_value=private) as commands, \
                self.assertRaisesRegex(ValueError, "public IP"):
            helper.save_network_settings(changed)
        commands.assert_called_once()
        self.assertEqual(helper.NETWORK.read_bytes(), previous)

    def test_direct_subscription_can_use_existing_panel_certificate(self):
        helper.PANEL_CERTIFICATE.touch()
        match = SimpleNamespace(returncode=0, stdout="Hostname panel.example.com does match certificate\n")
        with patch.object(helper, "run", return_value=match) as commands:
            settings = helper.save_network_settings({"primary_host": "vpn.example.com",
                                                     "subscription_base_url": "https://panel.example.com:8443"})
        self.assertEqual(settings["subscription_base_url"], "https://panel.example.com:8443")
        self.assertEqual(commands.call_args.args[0][-2:], ["-checkhost", "panel.example.com"])
        commands.assert_called_once()

    def test_web_login_codes_are_local_single_use_and_do_not_replace_the_vpn_password(self):
        password = "manual-test-password"
        encoded = "$6$testsalt$zEkb.WTPw/2IHCnD0KZ66yNKKKC7kWHex0BxDONxkZL8aTzx1KBYTxemYh1nD.VrXcUlsHM7E2QMj6OWjsxjt0"
        helper.PASSWD.write_text(f"customer:*:{encoded}\nother:*:{encoded}\n")
        meta = {"users": {"customer": {
            "profile_token": "P" * 43, "setup_token": "S" * 43, "status": "active",
            "setup_password": helper.setup_cipher().encrypt(password.encode()).decode(),
            "setup_password_revision": helper.password_revision(helper.users_list()["customer"]),
        }}}
        helper.save_meta(meta)
        request = {"op": "customer_setup", "token": "S" * 43}
        self.assertIsNone(helper.locked_action(request)["web_login_code"])
        with helper.CONFIG.open("a") as config:
            config.write(f'auth = "plain[passwd={helper.PASSWD}]"\n')
        with patch.object(helper.os, "fchown"):
            helper.configure_web_login(True)
        self.assertTrue(helper.uses_web_auth(helper.CONFIG.read_text()))
        self.assertEqual(helper.WEB_PAM_FILE.read_text(), helper.WEB_PAM_RULES)
        result = helper.locked_action(request)
        code = result["web_login_code"]
        self.assertEqual(result["password"], password)
        self.assertTrue(code)
        self.assertNotIn(code, helper.META.read_text())
        self.assertFalse(helper.verify_web_auth("other", code.encode()))
        self.assertTrue(helper.verify_web_auth("customer", code.encode()))
        self.assertFalse(helper.verify_web_auth("customer", code.encode()))
        self.assertTrue(helper.verify_web_auth("customer", password.encode()))
        self.assertFalse(helper.verify_web_auth("customer", b"incorrect"))
        self.assertFalse(helper.web_login_available({"host": "backup.example.com", "port": 443}))

        issued = helper.locked_action(request)["web_login_code"].encode()
        with patch.object(helper.time, "time", return_value=helper.time.time() + helper.WEB_CODE_TTL + 1):
            self.assertFalse(helper.verify_web_auth("customer", issued))
        helper.locked_action({"op": "disable_user", "username": "customer"})
        self.assertFalse(helper.verify_web_auth("customer", issued))
        self.assertFalse(helper.verify_web_auth("customer", password.encode()))
        with patch.object(helper.os, "fchown"):
            helper.configure_web_login(False)
        self.assertFalse(helper.uses_web_auth(helper.CONFIG.read_text()))
        self.assertEqual(helper.get_auth_passwd_path(), helper.PASSWD)

    def test_web_login_reverts_to_plain_auth_if_the_restart_fails(self):
        original = helper.CONFIG.read_text() + f'auth = "plain[passwd={helper.PASSWD}]"\n'
        helper.CONFIG.write_text(original)
        helper.PASSWD.touch()
        restarts = []

        def fail_first_restart(args, input_text=None, timeout=30):
            if args == ["systemctl", "restart", "ocserv"]:
                restarts.append(args)
                return SimpleNamespace(returncode=int(len(restarts) == 1))
            return self.fake_run(args, input_text, timeout)

        with patch.object(helper, "run", side_effect=fail_first_restart), patch.object(helper.os, "fchown"):
            with self.assertRaisesRegex(RuntimeError, "could not start"):
                helper.configure_web_login(True)
        self.assertEqual(len(restarts), 2)
        self.assertEqual(helper.CONFIG.read_text(), original)
        self.assertFalse(helper.WEB_PAM_FILE.exists())

    def test_legacy_ocserv_uses_default_pam_service_and_restores_original(self):
        original = helper.CONFIG.read_text() + f'auth = "plain[passwd={helper.PASSWD}]"\n'
        original_pam = b"# Distribution PAM rules\n@include common-auth\n"
        helper.CONFIG.write_text(original)
        helper.DEFAULT_PAM_FILE.write_bytes(original_pam)
        helper.DEFAULT_PAM_FILE.chmod(0o640)
        helper.PASSWD.write_text("testuser:*:testhash\n")
        restarts = []

        def legacy_ocserv(args, input_text=None, timeout=30):
            if args[0] == "ocserv" and helper.NAMED_WEB_AUTH in Path(args[-1]).read_text():
                self.assertEqual(helper.CONFIG.read_text(), original)
                self.assertEqual(helper.DEFAULT_PAM_FILE.read_bytes(), original_pam)
                return SimpleNamespace(returncode=1, stdout="", stderr="Unknown option 'service'")
            if args == ["systemctl", "restart", "ocserv"]:
                restarts.append(helper.CONFIG.read_text())
                self.assertTrue(helper.uses_default_pam_service())
            return self.fake_run(args, input_text, timeout)

        with patch.object(helper, "run", side_effect=legacy_ocserv), patch.object(helper.os, "fchown"):
            helper.configure_web_login(True)
            self.assertTrue(helper.uses_web_auth(helper.CONFIG.read_text()))
            self.assertTrue(helper.web_login_available({"host": "vpn.example.com", "port": 443}))
            self.assertEqual(helper.DEFAULT_PAM_BACKUP.read_bytes(), original_pam)
            with patch.dict(helper.os.environ, {"PAM_SERVICE": "ocserv", "PAM_TYPE": "account", "PAM_USER": "testuser"}):
                self.assertTrue(helper.pam_web_login())
            helper.configure_web_login(False)
        self.assertIn(helper.DEFAULT_WEB_AUTH, restarts[0])
        self.assertEqual(restarts[1], original)
        self.assertEqual(helper.CONFIG.read_text(), original)
        self.assertFalse(helper.uses_web_auth(original))
        self.assertEqual(helper.DEFAULT_PAM_FILE.read_bytes(), original_pam)
        self.assertEqual(helper.DEFAULT_PAM_FILE.stat().st_mode & 0o777, 0o640)
        self.assertFalse(helper.DEFAULT_PAM_BACKUP.exists())

    def test_web_login_legacy_restart_failure_restores_both_configs(self):
        original = helper.CONFIG.read_text() + f'auth = "plain[passwd={helper.PASSWD}]"\n'
        original_pam = b"# Original PAM configuration\n"
        helper.CONFIG.write_text(original)
        helper.DEFAULT_PAM_FILE.write_bytes(original_pam)
        helper.PASSWD.touch()
        restarts = []

        def legacy_restart_failure(args, input_text=None, timeout=30):
            if args[0] == "ocserv" and helper.NAMED_WEB_AUTH in Path(args[-1]).read_text():
                return SimpleNamespace(returncode=1, stdout="", stderr="unknown option 'service'")
            if args == ["systemctl", "restart", "ocserv"]:
                restarts.append(helper.CONFIG.read_text())
                self.assertTrue(helper.uses_default_pam_service())
                return SimpleNamespace(returncode=int(len(restarts) == 1))
            return self.fake_run(args, input_text, timeout)

        with patch.object(helper, "run", side_effect=legacy_restart_failure), patch.object(helper.os, "fchown"):
            with self.assertRaisesRegex(RuntimeError, "could not start"):
                helper.configure_web_login(True)
        self.assertEqual(restarts, [original.replace(f'auth = "plain[passwd={helper.PASSWD}]"', helper.DEFAULT_WEB_AUTH), original])
        self.assertEqual(helper.CONFIG.read_text(), original)
        self.assertEqual(helper.DEFAULT_PAM_FILE.read_bytes(), original_pam)
        self.assertFalse(helper.DEFAULT_PAM_BACKUP.exists())
        self.assertFalse(helper.WEB_PAM_FILE.exists())

    def test_connection_limit_up_to_ten(self):
        for value in (1, 4, 5, 10):
            self.assertEqual(helper.validate_connection_limit(value), value)
        for value in (0, 11, True, 1.5, "10", None):
            with self.assertRaises(ValueError):
                helper.validate_connection_limit(value)
        helper.action({"op": "add_user", "username": "limituser", "password": "long-password", "max_same_clients": 10})
        self.assertEqual((helper.USER_CONFIG_DIR / "limituser").read_text(), "max-same-clients = 10\n")
        helper.action({"op": "set_limit", "username": "limituser", "max_same_clients": 5})
        self.assertEqual((helper.USER_CONFIG_DIR / "limituser").read_text(), "max-same-clients = 5\n")
        self.assertEqual(helper.load_meta()["users"]["limituser"]["max_same_clients"], 5)

    def test_manual_backup_works_with_schedule_off(self):
        root = Path(self.temp.name)
        settings = root / "telegram.json"
        status = root / "backup-status.json"
        settings.write_text(json.dumps({"token": "test", "chat_id": "1", "interval_hours": "off"}))
        def write(path, content, mode):
            path.write_bytes(content)
        with patch.multiple(helper, TELEGRAM_BACKUP=settings, BACKUP_STATUS=status), \
                patch.object(helper.os, "geteuid", return_value=0), \
                patch.object(helper, "write_config_file", side_effect=write), \
                patch.object(helper, "send_panel_backup", return_value={"sent": True, "name": "test.zip"}) as send, \
                patch.object(helper.sys, "argv", ["helper", "--telegram-backup", "--force"]):
            helper.main()
        send.assert_called_once_with(dict(token='test', chat_id='1', interval_hours='off'))
        self.assertEqual(json.loads(status.read_text())["phase"], "sent")
        self.assertEqual(json.loads(settings.read_text())["interval_hours"], "off")
        self.assertIn("last_sent_at", json.loads(settings.read_text()))

    def test_backup_accepts_only_the_managed_sysctl_file(self):
        def archive(name):
            raw = b"net.core.default_qdisc = fq\n"
            manifest = {"schema": 1, "files": {name: {"sha256": helper.hashlib.sha256(raw).hexdigest()}}, "symlinks": {}}
            buffer = helper.io.BytesIO()
            with helper.zipfile.ZipFile(buffer, "w") as bundle:
                bundle.writestr("root/" + name, raw)
                bundle.writestr("manifest.json", json.dumps(manifest))
            return buffer.getvalue()
        bundle, manifest = helper.validate_backup_archive(archive("etc/sysctl.d/90-userrtm-speed.conf"))
        bundle.close()
        self.assertIn("etc/sysctl.d/90-userrtm-speed.conf", manifest["files"])
        with self.assertRaisesRegex(ValueError, "outside"):
            helper.validate_backup_archive(archive("etc/sysctl.d/other.conf"))

    def test_expiration_disconnects_only_revoked_accounts_and_retries(self):
        helper.action({"op": "add_user", "username": "monthly", "password": "long-password"})
        helper.action({"op": "add_user", "username": "valid", "password": "long-password"})
        meta = helper.load_meta()
        meta["users"]["monthly"]["expires_at"] = 1
        helper.save_meta(meta)
        calls = []
        def run(args, input_text=None, timeout=30):
            if args == ["occtl", "--json", "show", "users"]:
                return SimpleNamespace(returncode=0, stdout=json.dumps([{"Username": "monthly"}, {"Username": "valid"}]))
            if args[:3] == ["occtl", "disconnect", "user"]:
                calls.append(args[-1])
                return SimpleNamespace(returncode=1 if len(calls) == 1 else 0)
            return self.fake_run(args, input_text, timeout)
        with patch.object(helper, "run", side_effect=run):
            self.assertEqual(helper.action({"op": "expire"})["expired"], ["monthly"])
            self.assertEqual(helper.action({"op": "expire"})["expired"], [])
        self.assertEqual(calls, ["monthly", "monthly"])
        self.assertEqual(helper.load_meta()["users"]["valid"]["status"], "active")

    def test_ten_reported_devices_survive_node_normalization_and_merge(self):
        now = int(helper.time.time())
        devices = [{"model": f"Phone {i}", "platform": "Android", "agent": "Client"} for i in range(10)]
        report = helper.normalize_usage({"available": True, "sample_time": now,
            "users": {"alice": {"sessions": 10, "devices": devices}}}, now)
        self.assertEqual(len(report["users"]["alice"]["devices"]), 10)
        merged = helper.merge_usage({"available": True, "users": {}}, {"node": report}, now)
        self.assertEqual(len(merged["users"]["alice"]["devices"]), 10)

    def test_expiry_missing_password_does_not_block_other_accounts(self):
        for name in ("first", "missing", "third"):
            helper.action({"op": "add_user", "username": name, "password": "long-password"})
        meta = helper.load_meta()
        for row in meta["users"].values():
            row["expires_at"] = 1
        helper.save_meta(meta)
        helper.remove_password("missing")
        result = helper.action({"op": "expire"})
        self.assertEqual(set(result["expired"]), {"first", "missing", "third"})
        self.assertTrue(all(row["status"] == "expired" for row in helper.load_meta()["users"].values()))
        self.assertTrue(all(line.endswith("!testhash") for line in helper.PASSWD.read_text().splitlines()))

    def test_old_profile_setup_code_and_delayed_delete_cannot_affect_recreated_account(self):
        old = helper.locked_action({"op": "add_user", "username": "same", "password": "old-password",
                                    "max_same_clients": 9, "days": 1})
        meta = helper.load_meta()
        code = helper.issue_web_login_code(meta, meta["users"]["same"], helper.users_list()["same"])
        delete = {"op": "delete_user", "username": "same", "expected_profile": old["profile_token"]}
        helper.locked_action(delete)
        new = helper.locked_action({"op": "add_user", "username": "same", "password": "new-password"})
        for key, op in (("setup_token", "customer_setup"), ("profile_token", "customer_profile")):
            self.assertNotEqual(old[key], new[key])
            with self.assertRaisesRegex(ValueError, "Profile not found"):
                helper.locked_action({"op": op, "token": old[key]})
        self.assertFalse(helper.verify_web_auth("same", code.encode()))
        with self.assertRaisesRegex(ValueError, "Customer changed"):
            helper.locked_action(delete)
        row = helper.load_meta()["users"]["same"]
        self.assertIsNone(row["expires_at"])
        self.assertEqual(row["max_same_clients"], 1)
        self.assertEqual((helper.USER_CONFIG_DIR / "same").read_text(), "max-same-clients = 1\n")
        details = helper.locked_action({"op": "customer_setup", "token": new["setup_token"]})
        self.assertEqual(details["password"], "new-password")

    def test_delayed_edits_reject_replacement_before_any_side_effect(self):
        # A legacy ocpasswd account gets a persistent identity on its first listing.
        helper.PASSWD.write_text("same:legacy-hash\n")
        old = helper.locked_action({"op": "customers"})["users"][0]
        ref = {"username": "same", "expected_profile": old["profile_token"]}
        helper.locked_action({"op": "set_limit", "max_same_clients": 3, **ref})
        helper.locked_action({"op": "delete_user", **ref})
        new = helper.locked_action({"op": "add_user", "username": "same", "password": "new-password",
                                    "max_same_clients": 8, "days": 7})
        files = (helper.PASSWD, helper.META, helper.USER_CONFIG_DIR / "same")
        before = [p.read_bytes() for p in files]
        expires = helper.load_meta()["users"]["same"]["expires_at"]
        with patch.object(helper, "disconnect_user_sessions") as disconnect, patch.object(helper, "run") as run:
            for request in (
                {"op": "set_limit", "max_same_clients": 2},
                {"op": "set_expiry", "days": 1},
                {"op": "set_expiry", "expires_at": None},
                {"op": "set_expiry", "renew_from": expires},
                {"op": "disable_user"}, {"op": "enable_user"},
                {"op": "reset_password", "password": "old-password"},
                {"op": "disconnect_user_sessions"},
            ):
                with self.subTest(request=request), self.assertRaisesRegex(ValueError, "Customer changed"):
                    helper.locked_action({**ref, **request})
            disconnect.assert_not_called()
            run.assert_not_called()
        self.assertEqual([p.read_bytes() for p in files], before)
        edit = {"username": "same", "max_same_clients": 5, "expected_profile": new["profile_token"]}
        with self.assertRaisesRegex(ValueError, "limit_changed"):
            helper.locked_action({"op": "set_limit", **edit})
        with patch.object(helper.runpy, 'run_path', return_value={'live_sessions': lambda **kw: []}):
            preview = helper.locked_action({"op": "limit_preview", **edit, "expected_limit": 8})
            helper.locked_action({"op": "set_limit", **edit, "expected_limit": 8,
                                  "revision": preview["revision"], "disconnect": []})
        self.assertEqual(helper.load_meta()["users"]["same"]["max_same_clients"], 5)

    def test_deleted_account_revocation_is_retried_and_blocks_early_reuse(self):
        helper.action({"op": "add_user", "username": "old", "password": "long-password"})
        calls = []
        online = {"old"}
        def run(args, input_text=None, timeout=30):
            if args == ["occtl", "--json", "show", "users"]:
                return SimpleNamespace(returncode=0, stdout=json.dumps([{"Username": name} for name in online]))
            if args[:3] == ["occtl", "disconnect", "user"]:
                calls.append(args[-1])
                return SimpleNamespace(returncode=1 if len(calls) == 1 else 0)
            return self.fake_run(args, input_text, timeout)
        with patch.object(helper, "run", side_effect=run):
            helper.action({"op": "delete_user", "username": "old"})
            self.assertEqual(helper.load_meta()["pending_revocations"], ["old"])
            with self.assertRaisesRegex(ValueError, "still being revoked"):
                helper.action({"op": "add_user", "username": "old", "password": "new-password"})
            helper.action({"op": "expire"})
            self.assertEqual(calls, ["old", "old", "old"])
            online.clear()
            helper.action({"op": "expire"})
            self.assertEqual(helper.load_meta()["pending_revocations"], [])
            helper.action({"op": "add_user", "username": "old", "password": "new-password"})
        self.assertEqual(helper.load_meta()["users"]["old"]["status"], "active")

    def test_manual_backup_preserves_schedule_edit_during_send(self):
        root = Path(self.temp.name)
        settings = root / "telegram.json"
        status = root / "backup-status.json"
        settings.write_text(json.dumps({"token": "test", "chat_id": "1", "interval_hours": "5"}))
        def send(destination):
            self.assertEqual(destination["chat_id"], "1")
            settings.write_text(json.dumps({"token": "test", "chat_id": "1", "interval_hours": "off"}))
            return {"sent": True, "name": "test.zip"}
        def write(path, content, mode):
            path.write_bytes(content)
        with patch.multiple(helper, TELEGRAM_BACKUP=settings, BACKUP_STATUS=status), \
                patch.object(helper.os, "geteuid", return_value=0), \
                patch.object(helper, "write_config_file", side_effect=write), \
                patch.object(helper, "send_panel_backup", side_effect=send), \
                patch.object(helper.sys, "argv", ["helper", "--telegram-backup", "--force"]):
            helper.main()
        current = json.loads(settings.read_text())
        self.assertEqual(current["interval_hours"], "off")
        self.assertIn("last_sent_at", current)

    def test_backup_creation_rejects_unrestorable_files(self):
        root = Path(self.temp.name)
        with patch.object(helper, "backup_sources", return_value=(
                {"var/lib/ocserv-panel/panel.db": (b"x" * (65 * 1024 * 1024), 0o600, 0, 0)}, {})), \
                patch.object(helper, "BACKUP_DIR", root / "backups"):
            with self.assertRaisesRegex(ValueError, "64 MiB"):
                helper.create_backup()
        self.assertFalse((root / "backups").exists())

    def test_restore_start_failure_rolls_back_old_files_and_service_states(self):
        root = Path(self.temp.name)
        name = "etc/ocserv/ocserv.conf"
        added = "etc/ocserv-panel/new.json"
        live = root / name
        live.parent.mkdir(parents=True)
        live.write_bytes(b"old")
        def archive(files):
            manifest = {"schema": 1, "files": {}, "symlinks": {}}
            out = helper.io.BytesIO()
            with helper.zipfile.ZipFile(out, "w") as bundle:
                for path, raw in files.items():
                    bundle.writestr("root/" + path, raw)
                    manifest["files"][path] = {"sha256": helper.hashlib.sha256(raw).hexdigest(), "mode": 0o600}
                bundle.writestr("manifest.json", json.dumps(manifest))
            return out.getvalue()
        previous = archive({name: b"old"})
        incoming = archive({name: b"new", added: b"new"})
        active = {"ocserv.service", "ocserv-panel.service"}
        def run(args, input_text=None, timeout=30):
            if args[0] == "ocserv":
                return SimpleNamespace(returncode=0)
            _, op, service = args
            if op == "is-active":
                return SimpleNamespace(returncode=0 if service in active else 3)
            if op == "stop":
                active.discard(service)
            elif op == "start":
                if service == "ocserv-panel.service" and live.read_bytes() == b"new":
                    return SimpleNamespace(returncode=1)
                active.add(service)
            return SimpleNamespace(returncode=0)
        def write(path, content, mode, owner=(0, 0)):
            path.write_bytes(content)
        with patch.object(helper, "CONFIG", live), \
                self.restore_preview({name: b"old"}), \
                patch.object(helper, "create_backup", return_value=(root / "safety.zip", previous)), \
                patch.object(helper, "run", side_effect=run), \
                patch.object(helper, "write_config_file", side_effect=write), \
                patch.object(helper, "validate_backup_payload", return_value={"users": {}}), \
                patch.object(helper, "validate_live_backup_data"), \
                patch.object(helper, "verify_restored_panel"):
            with self.assertRaisesRegex(RuntimeError, "previous files and service states restored"):
                helper.apply_backup_archive(incoming, root=root)
            self.assertEqual(live.read_bytes(), b"old")
            self.assertFalse((root / added).exists())
            self.assertEqual(active, {"ocserv.service", "ocserv-panel.service"})

    def test_revocation_cursor_prevents_starvation_across_expiry_runs(self):
        for name in ("aaa", "bbb", "ccc", "ddd"):
            helper.action({"op": "add_user", "username": name, "password": "long-password"})
        meta = helper.load_meta()
        for row in meta["users"].values():
            row["expires_at"] = 1
        helper.save_meta(meta)
        calls = []
        clock = [0.0]
        def run(args, input_text=None, timeout=30):
            if args == ["occtl", "--json", "show", "users"]:
                return SimpleNamespace(returncode=0, stdout=json.dumps(
                    [{"Username": name} for name in ("aaa", "bbb", "ccc", "ddd")]))
            if args[:3] == ["occtl", "disconnect", "user"]:
                calls.append(args[-1])
                clock[0] += 0.41
                return SimpleNamespace(returncode=1)
            return self.fake_run(args, input_text, timeout)
        with patch.object(helper, "run", side_effect=run), \
                patch.object(helper.time, "monotonic", side_effect=lambda: clock[0]):
            helper.action({"op": "expire"})
            self.assertEqual(calls, ["aaa", "bbb", "ccc"])
            helper.action({"op": "expire"})
        self.assertEqual(calls[3], "ddd")

    def test_backup_rejects_unreadable_customer_metadata(self):
        root = Path(self.temp.name)
        helper.action({"op": "add_user", "username": "alice", "password": "long-password"})
        original_read = Path.read_bytes
        def read(path):
            if path == helper.META:
                raise PermissionError("test")
            return original_read(path)
        # Restrict the fixture to its explicit files; no host files are read.
        database = root / "panel.db"
        with helper.sqlite3.connect(database):
            pass
        with patch.object(Path, "read_bytes", read), \
                patch.object(helper, "PANEL_DATABASE", database):
            with self.assertRaisesRegex(RuntimeError, "Cannot read backup file:.*users.json"):
                helper.backup_sources()

    def test_restore_safety_snapshot_after_stop_and_preserves_inactive_vpn(self):
        root = Path(self.temp.name)
        name = "etc/ocserv/ocserv.conf"
        live = root / name
        live.parent.mkdir(parents=True)
        live.write_bytes(b"old")
        def archive(raw):
            manifest = {"schema": 1, "files": {name: {
                "sha256": helper.hashlib.sha256(raw).hexdigest(), "mode": 0o600}}, "symlinks": {}}
            out = helper.io.BytesIO()
            with helper.zipfile.ZipFile(out, "w") as bundle:
                bundle.writestr("root/" + name, raw)
                bundle.writestr("manifest.json", json.dumps(manifest))
            return out.getvalue()
        active = {"ocserv-panel.service"}
        def run(args, input_text=None, timeout=30):
            if args[0] == "ocserv":
                return SimpleNamespace(returncode=0)
            _, op, service = args
            if op == "is-active":
                return SimpleNamespace(returncode=0 if service in active else 3)
            if op == "stop":
                active.discard(service)
                if service == "ocserv-panel.service":
                    live.write_bytes(b"latest")
            elif op == "start":
                active.add(service)
            return SimpleNamespace(returncode=0)
        def backup():
            self.assertFalse(active)
            return root / "safety.zip", archive(live.read_bytes())
        def write(path, content, mode, owner=(0, 0)):
            path.write_bytes(content)
        with patch.object(helper, "CONFIG", live), \
                self.restore_preview({name: b"old"}), \
                patch.object(helper, "create_backup", side_effect=backup), \
                patch.object(helper, "run", side_effect=run), \
                patch.object(helper, "write_config_file", side_effect=write), \
                patch.object(helper, "validate_backup_payload", return_value={"users": {}}), \
                patch.object(helper, "validate_live_backup_data"), \
                patch.object(helper, "verify_restored_panel", side_effect=[RuntimeError("HTTP failure"), None]) as health:
            with self.assertRaisesRegex(RuntimeError, "previous files and service states restored"):
                helper.apply_backup_archive(archive(b"new"), root=root)
        self.assertEqual(health.call_count, 2)
        self.assertEqual(live.read_bytes(), b"latest")
        self.assertEqual(active, {"ocserv-panel.service"})
        with patch.object(helper, "CONFIG", live), \
                self.restore_preview({name: b"latest"}), \
                patch.object(helper, "create_backup", side_effect=backup), \
                patch.object(helper, "run", side_effect=run), \
                patch.object(helper, "write_config_file", side_effect=write), \
                patch.object(helper, "validate_backup_payload", return_value={"users": {}}), \
                patch.object(helper, "validate_live_backup_data"), \
                patch.object(helper, "verify_restored_panel") as health:
            self.assertTrue(helper.apply_backup_archive(archive(b"new"), root=root)["restored"])
        health.assert_called_once_with()
        self.assertEqual(active, {"ocserv-panel.service"})
        self.assertEqual(live.read_bytes(), b"new")

    def complete_backup_files(self, names=()):
        db = Path(self.temp.name) / "fixture-panel.db"
        with helper.sqlite3.connect(db) as con:
            con.execute("CREATE TABLE IF NOT EXISTS admins (username TEXT PRIMARY KEY, password_hash TEXT NOT NULL)")
            con.execute("INSERT OR REPLACE INTO admins VALUES ('admin', 'test-hash')")
        return {
            helper.BACKUP_CONFIG: b"test configuration",
            helper.BACKUP_SECRET: b"secret",
            helper.BACKUP_PANEL_DB: db.read_bytes(),
            helper.BACKUP_PASSWORDS: "".join(f"{name}:*:testhash\n" for name in names).encode(),
            helper.BACKUP_META: json.dumps({"users": {name: {"status": "active", "max_same_clients": 1} for name in names}}).encode(),
        }

    def pack_complete_backup(self, files):
        manifest = {"schema": 1, "files": {}, "symlinks": {}}
        out = helper.io.BytesIO()
        with helper.zipfile.ZipFile(out, "w") as bundle:
            for name, raw in files.items():
                bundle.writestr("root/" + name, raw)
                manifest["files"][name] = {"sha256": helper.hashlib.sha256(raw).hexdigest(), "mode": 0o600}
            bundle.writestr("manifest.json", json.dumps(manifest))
        return out.getvalue()

    def restore_preview(self, files):
        return patch.object(helper, "live_backup_sources", return_value=(
            {name: (data, 0o600, 0, 0) for name, data in files.items()}, {}))

    def test_complete_backup_validation_rejects_corruption_and_missing_metadata(self):
        files = self.complete_backup_files(("bob",))
        self.assertIn("bob", helper.validate_backup_data(files, files.__getitem__)["users"])
        for name, bad in (
                (helper.BACKUP_META, b"{broken"),
                (helper.BACKUP_META, b'{"users":{"bob":[]}}'),
                (helper.BACKUP_META, b'{"users":{}}'),
                (helper.BACKUP_PANEL_DB, b"not a database"),
                (helper.BACKUP_PANEL_DB, b""),
                (helper.BACKUP_SECRET, b"")):
            with self.subTest(name=name, bad=bad[:20]), self.assertRaises(ValueError):
                invalid = {**files, name: bad}
                helper.validate_backup_data(invalid, invalid.__getitem__)
        missing = dict(files)
        del missing[helper.BACKUP_META]
        with self.assertRaisesRegex(ValueError, "metadata is missing"):
            helper.validate_backup_data(missing, missing.__getitem__)

    def test_backup_creation_and_restore_reject_corrupt_customer_payload(self):
        files = self.complete_backup_files(("bob",))
        files[helper.BACKUP_META] = b"{broken"
        with patch.object(helper, "backup_sources", return_value=(
                {name: (raw, 0o600, 0, 0) for name, raw in files.items()}, {})):
            with self.assertRaisesRegex(ValueError, "Invalid customer data"):
                helper.create_backup()
        with patch.object(helper, "run") as run:
            with self.assertRaisesRegex(ValueError, "Invalid customer data"):
                helper.apply_backup_archive(self.pack_complete_backup(files), root=Path(self.temp.name))
            run.assert_not_called()

    def test_empty_legacy_restore_clears_previous_customer_and_limit(self):
        root = Path(self.temp.name)
        old = self.complete_backup_files(("alice",))
        old[helper.BACKUP_LIMIT_PREFIX + "alice"] = b"max-same-clients = 1\n"
        for name, raw in old.items():
            target = root / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(raw)
        new = self.complete_backup_files()
        del new[helper.BACKUP_META]
        active = {"ocserv.service", "ocserv-panel.service"}
        def run(args, input_text=None, timeout=30):
            if args[0] == "ocserv":
                return SimpleNamespace(returncode=0)
            _, op, service = args
            if op == "is-active":
                return SimpleNamespace(returncode=0 if service in active else 3)
            if op == "stop":
                active.discard(service)
            elif op == "start":
                active.add(service)
            return SimpleNamespace(returncode=0)
        def write(path, content, mode, owner=(0, 0)):
            path.write_bytes(content)
        with self.restore_preview(old), \
                patch.object(helper, "create_backup", return_value=(root / "safety.zip", self.pack_complete_backup(old))), \
                patch.object(helper, "run", side_effect=run), \
                patch.object(helper, "write_config_file", side_effect=write), \
                patch.object(helper, "verify_restored_panel"):
            self.assertTrue(helper.apply_backup_archive(self.pack_complete_backup(new), root=root)["restored"])
        self.assertEqual(json.loads((root / helper.BACKUP_META).read_text()), {"users": {}})
        self.assertEqual((root / helper.BACKUP_PASSWORDS).read_bytes(), b"")
        self.assertFalse((root / (helper.BACKUP_LIMIT_PREFIX + "alice")).exists())

    def test_backup_accepts_inactive_customer_without_password_and_old_limit(self):
        files = self.complete_backup_files()
        files[helper.BACKUP_META] = json.dumps({"users": {
            "alice": {"status": "expired", "expires_at": 1, "max_same_clients": 6}}}).encode()
        files[helper.BACKUP_LIMIT_PREFIX + "alice"] = b"max-same-clients = 6\n"
        self.assertEqual(helper.validate_backup_data(files, files.__getitem__)["users"]["alice"]["status"], "expired")
        with patch.object(helper, "backup_sources", return_value=(
                {name: (raw, 0o600, 0, 0) for name, raw in files.items()}, {})), \
                patch.object(helper, "BACKUP_DIR", Path(self.temp.name) / "backups"), \
                patch.object(helper, "write_config_file", side_effect=lambda path, content, mode: path.write_bytes(content)):
            path, content = helper.create_backup()
        self.assertTrue(path.is_file())
        bundle, manifest = helper.validate_backup_archive(content)
        with bundle:
            helper.validate_backup_payload(bundle, manifest)
            self.assertEqual(bundle.read("root/" + helper.BACKUP_LIMIT_PREFIX + "alice"), b"max-same-clients = 6\n")

    def test_backup_rejects_empty_comment_only_or_duplicate_device_limit(self):
        files = self.complete_backup_files(("alice",))
        files[helper.BACKUP_META] = json.dumps({"users": {
            "alice": {"status": "active", "max_same_clients": 10}}}).encode()
        path = helper.BACKUP_LIMIT_PREFIX + "alice"
        for invalid in (b"", b"# comment\n", b"max-same-clients = 4\n",
                        b"max-same-clients = 10\nmax-same-clients = invalid\n"):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                files[path] = invalid
                helper.validate_backup_data(files, files.__getitem__)
        files[path] = b"max-same-clients = 10\n"
        helper.validate_backup_data(files, files.__getitem__)

    def test_restore_replaces_node_registry_and_usage_and_rolls_back(self):
        root = Path(self.temp.name)
        node_id = "a" * 24
        old = self.complete_backup_files(("alice",))
        old[helper.BACKUP_NODES] = json.dumps({"nodes": {node_id: {"name": "Old node", "last_seen": 1,
            "host": "old.example.test", "port": 443, "token_digest": "a" * 64}},
            "active": node_id, "standby": ""}).encode()
        usage_path = helper.BACKUP_NODE_USAGE_PREFIX + node_id + ".json"
        old[usage_path] = json.dumps({"available": True, "sample_time": 1, "users": {
            "alice": {"upload": 1000, "download": 2500, "last_device": {"model": "Old Phone"}}}}).encode()
        for name, raw in old.items():
            target = root / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(raw)
        new = self.complete_backup_files(("alice",))
        new[helper.BACKUP_META] = json.dumps({"users": {
            "alice": {"status": "active", "max_same_clients": 10}}}).encode()
        new[helper.BACKUP_LIMIT_PREFIX + "alice"] = b"max-same-clients = 10\n"
        active = {"ocserv.service", "ocserv-panel.service"}
        def run(args, input_text=None, timeout=30):
            if args[0] == "ocserv":
                return SimpleNamespace(returncode=0)
            _, op, service = args
            if op == "is-active":
                return SimpleNamespace(returncode=0 if service in active else 3)
            if op == "stop":
                active.discard(service)
            elif op == "start":
                active.add(service)
            return SimpleNamespace(returncode=0)
        def write(path, content, mode, owner=(0, 0)):
            path.write_bytes(content)
        with self.restore_preview(old), \
                patch.object(helper, "create_backup", return_value=(root / "safety.zip", self.pack_complete_backup(old))), \
                patch.object(helper, "run", side_effect=run), \
                patch.object(helper, "write_config_file", side_effect=write), \
                patch.object(helper, "verify_restored_panel", side_effect=[RuntimeError("HTTP failure"), None]):
            with self.assertRaisesRegex(RuntimeError, "previous files and service states restored"):
                helper.apply_backup_archive(self.pack_complete_backup(new), root=root)
        self.assertEqual((root / helper.BACKUP_NODES).read_bytes(), old[helper.BACKUP_NODES])
        self.assertEqual((root / usage_path).read_bytes(), old[usage_path])
        with self.restore_preview(old), \
                patch.object(helper, "create_backup", return_value=(root / "safety.zip", self.pack_complete_backup(old))), \
                patch.object(helper, "run", side_effect=run), \
                patch.object(helper, "write_config_file", side_effect=write), \
                patch.object(helper, "verify_restored_panel"):
            self.assertTrue(helper.apply_backup_archive(self.pack_complete_backup(new), root=root)["restored"])
        self.assertFalse((root / helper.BACKUP_NODES).exists())
        self.assertFalse((root / usage_path).exists())
        with patch.object(helper, "NODES", root / helper.BACKUP_NODES):
            self.assertEqual(helper.load_nodes()["nodes"], {})
        self.assertEqual((root / (helper.BACKUP_LIMIT_PREFIX + "alice")).read_bytes(), b"max-same-clients = 10\n")

    def test_identical_models_are_retained_as_separate_live_sessions(self):
        now = int(helper.time.time())
        device = {"model": "Phone", "platform": "Android", "agent": "Client"}
        local = {"available": True, "users": {"alice": {"sessions": 5, "devices": [device] * 5}}}
        node = helper.normalize_usage({"available": True, "sample_time": now,
            "users": {"alice": {"sessions": 5, "devices": [device] * 5}}}, now)
        merged = helper.merge_usage(local, {"node": node}, now)["users"]["alice"]
        self.assertEqual(merged["sessions"], 10)
        self.assertEqual(len(merged["devices"]), 10)

    def test_expiration_locks_account(self):
        helper.action({"op": "add_user", "username": "monthly", "password": "long-password", "days": 30})
        meta = helper.load_meta()
        meta["users"]["monthly"]["expires_at"] = 1
        helper.save_meta(meta)
        self.assertEqual(helper.action({"op": "expire"})["expired"], ["monthly"])
        self.assertIn("!testhash", helper.PASSWD.read_text())
        self.assertEqual(helper.snapshot(helper.load_meta())[0]["status"], "expired")

    def test_dns_change_restores_missing_mtu(self):
        helper.CONFIG.write_text(helper.CONFIG.read_text().replace('mtu = 1320', '#mtu = 1420'))
        helper.action({'op': 'save_dns', 'dns': ['8.8.8.8']})
        self.assertIn('mtu = 1320\n', helper.CONFIG.read_text())
        self.assertNotIn('#mtu = 1420', helper.CONFIG.read_text())

    def test_mtu_comparison_uses_real_session_values(self):
        self.assertFalse(helper.mtu_comparison({'wg_mtu': 1420, 'mtu_config_values': [1320], 'mtu_sessions': {'vpns0': 1434}}))
        self.assertTrue(helper.mtu_comparison({'wg_mtu': 1420, 'mtu_config_values': [1320], 'mtu_sessions': {'vpns0': 1320}}))
        self.assertIsNone(helper.mtu_comparison({'wg_mtu': 1420}))

    def test_invalid_dns_does_not_change_config(self):
        original = helper.CONFIG.read_text()
        with self.assertRaises(ValueError):
            helper.action({"op": "save_dns", "dns": ["not-an-ip"]})
        self.assertEqual(helper.CONFIG.read_text(), original)

    def test_valid_dns_is_applied_after_config_check(self):
        helper.action({"op": "save_dns", "dns": ["1.1.1.1", "2001:4860:4860::8888"]})
        contents = helper.CONFIG.read_text()
        self.assertIn("dns = 1.1.1.1\n", contents)
        self.assertIn("dns = 2001:4860:4860::8888\n", contents)
        self.assertEqual(contents.count("dns ="), 2)

    def test_dns_repair_keeps_working_custom_dns(self):
        original = helper.CONFIG.read_text().replace("1.1.1.1", "192.168.1.1")
        helper.CONFIG.write_text(original)
        with patch.object(helper, "responds_to_dns", return_value=True) as probe:
            result = helper.action({"op": "repair_dns"})
        probe.assert_called_once_with("192.168.1.1")
        self.assertFalse(result["changed"])
        self.assertEqual(helper.CONFIG.read_text(), original)

    def test_whatsapp_repair_removes_media_dns_failure_from_managed_ingress(self):
        broken = "192.168.1.1"
        original = helper.CONFIG.read_text().replace("dns = 1.1.1.1", f"dns = {broken}\ndns = 1.1.1.1")
        managed = ("# BEGIN UserrTM ingress vhosts\n[vhost:entry.example.com]\n"
                   f"dns = {broken}\ndns = 1.1.1.1\n# END UserrTM ingress vhosts\n")
        custom = "[vhost:custom.example.com]\ndns = 10.1.0.53\n"
        helper.CONFIG.write_text(original + custom + managed)

        def replies(address, hostname="example.com"):
            return address == "1.1.1.1" or (address == broken and hostname == "example.com") or address == "8.8.8.8"

        with patch.object(helper, "responds_to_dns", side_effect=replies):
            result = helper.action({"op": "repair_whatsapp_dns"})
        self.assertEqual(result["dns"], ["1.1.1.1", "8.8.8.8"])
        self.assertTrue(result["changed"])
        config = helper.CONFIG.read_text()
        self.assertNotIn(broken, config)
        self.assertIn(custom, config)
        self.assertIn("[vhost:entry.example.com]\ndns = 1.1.1.1\ndns = 8.8.8.8", config)

    def test_dns_accepts_private_ipv4_and_ipv6_addresses(self):
        dns = ["192.168.1.1", "fd00::53"]
        self.assertEqual(helper.action({"op": "save_dns", "dns": dns})["dns"], dns)
        self.assertEqual(helper.configured_dns(helper.CONFIG.read_text()), dns)

    def test_dns_repair_uses_only_responding_fallbacks_and_preserves_vhosts(self):
        base = helper.CONFIG.read_text().replace("dns = 1.1.1.1", "dns = 192.168.1.1 # old")
        vhost = "[vhost:private.example.com]\ndns = 10.0.0.53\n"
        helper.CONFIG.write_text(base + vhost)
        with patch.object(helper, "responds_to_dns", side_effect=lambda address: address in ("1.0.0.1", "8.8.8.8")):
            result = helper.action({"op": "repair_dns"})
        self.assertTrue(result["changed"])
        self.assertEqual(result["dns"], ["1.0.0.1", "8.8.8.8"])
        self.assertEqual(helper.get_settings()["dns"], result["dns"])
        self.assertTrue(helper.CONFIG.read_text().endswith(vhost))
        self.assertNotIn("192.168.1.1", helper.CONFIG.read_text())

    def test_dns_repair_keeps_configuration_when_all_probes_fail(self):
        original = helper.CONFIG.read_text()
        with patch.object(helper, "responds_to_dns", return_value=False):
            with self.assertRaisesRegex(RuntimeError, "No fallback"):
                helper.action({"op": "repair_dns"})
        self.assertEqual(helper.CONFIG.read_text(), original)

    def test_default_dns_replaces_custom_settings_only_with_responding_defaults(self):
        old = helper.CONFIG.read_text().replace("1.1.1.1", "192.168.1.1")
        helper.CONFIG.write_text(old)
        with patch.object(helper, "responds_to_dns", side_effect=lambda address: address == "8.8.8.8") as probe:
            result = helper.action({"op": "default_dns"})
        self.assertEqual([call.args[0] for call in probe.call_args_list], ["1.1.1.1", "8.8.8.8"])
        self.assertTrue(result["changed"])
        self.assertEqual(helper.get_settings()["dns"], ["8.8.8.8"])

    def test_default_dns_keeps_existing_when_neither_default_responds(self):
        old = helper.CONFIG.read_text()
        with patch.object(helper, "responds_to_dns", return_value=False):
            with self.assertRaisesRegex(RuntimeError, "default DNS servers did not respond"):
                helper.action({"op": "default_dns"})
        self.assertEqual(helper.CONFIG.read_text(), old)

    def test_profile_url_uses_vpn_certificate_hostname(self):
        self.assertEqual(helper.action({"op": "profile"})["endpoints"][0], {"name": "UserrTM Primary", "host": "vpn.example.com", "port": 443})

    def test_profile_hostname_handles_quoted_certificate_path(self):
        helper.CONFIG.write_text(
            'server-cert = "/opt/certs/server.pem"\n'
            'server-key = "/opt/certs/server-key.pem"\n'
            'tcp-port = 443\n',
            encoding="utf-8",
        )
        helper.VPN_DOMAIN.parent.mkdir(parents=True, exist_ok=True)
        helper.VPN_DOMAIN.write_text("vpn.example.com\n", encoding="utf-8")
        self.assertEqual(helper.action({"op": "profile"})["endpoints"][0], {"name": "UserrTM Primary", "host": "vpn.example.com", "port": 443})

    def test_reports_actual_password_file_from_auth_config(self):
        helper.CONFIG.write_text(
            'auth = "plain[passwd=/etc/ocserv/passwd]"\n'
            'server-cert = /etc/letsencrypt/live/vpn.example.com/fullchain.pem\n'
            'tcp-port = 443\n',
            encoding="utf-8",
        )
        settings = helper.get_settings()
        self.assertEqual(settings["auth_passwd"], "/etc/ocserv/passwd")
        self.assertFalse(settings["auth_file_exists"])

    def test_config_check_detects_missing_vpn_password_file(self):
        helper.CONFIG.write_text(
            'auth = "plain[passwd=/missing/ocserv/passwd]"\n'
            'server-cert = /etc/letsencrypt/live/vpn.example.com/fullchain.pem\n',
            encoding="utf-8",
        )
        with self.assertRaisesRegex(RuntimeError, "password file is missing"):
            helper.config_check()

    def test_each_customer_gets_a_private_profile_url(self):
        helper.action({"op": "add_user", "username": "alice", "password": "long-password-a"})
        helper.action({"op": "add_user", "username": "bob", "password": "long-password-b"})
        rows = {row["username"]: row for row in helper.snapshot(helper.load_meta())}
        self.assertNotEqual(rows["alice"]["profile_token"], rows["bob"]["profile_token"])
        profile = helper.action({"op": "customer_profile", "token": rows["alice"]["profile_token"]})
        self.assertEqual(profile["username"], "alice")
        self.assertEqual(profile["endpoints"][0]["host"], "vpn.example.com")
        helper.action({"op": "disable_user", "username": "alice"})
        with self.assertRaises(ValueError):
            helper.action({"op": "customer_profile", "token": rows["alice"]["profile_token"]})

    def test_profile_url_is_revoked_on_customer_delete(self):
        helper.action({"op": "add_user", "username": "revoke", "password": "long-password"})
        token = helper.snapshot(helper.load_meta())[0]["profile_token"]
        helper.action({"op": "delete_user", "username": "revoke"})
        with self.assertRaises(ValueError):
            helper.action({"op": "customer_profile", "token": token})

    def test_profile_url_is_unavailable_after_expiry(self):
        helper.action({"op": "add_user", "username": "expired", "password": "long-password"})
        meta = helper.load_meta()
        token = meta["users"]["expired"]["profile_token"]
        meta["users"]["expired"]["expires_at"] = 1
        helper.save_meta(meta)
        with self.assertRaises(ValueError):
            helper.action({"op": "customer_profile", "token": token})


if __name__ == "__main__":
    unittest.main()
