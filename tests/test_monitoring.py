import importlib.machinery
import importlib.util
import io
import json
import os
import runpy
import tarfile
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import update_panel

SENSOR = Path(__file__).resolve().parents[1] / "helper" / "panel-traffic"
loader = importlib.machinery.SourceFileLoader("panel_traffic", str(SENSOR))
spec = importlib.util.spec_from_loader(loader.name, loader)
traffic = importlib.util.module_from_spec(spec)
loader.exec_module(traffic)


class TrafficTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        sample = patch.object(traffic, "CPU_SAMPLE", Path(directory.name) / "cpu.json")
        sample.start()
        self.addCleanup(sample.stop)

    def test_counts_completed_and_active_traffic_and_distinguishes_unavailable(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            config = root / "ocserv.conf"
            config.write_text(f"disconnect-script = {traffic.HOOK}\n")
            active = [
                {"ID": 3, "Username": "alice", "State": "connected", "RX": "25", "TX": "50", "DTLS cipher": "AES-GCM"},
                {"ID": 4, "Username": "alice", "State": "connected", "RX": "5", "TX": "6"},
                {"Username": "bob", "State": "auth", "RX": "10", "TX": "20"},
            ]
            with patch.multiple(traffic, DB=root / "traffic.db", CONFIG=config):
                with patch.dict(os.environ, REASON="disconnect", USERNAME="alice", STATS_BYTES_IN="100", STATS_BYTES_OUT="200"):
                    traffic.save_session()
                with patch.object(traffic.subprocess, "run", return_value=SimpleNamespace(returncode=0, stdout=json.dumps(active))):
                    live = traffic.usage_report()
                with patch.object(traffic.subprocess, "run", return_value=SimpleNamespace(returncode=1, stdout="")):
                    offline_source = traffic.usage_report()
            self.assertTrue(live["available"])
            self.assertTrue(live["recording"])
            self.assertEqual(list(live["users"]), ["alice"])
            self.assertEqual([live["users"]["alice"][key] for key in ("upload", "download", "sessions", "dtls")],
                             [130, 256, 2, 1])
            self.assertEqual(live["users"]["alice"]["live_counters"], {"3:0": [25, 50], "4:0": [5, 6]})
            self.assertEqual(live["live_traffic"], {"upload": 30, "download": 56, "partial": False})
            self.assertFalse(offline_source["available"])
            self.assertEqual(offline_source["users"]["alice"]["download"], 200)
            self.assertNotIn("live_counters", offline_source["users"]["alice"])

    def test_live_telemetry_reports_ten_devices(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            config = root / "ocserv.conf"
            config.write_text(f"disconnect-script = {traffic.HOOK}\n")
            rows = [{"ID": i + 1, "Username": "alice", "State": "connected",
                     "RX": "1", "TX": "2", "Device Type": f"Phone {i}"}
                    for i in range(10)]
            with patch.multiple(traffic, DB=root / "traffic.db", CONFIG=config), \
                    patch.object(traffic, "live_sessions", return_value=rows):
                report = traffic.usage_report()
            self.assertEqual(report["users"]["alice"]["sessions"], 10)
            self.assertEqual(len(report["users"]["alice"]["devices"]), 10)

    def test_missing_counter_is_not_a_zero_speed_sample(self):
        with tempfile.TemporaryDirectory() as directory:
            config = Path(directory) / "ocserv.conf"
            config.write_text("")
            rows = [
                {"ID": 3, "Username": "alice", "State": "connected", "RX": "0", "TX": "0"},
                {"ID": 4, "Username": "alice", "State": "connected", "RX": "invalid"},
            ]
            with patch.multiple(traffic, DB=Path(directory) / "traffic.db", CONFIG=config), \
                    patch.object(traffic, "live_sessions", return_value=rows):
                report = traffic.usage_report()
        self.assertTrue(report["live_traffic"]["partial"])
        self.assertTrue(report["users"]["alice"]["partial"])
        self.assertEqual(report["users"]["alice"]["live_counters"], {"3:0": [0, 0]})

    def test_session_reset_only_closes_the_selected_worker(self):
        rows = [
            {"ID": 30, "Username": "alice", "State": "connected", "Connected at": "2025-01-01 10:11"},
            {"ID": 31, "Username": "alice", "State": "connected", "Connected at": "2025-01-01 10:12"},
            {"ID": 32, "Username": "bob", "State": "connected", "Connected at": "2025-01-01 10:11"},
        ]
        target = traffic.session_key(rows[0])
        with patch.object(traffic, "live_sessions", return_value=rows), \
                patch.object(traffic.subprocess, "run", return_value=SimpleNamespace(returncode=0)) as run:
            self.assertEqual(traffic.disconnect_sessions({"alice": [target]}), 1)
            run.assert_called_once()
            self.assertEqual(run.call_args.args[0], ["occtl", "--", "disconnect", "id", "30"])
            rows.pop(0)
            self.assertEqual(traffic.disconnect_sessions({"alice": [target]}), 0)
            self.assertEqual(run.call_count, 1)

    def test_transport_upgrade_preserves_custom_settings_and_virtual_hosts(self):
        vhost = "[vhost:test.example]\nkeepalive = 900\nmobile-dpd = 1800\n"
        source = "keepalive = 32400 # old\nmobile-dpd = 1800\nroute = 10.1.0.0/16\ndeny-roaming = true\n" + vhost
        result = traffic.recovery_config(source)
        self.assertIn("keepalive = 30 # old", result)
        self.assertEqual(result.count("mobile-dpd = 1800"), 1)
        self.assertIn("mobile-dpd = 300", result)
        self.assertIn("switch-to-tcp-timeout = 25\n", result)
        self.assertIn("route = 10.1.0.0/16\ndeny-roaming = true", result)
        self.assertTrue(result.endswith(vhost))
        self.assertEqual(traffic.recovery_checks(result), {"keepalive": True, "mobile_dpd": True, "tcp_fallback": True,
                                                           "roaming_allowed": False, "session_timeouts_disabled": True,
                                                           "reconnect_window": 300})
        self.assertEqual(traffic.recovery_config(result), result)
        override = "keepalive = 47\nmobile-dpd = 90\nswitch-to-tcp-timeout = 49\n"
        self.assertTrue(traffic.recovery_config(override).startswith(override))

    def test_ingress_migration_is_identical_to_hub_rendering(self):
        project = Path(__file__).resolve().parents[1]
        hub = runpy.run_path(str(project / "scripts/tunnel-hub.py"))
        domain = "relay.example.test"
        initial = ("auth = plain\nudp-port = 443\nkeepalive = 30\ndpd = 90\n"
                   "mobile-dpd = 1800\nidle-timeout = 600\nmobile-idle-timeout = 900\n"
                   "session-timeout = 10000\nmtu = 1320\ndns = 1.1.1.1\n")
        original = hub["vhost_config"](initial, {domain}, copy_legacy_udp=True)
        changed = traffic.recovery_config(original)
        self.assertEqual(changed.count("session-timeout = 0"), 2)
        self.assertEqual(changed.count("mobile-dpd = 300"), 2)
        self.assertEqual(changed.count("udp-port = 443"), 2)
        self.assertEqual(traffic.recovery_config(changed), changed)
        self.assertEqual(hub["vhost_config"](changed, {domain}, copy_legacy_udp=True), changed)
        self.assertTrue(hub["reloadable_vhost_change"](original, changed))
        self.assertFalse(hub["reloadable_vhost_change"](original, initial))

    def test_mtu_normalization_preserves_discovery_and_virtual_hosts(self):
        source = "try-mtu-discovery = false\n#mtu = 1420\nmtu = 1472\n[vhost:test.example]\nmtu = 1434\nroute = default\n"
        expected = "try-mtu-discovery = false\nmtu = 1320\n[vhost:test.example]\nmtu = 1320\nroute = default\n"
        for normalize in (traffic.enforce_mtu, update_panel.enforce_mtu):
            self.assertEqual(normalize(source), expected)
            self.assertEqual(normalize(expected), expected)

    def test_device_model_disconnect_and_memory_are_reported(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            config = root / "ocserv.conf"
            config.write_text(f"disconnect-script = {traffic.HOOK}\n")
            memory = root / "meminfo"
            memory.write_text("MemTotal: 4096 kB\nMemAvailable: 1024 kB\n")
            with patch.multiple(traffic, DB=root / "traffic.db", CONFIG=config, MEMINFO=memory):
                with patch.dict(os.environ, REASON="connect", USERNAME="alice", ID="12",
                                DEVICE_TYPE="iPhone 16 Pro", DEVICE_PLATFORM="iOS", USER_AGENT="Cisco Secure Client"):
                    with patch.object(traffic.time, "time", return_value=100):
                        traffic.save_session()
                with patch.object(traffic, "live_sessions", return_value=[
                    {"ID": 12, "Username": "alice", "State": "connected", "RX": "0", "TX": "12"}
                ]):
                    live = traffic.usage_report()
                self.assertEqual(live["users"]["alice"]["devices"][0]["model"], "iPhone 16 Pro")
                with patch.dict(os.environ, REASON="disconnect", USERNAME="alice", ID="12",
                                DEVICE_TYPE="", DEVICE_PLATFORM="", USER_AGENT="", STATS_BYTES_IN="8", STATS_BYTES_OUT="12"):
                    with patch.object(traffic.time, "time", return_value=130):
                        traffic.save_session()
                with patch.object(traffic, "live_sessions", return_value=[]):
                    report = traffic.usage_report()
                self.assertEqual(report["memory"], {"used": 3145728, "total": 4194304})
                customer = report["users"]["alice"]
                self.assertEqual((customer["connected_at"], customer["disconnected_at"]), (100, 130))
                self.assertEqual(customer["last_device"]["model"], "iPhone 16 Pro")
                self.assertEqual(customer["download"], 12)

    def test_multiple_reported_device_types_are_retained_after_disconnect(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            config = root / "ocserv.conf"
            config.write_text(f"disconnect-script = {traffic.HOOK}\n")
            with patch.multiple(traffic, DB=root / "traffic.db", CONFIG=config):
                for model, platform, identifier, stamp in (("iPhone 16 Pro","iOS","10",100),("SM-F966B","Android","11",200),("iPhone 16 Pro","iOS","12",300)):
                    with patch.dict(os.environ, REASON="connect", USERNAME="alice", ID=identifier,
                                    DEVICE_TYPE=model, DEVICE_PLATFORM=platform, USER_AGENT="Cisco Secure Client"):
                        with patch.object(traffic.time,"time",return_value=stamp):
                            traffic.save_session()
                    with patch.dict(os.environ, REASON="disconnect", USERNAME="alice", ID=identifier,
                                    DEVICE_TYPE="", DEVICE_PLATFORM="", USER_AGENT="", STATS_BYTES_IN="0", STATS_BYTES_OUT="0"):
                        with patch.object(traffic.time,"time",return_value=stamp+20):
                            traffic.save_session()
                with patch.object(traffic,"live_sessions",return_value=[]):
                    records = traffic.usage_report()["users"]["alice"]["device_history"]
                self.assertEqual([entry["model"] for entry in records], ["iPhone 16 Pro","SM-F966B"])
                self.assertEqual((records[0]["first_seen"],records[0]["last_seen"]),(100,320))
                self.assertEqual((records[1]["first_seen"],records[1]["last_seen"]),(200,220))

    def test_generic_client_info_does_not_invent_a_phone_model(self):
        self.assertEqual(traffic.client_details("iPhone", "", "Cisco AnyConnect on iOS 27.3"),
                         {"model": "", "platform": "iOS 27.3", "agent": "Cisco AnyConnect on iOS 27.3"})

    def test_iphone_model_names_are_resolved_for_live_sessions_and_saved_history(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            config = root / "ocserv.conf"
            config.write_text(f"disconnect-script = {traffic.HOOK}\n")
            agent = "AnyConnect AppleSSLVPN_Darwin_ARM (iPhone) 5.1.16.264"
            sessions = [
                {"ID": 12, "Username": "alice", "State": "connected", "Device Type": "iPhone19,2",
                 "User-Agent": agent},
                {"ID": 13, "Username": "bob", "State": "connected",
                 "User-Agent": "AnyConnect iPhone18,2 iOS/27.2.1"},
                {"ID": 14, "Username": "carol", "State": "connected", "Device Type": "iPhone99,1"},
                {"ID": 15, "Username": "dana", "State": "connected", "User-Agent": agent},
            ]
            with patch.multiple(traffic, DB=root / "traffic.db", CONFIG=config):
                with patch.dict(os.environ, REASON="connect", USERNAME="alice", ID="12",
                                DEVICE_TYPE="iPhone19,2", DEVICE_PLATFORM="iOS", USER_AGENT=agent):
                    traffic.save_session()
                with patch.object(traffic, "live_sessions", return_value=sessions):
                    live = traffic.usage_report()["users"]
                with patch.object(traffic, "live_sessions", return_value=[]):
                    offline = traffic.usage_report()["users"]["alice"]
            self.assertEqual(live["alice"]["devices"][0], {"model": "iPhone 18 Pro", "platform": "iOS", "agent": agent})
            self.assertEqual(live["bob"]["devices"][0]["model"], "iPhone 17 Pro Max")
            self.assertEqual(live["carol"]["devices"][0]["model"], "iPhone99,1")
            self.assertEqual(live["dana"]["devices"][0]["model"], "")
            self.assertEqual(offline["last_device"]["model"], "iPhone 18 Pro")

    def test_anyconnect_application_version_is_not_treated_as_android_version(self):
        name = "AnyConnect Android 5.1.19.1915"
        self.assertEqual(traffic.client_details("", "", name),
                         {"model": "", "platform": "Android", "agent": name})

    def test_cpu_busy_fraction_uses_counter_deltas(self):
        with tempfile.TemporaryDirectory() as directory:
            stat = Path(directory) / "stat"
            stat.write_text("cpu 100 10 60 500 20 4 6 0 30 1\n")

            def advance(_):
                stat.write_text("cpu 120 10 70 565 25 4 6 0 45 1\n")

            with patch.object(traffic, "PROC_STAT", stat), patch.object(traffic.time, "sleep", side_effect=advance) as sleep, \
                    patch.object(traffic.time, "monotonic", side_effect=[10, 11, 12, 23, 35]), \
                    patch.object(traffic.os, "cpu_count", return_value=2):
                initial = {"percent": 30.0, "cores": 2, "window_seconds": 1}
                self.assertEqual(traffic.cpu_report(), initial)
                self.assertEqual(traffic.cpu_report(), initial)
                stat.write_text("cpu 185 10 85 1485 45 4 6 0 120 1\n")
                self.assertEqual(traffic.cpu_report(), {"percent": 7.8, "cores": 2, "window_seconds": 12})
                stat.write_text("cpu 185 10 85 2685 45 4 6 0 120 1\n")
                self.assertEqual(traffic.cpu_report(), {"percent": 0.0, "cores": 2, "window_seconds": 12})
                sleep.assert_called_once_with(1)

    def test_start_is_visible_without_a_connect_hook_and_saved_after_disconnect(self):
        started = int(datetime(2026, 11, 29, 18, 4, tzinfo=timezone.utc).timestamp())
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            config = root / "ocserv.conf"
            config.write_text(f"disconnect-script = {traffic.HOOK}\n")
            client = {"ID": 42, "Username": "fold", "State": "connected", "Connected at": "2026-11-29 18:04"}
            with patch.multiple(traffic, DB=root / "traffic.db", CONFIG=config):
                with patch.object(traffic.time, "time", return_value=started + 50):
                    with patch.object(traffic.subprocess, "run", return_value=SimpleNamespace(
                            returncode=0, stdout=json.dumps([client]))) as command:
                        audience = traffic.usage_report()
                    self.assertEqual(command.call_args.kwargs["env"]["TZ"], "UTC")
                self.assertEqual(audience["users"]["fold"]["connected_at"], started)
                with patch.dict(os.environ, REASON="disconnect", USERNAME="fold", ID="42", STATS_DURATION="75"):
                    with patch.object(traffic.time, "time", return_value=started + 75):
                        traffic.save_session()
                with patch.object(traffic, "live_sessions", return_value=[]):
                    offline = traffic.usage_report()["users"]["fold"]
                self.assertEqual((offline["connected_at"], offline["disconnected_at"]), (started, started + 75))

    def test_finishing_an_older_session_does_not_replace_a_newer_start(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            config = root / "ocserv.conf"
            config.write_text(f"disconnect-script = {traffic.HOOK}\n")
            with patch.multiple(traffic, DB=root / "traffic.db", CONFIG=config):
                with patch.dict(os.environ, REASON="connect", USERNAME="alice", ID="20", DEVICE_TYPE="iPhone 16 Pro"):
                    with patch.object(traffic.time, "time", return_value=110):
                        traffic.save_session()
                with patch.dict(os.environ, REASON="disconnect", USERNAME="alice", ID="19", STATS_DURATION="40"):
                    with patch.object(traffic.time, "time", return_value=130):
                        traffic.save_session()
                with patch.object(traffic, "live_sessions", return_value=[]):
                    report = traffic.usage_report()["users"]["alice"]
            self.assertEqual(report["connected_at"], 110)
            self.assertEqual(report["last_device"]["model"], "iPhone 16 Pro")


class UpdateTests(unittest.TestCase):
    def test_node_software_is_switched_together_and_bad_releases_leave_it_active(self):
        source = SENSOR.parents[1]
        old_version = (source / "VERSION").read_text().strip()
        major, minor, patch_version = map(int, old_version.split("."))
        newer = f"{major}.{minor}.{patch_version + 1}"
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            fixture = root / "fixture"
            for name in update_panel.NODE_FILES:
                destination = fixture / name
                destination.parent.mkdir(parents=True, exist_ok=True)
                destination.write_bytes((source / name).read_bytes())
            replace = update_panel.replace_file
            with patch.multiple(update_panel, NODE_ROOT=root / "installed", NODE_SYNC_LOCK=root / "run" / "sync.lock",
                                NODE_STATE=root, NODE_INSTALL_LOCK=root / "install.lock"), \
                    patch.object(update_panel, "replace_file", side_effect=lambda path, contents, mode:
                                 replace(path, contents, mode, (os.getuid(), os.getgid()))):
                current = update_panel.NODE_ROOT / "current"
                update_panel.link_node_release(fixture)
                old_release = current.resolve()
                self.assertEqual((current / "VERSION").read_text().strip(), old_version)
                self.assertTrue(os.access(current / "any-node", os.X_OK))
                (fixture / "VERSION").write_text(newer + "\n")
                (fixture / "scripts/node-agent.py").write_text("invalid Python =")
                with self.assertRaises(SyntaxError):
                    update_panel.link_node_release(fixture)
                self.assertEqual(current.resolve(), old_release)
                self.assertEqual(len(list(update_panel.NODE_ROOT.glob("release-*"))), 1)
                (fixture / "scripts/node-agent.py").write_bytes((source / "scripts/node-agent.py").read_bytes())
                run_id, revision = "a" * 24, "b" * 40
                (root / "update-request.json").write_text(json.dumps({"id": run_id, "version": newer}))
                payload = io.BytesIO()
                with tarfile.open(fileobj=payload, mode="w:gz") as archive:
                    for name in update_panel.NODE_FILES:
                        archive.add(fixture / name, arcname="repository/" + name)
                payload.seek(0)
                payload.geturl = lambda: f"https://codeload.github.com/{update_panel.REPO}/tar.gz/{revision}"
                with patch.object(update_panel, "update_candidate", return_value=(newer, revision)), \
                        patch.object(update_panel, "urlopen", return_value=payload):
                    update_panel.update_node_online()
                status = json.loads((root / "update-status.json").read_text())
                self.assertEqual(status, {"id": run_id, "phase": "installed"})
                self.assertNotEqual(current.resolve(), old_release)
                self.assertEqual((current / "VERSION").read_text().strip(), newer)

    def test_online_node_update_rejects_a_version_not_on_the_official_branch(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "current").mkdir()
            (root / "current" / "VERSION").write_text("1.7.4\n")
            run_id = "a" * 24
            (root / "update-request.json").write_text(json.dumps({"id": run_id, "version": "1.7.5"}))
            replace = update_panel.replace_file
            with patch.multiple(update_panel, NODE_ROOT=root, NODE_STATE=root, NODE_INSTALL_LOCK=root / "lock"), \
                    patch.object(update_panel, "replace_file", side_effect=lambda path, contents, mode:
                                 replace(path, contents, mode, (os.getuid(), os.getgid()))), \
                    patch.object(update_panel, "update_candidate", return_value=("1.7.6", "a" * 40)), \
                    patch.object(update_panel, "fetch_release") as fetch:
                with self.assertRaisesRegex(ValueError, "published release has changed"):
                    update_panel.update_node_online()
                fetch.assert_not_called()
            self.assertEqual(json.loads((root / "update-status.json").read_text()), {"id": run_id, "phase": "failed"})

    def test_archive_uses_only_expected_regular_files(self):
        for bad_entry in (False, True):
            with self.subTest(bad_entry=bad_entry), tempfile.TemporaryDirectory() as directory:
                buffer = io.BytesIO()
                with tarfile.open(fileobj=buffer, mode="w:gz") as archive:
                    for name in set(update_panel.FILES) | {"requirements.txt", "../../elsewhere"}:
                        data = b"1.5.0\n" if name == "VERSION" else b"regular content"
                        entry = tarfile.TarInfo("repository/" + name)
                        entry.size = len(data)
                        if bad_entry and name == "app.py":
                            entry.type = tarfile.SYMTYPE
                            entry.linkname = "/etc/passwd"
                            entry.size = 0
                        archive.addfile(entry, io.BytesIO(data))
                response = io.BytesIO(buffer.getvalue())
                sha = "a" * 40
                response.geturl = lambda: f"https://codeload.github.com/{update_panel.REPO}/tar.gz/{sha}"
                with patch.object(update_panel, "urlopen", return_value=response):
                    target = Path(directory)
                    if bad_entry:
                        with self.assertRaisesRegex(ValueError, "invalid files"):
                            update_panel.fetch_release("1.5.0", sha, target)
                    else:
                        update_panel.fetch_release("1.5.0", sha, target)
                        self.assertEqual((target / "VERSION").read_text(), "1.5.0\n")

    def test_vhost_udp_cleanup_keeps_global_ports_and_legacy_dtls(self):
        source = ("tcp-port = 443\nudp-port = 444\n"
                  "[vhost:one.example]\nudp-port = 444\nmtu = 1320\n"
                  "[vhost:two.example]\n  udp-port = 444\ndns = 1.1.1.1\n")
        stripped = update_panel.remove_vhost_udp_ports(source)
        self.assertEqual(stripped.count("udp-port = 444"), 1)
        self.assertIn("tcp-port = 443", stripped)
        self.assertIn("dns = 1.1.1.1", stripped)
        self.assertEqual(update_panel.remove_vhost_udp_ports(stripped), stripped)
        with patch.object(update_panel, "modern_vhost_udp", return_value=False):
            self.assertEqual(update_panel.ocserv_configuration(source).count("udp-port = 444"), 3)
        with patch.object(update_panel, "modern_vhost_udp", return_value=True):
            self.assertEqual(update_panel.ocserv_configuration(source).count("udp-port = 444"), 1)
        hub = runpy.run_path(str(Path(__file__).resolve().parents[1] / "scripts" / "tunnel-hub.py"))
        self.assertEqual(hub["vhost_config"](source, set(), copy_legacy_udp=True), source)
        self.assertEqual(hub["vhost_config"](source, set(), copy_legacy_udp=False).count("udp-port = 444"), 1)

    def test_existing_custom_disconnect_hook_is_preserved(self):
        vhost = "[vhost:test.example]\nconnect-script = /usr/local/sbin/vhost-connect\n"
        source = "route = default\nuse-occtl = false\ndisconnect-script = /usr/local/sbin/custom\n" + vhost
        result = update_panel.ocserv_configuration(source)
        self.assertIn("use-occtl = true", result)
        self.assertIn("disconnect-script = /usr/local/sbin/custom", result)
        self.assertIn(f"connect-script = {update_panel.HOOK}", result)
        self.assertTrue(result.endswith(vhost))
        self.assertEqual(update_panel.ocserv_configuration(result), result)

    def test_upgrade_removes_only_the_panel_owned_direct_routes(self):
        config = (
            "route = default\ndns = 1.1.1.1\nno-route = 192.0.2.0/24\n"
            "# BEGIN UserrTM direct IPv4 routes\nno-route = 10.0.0.0/8\n# END UserrTM direct IPv4 routes\n"
            "[vhost:custom.example]\nno-route = 10.0.0.0/8\n"
            "# BEGIN UserrTM ingress vhosts\n[vhost:entry.example]\n"
            "no-route = 192.0.2.0/24\nno-route = 10.0.0.0/8\n# END UserrTM ingress vhosts\n"
        )
        migrated = update_panel.ocserv_configuration(config)
        self.assertNotIn("UserrTM direct IPv4 routes", migrated)
        self.assertEqual(migrated.count("no-route = 10.0.0.0/8"), 1)
        self.assertIn("[vhost:custom.example]\nno-route = 10.0.0.0/8", migrated)
        self.assertEqual(migrated.count("no-route = 192.0.2.0/24"), 2)
        self.assertIn("dns = 1.1.1.1", migrated)
        self.assertEqual(update_panel.ocserv_configuration(migrated), migrated)

    def test_failed_health_check_restores_old_files(self):
        root = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as directory:
            mock_app = Path(directory)
            installed = {}
            for key in update_panel.FILES:
                destination = mock_app / key
                destination.parent.mkdir(parents=True, exist_ok=True)
                destination.write_bytes(b"1.4.0\n" if key == "VERSION" else b"old")
                installed[key] = destination
            (mock_app / "requirements.txt").write_bytes((root / "requirements.txt").read_bytes())
            config = mock_app / "ocserv.conf"
            original_config = "route = default\n"
            config.write_text(original_config)
            blocked = RuntimeError("health failed")
            stages = []
            def replace(destination, content, *_):
                destination.write_bytes(content)
            send_hup = ("systemctl", "kill", "--kill-who=main", "--signal=HUP", "ocserv.service")
            with patch.multiple(update_panel, APP=mock_app, CONFIG=config, FILES=installed), \
                    patch.object(update_panel, "replace_file", side_effect=replace), \
                    patch.object(update_panel, "managed_service_changes", return_value={}), \
                    patch.object(update_panel, "command", return_value=SimpleNamespace(returncode=0)) as command, \
                    patch.object(update_panel, "wait_for_panel", side_effect=blocked):
                with self.assertRaisesRegex(RuntimeError, "health failed"):
                    update_panel.upgrade(root, report=stages.append)
            commands = [item.args for item in command.call_args_list]
            self.assertEqual(commands.count(send_hup), 2)
            self.assertNotIn(("systemctl", "restart", "ocserv.service"), commands)
            self.assertEqual(installed["VERSION"].read_text(), "1.4.0\n")
            self.assertEqual(installed["app.py"].read_bytes(), b"old")
            self.assertEqual(config.read_text(), original_config)
            self.assertEqual(stages, ["installing", "restarting", "health", "rollback"])

    def test_certbot_hook_migrates_generated_hook_and_preserves_custom_hook(self):
        root = Path(__file__).resolve().parents[1]
        installer = root / "scripts" / "install-core.sh"
        original = installer.read_text().split("<<HOOK\n", 1)[1].split("\nHOOK\n", 1)[0] + "\n"
        original = original.replace(r"\$", "$").replace("${DOMAIN}", "vpn.example.test")
        with tempfile.TemporaryDirectory() as directory:
            hook = Path(directory) / "renew-hook"
            hook.write_text(original)
            with patch.object(update_panel, "CERT_HOOK", hook):
                current = update_panel.managed_cert_hook()
                self.assertIn(b"--renew-certificate vpn.example.test", current)
                self.assertIn(b"systemctl reload nginx.service", current)
                hook.write_text(original.replace(" nginx.service", ""))
                legacy = update_panel.managed_cert_hook()
                self.assertIn(b"--renew-certificate vpn.example.test", legacy)
                self.assertNotIn(b"nginx", legacy)
                hook.write_text(original + "# custom behavior\n")
                self.assertIsNone(update_panel.managed_cert_hook())

    def test_primary_renewal_reloads_ocserv_and_only_restarts_web_panel(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            lineage = root / "example.test"
            config = root / "ocserv.conf"
            config.write_text(f"server-cert = {lineage}/fullchain.pem\n")
            with patch.multiple(update_panel, CONFIG=config, CONFIG_LOCK=root / "lock", CERT_DIR=root), \
                    patch.dict(os.environ, {"RENEWED_LINEAGE": str(root / "other.example.test")}), \
                    patch.object(update_panel, "command") as command:
                update_panel.renew_certificate("example.test")
                command.assert_not_called()
                with patch.dict(os.environ, {"RENEWED_LINEAGE": str(lineage)}):
                    update_panel.renew_certificate("example.test")
            calls = [item.args for item in command.call_args_list]
            self.assertIn(("systemctl", "kill", "--kill-who=main", "--signal=HUP", "ocserv.service"), calls)
            self.assertIn(("systemctl", "restart", "ocserv-panel.service"), calls)
            self.assertNotIn(("systemctl", "restart", "ocserv.service"), calls)

    def test_status_marks_a_stale_running_job_interrupted(self):
        with tempfile.TemporaryDirectory() as directory:
            status = Path(directory) / "status.json"
            status.write_text(json.dumps({"phase": "running", "stage": "health", "updated_at": 1}))
            with patch.object(update_panel, "STATUS", status):
                self.assertEqual(update_panel.read_status()["phase"], "interrupted")


if __name__ == "__main__":
    unittest.main()
