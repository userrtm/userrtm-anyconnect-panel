"""Reproduce the session, history and account edge cases in isolated files."""
import importlib.machinery
import importlib.util
import os
import shutil
import sqlite3
import tempfile
import unittest
from contextlib import ExitStack
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]


def load_helper(filename):
    loader = importlib.machinery.SourceFileLoader(filename, str(ROOT / 'helper' / filename))
    spec = importlib.util.spec_from_loader(filename, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


traffic = load_helper('panel-traffic')
panel = load_helper('ocserv-panel-helper')


class ReportedDeviceTests(unittest.TestCase):
    def test_android_user_agent_models_and_generic_values(self):
        for agent in ("OpenConnect VPN Agent (Java)", "Cisco AnyConnect"):
            prefix = agent + " (Linux; Android 14; en-US; "
            with self.subTest(agent=agent):
                self.assertEqual(traffic.client_details("Android 14", "android", prefix + "CPH2451 Build/A.10)")["model"], "CPH2451")
                self.assertEqual(traffic.client_details("SM-S921B", "android", prefix + "Pixel 8 Build/A)")["model"], "SM-S921B")
                self.assertEqual(traffic.client_details("", "", prefix + "K Build/SM-S921B)"),
                                 {"model": "", "platform": "Android 14", "agent": prefix + "K Build/SM-S921B)"})
                for placeholder in ("K", "Android", "Unknown"):
                    self.assertEqual(traffic.client_details("android", "android", prefix + placeholder + " Build/A)")["model"], "")
                self.assertEqual(traffic.client_details("apple-ios", "", agent)["model"], "")
                self.assertEqual(traffic.client_details("iPhone 15", "iOS", agent)["model"], "iPhone 15")

    def test_explicit_openconnect_models_and_build_ids(self):
        agent = 'OpenConnect VPN Agent (Java)'
        for generic in ('Android phone', 'Android tablet 14', 'Android 15 mobile', 'Android device'):
            with self.subTest(generic=generic):
                self.assertEqual(traffic.client_details(generic, 'Android', agent)['model'], '')
                self.assertEqual(traffic.client_details(generic, 'Android',
                                 agent + ' (Linux; Android 15; SM-S948B Build/UP1A)')['model'], 'SM-S948B')
        for suffix, expected in (
                (' (Android 13; model=M2101K9G)', 'M2101K9G'),
                (' (device_model: Xiaomi 14T Pro; Android)', 'Xiaomi 14T Pro'),
                (' X-AnyConnect-Device-Type="Samsung SM-S948B"', 'Samsung SM-S948B'),
                (' (Linux; Android 15; Build/SM-S948B)', ''),
                (' Model=K Build/SM-S948B', ''),
                (' (model=Android 15)', ''),
                (' (model=UP1A.231005.007)', ''),
                (' (Android 15; sdk_gphone64_arm64 Build/TEST)', ''),
                (' (Android; Build/iPhone18,2)', ''),
                ('', '')):
            with self.subTest(suffix=suffix):
                self.assertEqual(traffic.client_details('', '', agent + suffix)['model'], expected)
        self.assertEqual(traffic.client_details('SM-S921B', 'Android', agent + ' model=CPH2451')['model'], 'SM-S921B')

    def test_two_workers_keep_their_own_device_and_do_not_reuse_an_old_pid(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            config = root / "ocserv.conf"
            config.write_text("")
            start = 1735726260  # 2025-01-01 10:11 UTC
            agent = "OpenConnect VPN Agent (Java)"
            sessions = [{"ID": pid, "Username": "same", "State": "connected", "Device": "vpns0",
                         "Connected at": "2025-01-01 10:11", "User-Agent": agent} for pid in (11, 12, 13)]
            with patch.multiple(traffic, DB=root / "traffic.db", CONFIG=config), patch.object(traffic, "cpu_report"), \
                    patch.object(traffic, "live_sessions", return_value=sessions), \
                    patch.object(traffic.time, "time", return_value=start + 12) as clock:
                for pid, model in ((11, "SM-S921B"), (12, "CPH2451")):
                    with patch.dict(os.environ, USERNAME="same", REASON="connect", ID=str(pid),
                                    USER_AGENT=agent, DEVICE_PLATFORM="android", DEVICE_TYPE=model):
                        traffic.save_session()
                devices = traffic.usage_report()["users"]["same"]["devices"]
                self.assertEqual([device["model"] for device in devices], ["SM-S921B", "CPH2451", ""])
                # ocserv 1.3+ can distinguish two workers with the same PID and
                # the same displayed start minute. The disconnect key stays stable.
                clock.return_value = start + 35
                key = traffic.session_key(sessions[0])
                sessions[0]["raw_connected_at"] = str(start + 23)
                sessions[1]["raw_connected_at"] = start + 12
                devices = traffic.node_report(include_users=True)["usage"]["users"]["same"]["devices"]
                self.assertEqual([device["model"] for device in devices], ["", "CPH2451", ""])
                self.assertEqual(traffic.session_key(sessions[0]), key)
                clock.return_value = start + 75
                sessions[0]["raw_connected_at"] = "invalid"
                sessions[0]["Connected at"] = "2025-01-01 10:12"
                self.assertEqual(traffic.usage_report()["users"]["same"]["devices"][0]["model"], "")
                sessions[0]["Last connected at"] = sessions[0].pop("Connected at")
                self.assertEqual(traffic.usage_report()["users"]["same"]["devices"][0]["model"], "")
                with patch.dict(os.environ, USERNAME="same", REASON="disconnect", ID="12", DEVICE_TYPE="",
                                USER_AGENT="", DEVICE_PLATFORM=""):
                    traffic.save_session()
                self.assertEqual(traffic.usage_report()["users"]["same"]["last_device"]["model"], "CPH2451")

    def test_long_user_agents_and_os_only_clients(self):
        agent = 'OpenConnect ' + 'x' * 170 + ' (Linux; Android 15; Xiaomi 14T Pro Build/V1)'
        self.assertEqual(traffic.client_details('', 'Android', agent)['model'], 'Xiaomi 14T Pro')
        for reported in ('iPhone', 'iPad', 'iOS 18.1', 'Android-13', 'Linux', 'tablet', 'mobile', 'K'):
            self.assertEqual(traffic.client_details(reported, '', 'AnyConnect')['model'], '')
        self.assertEqual(traffic.iphone_model_name('iPhone92,3'), 'iPhone92,3')

    def test_ten_identical_workers_are_separate_online_and_in_history(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            config = root / 'ocserv.conf'
            config.write_text('')
            rows = [{'ID': n, 'Username': 'same', 'State': 'connected',
                     'RX': str(n), 'TX': str(2 * n)} for n in range(1, 11)]
            with patch.multiple(traffic, DB=root / 'traffic.db', CONFIG=config), \
                    patch.object(traffic, 'cpu_report', return_value=None), \
                    patch.object(traffic, 'live_sessions', return_value=rows), \
                    patch.object(traffic.time, 'time', return_value=12345) as clock:
                for n in range(1, 11):
                    with patch.dict(os.environ, clear=True, USERNAME='same', REASON='connect', ID=str(n),
                                    DEVICE_TYPE='SM-S948B', DEVICE_PLATFORM='Android', USER_AGENT='AnyConnect'):
                        traffic.save_session()
                current = traffic.usage_report()['users']['same']
                self.assertEqual([d['model'] for d in current['devices']], ['SM-S948B'] * 10)
                self.assertEqual((current['upload'], current['download']), (55, 110))
                for n in range(10, 0, -1):
                    clock.return_value += 1
                    with patch.dict(os.environ, clear=True, USERNAME='same', REASON='disconnect', ID=str(n),
                                    STATS_BYTES_IN=str(n), STATS_BYTES_OUT=str(2 * n)):
                        traffic.save_session()
                rows.clear()
                local = traffic.usage_report()
                saved = local['users']['same']
                self.assertEqual((saved['sessions'], saved['upload'], saved['download']), (0, 55, 110))
                self.assertEqual(len(saved['device_history']), 10)
                self.assertEqual({d['last_seen'] for d in saved['device_history']}, set(range(12346, 12356)))
                node = panel.normalize_usage(local, clock.return_value)
                merged = panel.merge_usage({'available': True, 'users': {}}, {'node': node}, clock.return_value)
                self.assertEqual(len(merged['users']['same']['device_history']), 10)


class CustomerTests(unittest.TestCase):
    def setUp(self):
        self.contexts = ExitStack()
        self.addCleanup(self.contexts.close)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.contexts.enter_context(patch.multiple(panel, META=root / 'users.json', NODES=root / 'nodes.json',
                                         USER_CONFIG_DIR=root / 'limits', CUSTOMER_LOCK=root / 'lock',
                                         SECRET_KEY=root / 'secret', PASSWD=root / 'ocpasswd',
                                         TRAFFIC=str(ROOT / 'helper' / 'panel-traffic')))
        self.contexts.enter_context(patch.multiple(traffic, DB=root / 'traffic.db'))
        panel.SECRET_KEY.write_text('test-only')
        panel.PASSWD.touch(mode=0o600)
        self.commands = []

    def fake_run(self, args, input_text=None, timeout=30):
        self.commands.append(args)
        if args == ['occtl', '--json', 'show', 'users']:
            return SimpleNamespace(returncode=0, stdout='[]')
        if args[:3] == ['occtl', 'terminate', 'user']:
            return SimpleNamespace(returncode=1, stdout='', stderr='Unknown command')
        self.assertEqual(args[0], 'ocpasswd')
        path, username = Path(args[2]), args[-1]
        records = {row.partition(':')[0]: row.rsplit(':', 1)[-1] for row in path.read_text().splitlines()}
        if '-d' in args:
            records.pop(username)
        elif '-l' in args:
            records[username] = '!' + records[username].lstrip('!')
        elif '-u' in args:
            records[username] = records[username].lstrip('!')
        else:
            records[username] = 'HASH'
        path.write_text(''.join(f'{name}:*:{value}\n' for name, value in records.items()))
        return SimpleNamespace(returncode=0, stdout='')

    def action(self, op, **args):
        return panel.locked_action({'op': op, 'username': 'client', **args})

    def test_recreated_account_does_not_inherit_usage_history_or_late_disconnect(self):
        with patch.object(panel, 'run', side_effect=self.fake_run), \
                patch.object(traffic.time, 'time', return_value=1000) as clock:
            self.action('add_user', password='old')
            with patch.dict(os.environ, clear=True, USERNAME='client', REASON='connect', ID='88', DEVICE_TYPE='Pixel 8'):
                traffic.save_session()
            with sqlite3.connect(traffic.DB) as db:
                db.executemany('INSERT INTO usage VALUES (?, ?, ?)', [('client', 500, 300), ('other', 2, 1)])
            clock.return_value = 1100
            self.action('delete_user')
            self.action('add_user', password='new')
            clock.return_value = 1105
            with patch.dict(os.environ, clear=True, USERNAME='client', REASON='disconnect', ID='88',
                            STATS_BYTES_IN='100', STATS_BYTES_OUT='200', STATS_DURATION='105'):
                traffic.save_session()
            with sqlite3.connect(traffic.DB) as db:
                for table in ('usage', 'client_history', 'device_history', 'active_devices', 'parallel_history'):
                    self.assertFalse(db.execute(f"SELECT * FROM {table} WHERE username='client'").fetchall())
                self.assertEqual(db.execute('SELECT * FROM usage').fetchall(), [('other', 2, 1)])
            with patch.dict(os.environ, clear=True, USERNAME='client', REASON='connect', ID='99', DEVICE_TYPE='Pixel 9'):
                traffic.save_session()
            clock.return_value = 1110
            with patch.dict(os.environ, clear=True, USERNAME='client', REASON='disconnect', ID='99',
                            STATS_BYTES_IN='10', STATS_BYTES_OUT='20'):
                traffic.save_session()
            with sqlite3.connect(traffic.DB) as db:
                self.assertEqual(db.execute("SELECT up,down FROM usage WHERE username='client'").fetchone(), (10, 20))
                self.assertEqual(db.execute('SELECT model FROM device_history').fetchall(), [('Pixel 9',)])

    def test_delete_is_exact_and_preserves_every_other_record(self):
        retained = b'client2:*:safe\r\n# comment\nClient:*:also-safe\n'
        panel.PASSWD.write_bytes(b'client:*:old\n' + retained + b'client:*:duplicate\nclient:broken\nclient')
        panel.save_meta({'users': {'client': {'status': 'disabled'}, 'client2': {'status': 'active'}}})
        panel.set_connection_limit('client', 10)
        with patch.object(panel, 'run', side_effect=self.fake_run):
            with self.assertRaises(ValueError):
                self.action('delete_user', force='true')
            self.assertFalse(self.commands)
            self.action('delete_user')
        self.assertEqual(panel.PASSWD.read_bytes(), retained)
        self.assertEqual(panel.PASSWD.stat().st_mode & 0o777, 0o600)
        self.assertEqual(set(panel.load_meta()['users']), {'client2'})
        self.assertFalse((panel.USER_CONFIG_DIR / 'client').exists())
        read = ['occtl', '--json', 'show', 'users']
        self.assertEqual(self.commands, [read, ['occtl', 'terminate', 'user', 'client'], read])

    def test_delete_legacy_limit_only_or_missing_credential(self):
        panel.PASSWD.write_bytes(b'client2:*:safe\n')
        with patch.object(panel, 'run', side_effect=self.fake_run):
            for users in ({}, {'client': {'status': 'expired'}}):
                panel.save_meta({'users': users})
                panel.set_connection_limit('client', 10)
                self.action('delete_user')
                self.assertFalse((panel.USER_CONFIG_DIR / 'client').exists())
                self.assertNotIn('client', panel.load_meta()['users'])
                self.assertEqual(panel.PASSWD.read_bytes(), b'client2:*:safe\n')
            with self.assertRaisesRegex(ValueError, 'Customer not found'):
                self.action('delete_user')

    def test_missing_password_requires_explicit_enable_and_restores_limit(self):
        panel.PASSWD.write_text('other:*:safe\n')
        panel.save_meta({'users': {'client': {'status': 'active', 'max_same_clients': 10}}})
        panel.USER_CONFIG_DIR.mkdir()
        (panel.USER_CONFIG_DIR / 'client').write_bytes(b'')
        row = panel.snapshot(panel.load_meta())[0]
        self.assertTrue(row['password_missing'])
        self.assertEqual(row['status'], 'disabled')
        with patch.object(panel, 'run', side_effect=self.fake_run):
            with self.assertRaises(ValueError):
                self.action('reset_password', username='unknown', password='sample')
            self.action('reset_password', password='new')
            self.assertEqual(panel.users_list()['client'], 'client:*:!HASH')
            self.assertEqual(panel.users_list()['other'], 'other:*:safe')
            self.assertEqual((panel.USER_CONFIG_DIR / 'client').read_text(), 'max-same-clients = 10\n')
            self.assertEqual(panel.load_meta()['users']['client']['status'], 'disabled')
            self.action('enable_user')
            self.assertEqual(panel.users_list()['client'], 'client:*:HASH')

    def test_limit_update_preserves_customer_routes_and_recovers_on_failed_metadata_save(self):
        panel.PASSWD.write_text('client:*:HASH\n')
        panel.save_meta({'users': {'client': {'status': 'active', 'max_same_clients': 2}}})
        panel.USER_CONFIG_DIR.mkdir()
        limit = panel.USER_CONFIG_DIR / 'client'
        custom = b'# branch office\nroute = 192.0.2.0/24\n'
        limit.write_bytes(custom + b'max-same-clients = 2\n  max-same-clients = bad\n')
        self.action('set_limit', max_same_clients=10)
        expected = custom + b'max-same-clients = 10\n'
        self.assertEqual(limit.read_bytes(), expected)
        with patch.object(panel, 'save_meta', side_effect=OSError('disk error')), self.assertRaises(OSError):
            self.action('set_limit', max_same_clients=3)
        self.assertEqual(limit.read_bytes(), expected)
        self.assertEqual(panel.load_meta()['users']['client']['max_same_clients'], 10)

    def test_failed_password_relock_leaves_original_file_and_metadata_untouched(self):
        panel.PASSWD.write_text('client:*:!older\nother:*:safe\n')
        panel.save_meta({'users': {'client': {'status': 'disabled'}}})
        previous = panel.PASSWD.read_bytes(), panel.META.read_bytes()

        def run(args, *rest, **kwargs):
            if '-l' in args:
                raise RuntimeError('failed re-lock')
            return self.fake_run(args, *rest, **kwargs)

        with patch.object(panel, 'run', side_effect=run), self.assertRaisesRegex(RuntimeError, 'failed re-lock'):
            self.action('reset_password', password='sample')
        self.assertEqual((panel.PASSWD.read_bytes(), panel.META.read_bytes()), previous)

    def test_strict_calendar_and_day_values(self):
        with patch.object(panel.time, 'time', return_value=1000):
            for invalid in (False, True, 1.5, '2.5'):
                with self.assertRaises(ValueError):
                    panel.expiry_from_request({'days': invalid})
            self.assertEqual(panel.expiry_from_request({'days': '1'}), 87400)
            self.assertEqual(panel.expiry_from_request({'expires_at': 5050}), 5050)

    @unittest.skipUnless(os.environ.get('USERRTM_REAL_OCPASSWD') == '1', 'requires ocserv package')
    def test_real_ocpasswd_expiry_matches_native_lock_and_unlock(self):
        with patch.object(panel, 'revoke_local_sessions', return_value=set()):
            self.action('add_user', password='expiry-fixture')
            original = panel.PASSWD.read_bytes()
            native = panel.PASSWD.with_name('native')
            native.write_bytes(original)
            panel.lock_password('client', True, native)
            meta = panel.load_meta()
            meta['users']['client']['expires_at'] = 1
            panel.save_meta(meta)
            self.assertEqual(panel.expire_users(), ['client'])
            self.assertEqual(panel.PASSWD.read_bytes(), native.read_bytes())
            panel.lock_password('client', False)
            self.assertEqual(panel.PASSWD.read_bytes(), original)

    @unittest.skipUnless(os.environ.get('USERRTM_REAL_OCPASSWD') == '1', 'requires ocserv package')
    def test_real_ocpasswd_customer_lifecycle(self):
        self.assertIsNotNone(shutil.which('ocpasswd'))
        # No daemon, production credential file or service controls are used.
        with patch.object(panel, 'revoke_local_sessions', return_value=set()):
            self.action('add_user', password='test-initial-credential', max_same_clients=10)
            self.assertTrue(panel.verify_vpn_password(b'test-initial-credential', panel.users_list()['client'].rsplit(':', 1)[-1]))
            self.action('disable_user')
            self.action('reset_password', password='test-fresh-credential')
            self.assertTrue(panel.users_list()['client'].rsplit(':', 1)[-1].startswith('!'))
            self.action('enable_user')
            self.assertTrue(panel.verify_vpn_password(b'test-fresh-credential', panel.users_list()['client'].rsplit(':', 1)[-1]))
            # Simulate a duplicate credential left by an old installation.
            panel.PASSWD.write_bytes(panel.PASSWD.read_bytes() * 2)
            self.action('delete_user')
            self.assertEqual(panel.users_list(), {})
            self.action('add_user', password='test-recreated-credential')
            digest = panel.users_list()['client'].rsplit(':', 1)[-1]
            self.assertFalse(panel.verify_vpn_password(b'test-fresh-credential', digest))
            self.assertTrue(panel.verify_vpn_password(b'test-recreated-credential', digest))
            self.assertEqual(len(panel.PASSWD.read_bytes().splitlines()), 1)


class SharedDeviceLimitTests(unittest.TestCase):
    def setUp(self):
        self.contexts = ExitStack()
        self.addCleanup(self.contexts.close)
        root = Path(self.contexts.enter_context(tempfile.TemporaryDirectory()))
        self.contexts.enter_context(patch.multiple(panel, META=root / 'users.json', NODES=root / 'nodes.json',
                                         SECRET_KEY=root / 'key', PASSWD=root / 'ocpasswd',
                                         CUSTOMER_LOCK=root / 'lock'))
        panel.SECRET_KEY.write_text('fixture')
        panel.PASSWD.write_text('alice:*:$6$example$fixtureCredential\nbob:*:$6$other$fixtureCredential\n')
        panel.save_meta({'users': {'alice': {'status': 'active', 'max_same_clients': 2},
                                    'bob': {'status': 'active', 'max_same_clients': 10}}})
        self.clock = self.contexts.enter_context(patch.object(panel.time, 'time', return_value=1800000000))
        self.now = self.clock.return_value
        self.revision = panel.node_accounts()[1]
        write = panel.write_config_file
        self.contexts.enter_context(patch.object(panel, 'write_config_file',
                                       side_effect=lambda path, value, mode: write(path, value, mode, (os.getuid(), os.getgid()))))
        self.local = [{'ID': 51, 'Username': 'alice', 'State': 'connected', 'Connected at': '2027-01-15 07:56'},
                      {'ID': 52, 'Username': 'bob', 'State': 'connected', 'Connected at': '2027-01-15 07:57'}]
        self.closed = []
        self.contexts.enter_context(patch.object(panel.runpy, 'run_path',
                                       return_value={'live_sessions': lambda: self.local,
                                                     'session_key': traffic.session_key,
                                                     'disconnect_sessions': self.closed.append}))
        self.first = self.node('first')
        self.second = self.node('second')

    def node(self, name):
        return panel.locked_action({'op': 'add_node', 'name': name, 'host': name + '.example.test', 'port': 443})

    def sync(self, node):
        return panel.locked_action({'op': 'sync_node', 'key': node['key'], 'revision': self.revision})

    def report(self, node, keys, **overrides):
        reply = self.sync(node)
        report = {'usage_ticket': reply['usage_ticket'], 'session_control': True, 'sample_time': 123,
                  'available': True, 'sampled_at': self.now, 'users': {
                      'alice': {'session_keys': keys, 'sessions': len(keys)},
                      'bob': {'session_keys': [f'109:{self.now - 360}'], 'sessions': 1}}}
        report.update(overrides)
        result = panel.locked_action({'op': 'node_usage', 'key': node['key'], 'usage': report})
        self.assertTrue(result['received'])

    def test_limit_keeps_oldest_and_closes_only_newer_exact_local_and_remote_workers(self):
        self.report(self.first, [f'101:{self.now - 600}'])
        self.report(self.second, [f'102:{self.now - 420}', f'103:{self.now - 120}'])
        self.assertEqual(traffic.session_key(self.local[0]), f'51:{self.now - 240}')
        # A dashboard refresh calls expire_users without the scheduled cross-server action.
        panel.expire_users()
        self.assertEqual(self.closed, [])
        panel.locked_action({'op': 'expire'})
        self.assertEqual(self.closed, [{'alice': [f'51:{self.now - 240}']}])
        panel.locked_action({'op': 'expire'})
        self.assertEqual(len(self.closed), 1)
        self.assertEqual(self.sync(self.first)['disconnect_sessions'], {})
        self.assertEqual(self.sync(self.second)['disconnect_sessions'], {'alice': [f'103:{self.now - 120}']})
        self.assertEqual(self.sync(self.second)['disconnect_sessions'], {})

    def test_queued_action_is_canceled_when_limit_changes_or_data_ages(self):
        self.report(self.first, [f'101:{self.now - 600}'])
        self.report(self.second, [f'102:{self.now - 120}'])
        panel.locked_action({'op': 'expire'})
        registry = panel.load_nodes()
        self.assertIn('alice', registry['nodes'][self.second['id']]['pending_disconnects'])
        meta = panel.load_meta()
        meta['users']['alice']['max_same_clients'] = 3
        panel.save_meta(meta)
        self.assertEqual(self.sync(self.second)['disconnect_sessions'], {})
        meta['users']['alice']['max_same_clients'] = 2
        panel.save_meta(meta)
        self.clock.return_value += panel.SESSION_RESET_WINDOW + 1
        panel.locked_action({'op': 'expire'})
        self.assertEqual(self.closed, [])
        self.assertEqual(self.sync(self.second)['disconnect_sessions'], {})

    def test_no_enforcement_for_incomplete_stale_ambiguous_or_inflight_sessions(self):
        self.report(self.first, [f'101:{self.now - 600}'])
        for keys, overrides in [
            ([f'102:{self.now - 420}'], {'sampled_at': self.now - 100}),
            ([f'102:{self.now - 420}'], {'available': False}),
            ([f'102:{self.now - 420}'], {'session_control': False}),
            ([f'102:{self.now - 420}', 'invalid'], {}),
            ([f'102:{self.now - 420}', f'102:{self.now - 480}'], {}),
            ([f'102:{self.now - 240}'], {}),
            ([f'102:{self.now - 10}'], {}),
        ]:
            with self.subTest(keys=keys, overrides=overrides):
                self.report(self.second, keys, **overrides)
                panel.enforce_shared_limits()
                self.assertEqual(self.closed, [])
                self.assertFalse(panel.load_nodes().get('limit_check_until'))
        self.report(self.second, [f'102:{self.now - 420}'])
        registry = panel.load_nodes()
        first = registry['nodes'][self.first['id']]
        first['pending_disconnects'] = {'alice': {'keys': [f'101:{self.now - 600}'],
                                                  'sample_time': 123, 'expires': self.now + 30}}
        panel.save_nodes(registry)
        panel.enforce_shared_limits()
        self.assertEqual(self.closed, [])
        self.assertEqual(self.sync(self.first)['disconnect_sessions'], {'alice': [f'101:{self.now - 600}']})
