import hashlib
import importlib.machinery
import importlib.util
import json
import os
import tempfile
import time
import unittest
from contextlib import ExitStack
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from urllib.error import HTTPError


ROOT = Path(__file__).resolve().parents[1]


def load(name, path):
    loader = importlib.machinery.SourceFileLoader(name, str(path))
    spec = importlib.util.spec_from_loader(name, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


helper = load('node_panel_helper', ROOT / 'helper/ocserv-panel-helper')
agent = load('node_agent', ROOT / 'scripts/node-agent.py')
ACCOUNT = 'customer:*:$5$example$notAnActualPasswordHash'


class NodeTests(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(tempfile.TemporaryDirectory())
        self.root = Path(directory)
        self.now = int(time.time())
        self.enterContext(patch.multiple(
            helper, NODES=self.root / 'nodes.json', META=self.root / 'users.json',
            PASSWD=self.root / 'primary.passwd', CUSTOMER_LOCK=self.root / 'panel.lock',
        ))
        write_config = helper.write_config_file
        self.enterContext(patch.object(helper, 'write_config_file', side_effect=lambda path, data, mode:
                                       write_config(path, data, mode, (os.getuid(), os.getgid()))))
        helper.PASSWD.write_text(
            f'{ACCOUNT}\nlegacy:*:$6$old$keptWithoutMetadata\nsuspended:*:!$6$hash$lockedByOcpasswd\n'
        )
        helper.META.write_text(json.dumps({'users': {
            'customer': {'status': 'active', 'max_same_clients': 2, 'expires_at': self.now + 900,
                         'setup_password': 'encrypted-password', 'profile_token': 'private-profile', 'web_login_codes': ['otp']},
        }}))
        runtime = self.root / 'runtime'
        self.enterContext(patch.multiple(
            agent, CONFIG=self.root / 'node.json', RUNTIME=runtime, PASSWD=runtime / 'ocpasswd',
            SNAPSHOT=runtime / 'snapshot.json', LIMITS=runtime / 'limits', REVOCATIONS=runtime / 'revocations.json',
        ))
        self.vpn_health = {'vpn_ready': True, 'certificate_expires': self.now + 3600}

    def register(self, name, host, port=443):
        return self.panel('add_node', name=name, host=host, port=port)

    def panel(self, operation, **params):
        return helper.locked_action({'op': operation, **params})

    def node_sync(self, key, **report):
        return self.panel('sync_node', key=key, **report)

    def test_two_nodes_sync_and_fail_over_without_changing_customer_links(self):
        first = self.register('Primary node', 'one.example.test')
        second = self.register('Standby node', 'two.example.test', 9443)
        with self.assertRaisesRegex(ValueError, 'Wait for the node certificate'):
            self.panel('route_nodes', active=first['id'], standby=second['id'])

        data = self.node_sync(first['key'])
        self.assertEqual(set(data['accounts']), {'customer', 'legacy'})
        self.assertEqual(data['accounts']['customer'], [ACCOUNT, self.now + 900, 2])
        self.assertNotIn('private-profile', repr(data))
        self.assertNotIn('encrypted-password', repr(data))
        for node in (first, second):
            report = self.node_sync(node['key'], revision=data['revision'], **self.vpn_health)
            self.assertIsNone(report['accounts'])
        self.assertNotIn('token_digest', repr(self.panel('nodes')))
        self.assertNotIn(first['key'], helper.NODES.read_text())
        self.assertEqual(helper.NODES.stat().st_mode & 0o777, 0o600)

        network = {'primary_host': 'local.example.test', 'primary_port': 443, 'backup_host': '',
                   'backup_port': 443, 'active_endpoint': 'primary', 'subscription_base_url': 'https://panel.example.test'}
        self.panel('route_nodes', active=first['id'], standby=second['id'])
        with patch.object(helper, 'network_settings', return_value=network):
            before = helper.profile_details()
            self.assertEqual([node['host'] for node in before['endpoints']], ['one.example.test', 'two.example.test'])
            self.panel('route_nodes', active=second['id'], standby='')
            after = helper.profile_details()
            self.assertEqual(after['network']['subscription_base_url'], before['network']['subscription_base_url'])
            self.assertEqual(after['endpoints'][0]['host'], 'two.example.test')
            self.assertEqual(after['endpoints'][0]['port'], 9443)
        self.assertTrue(self.panel('remove_node', id=first['id'])['removed'])
        self.assertIsNone(self.node_sync(first['key']))
        with self.assertRaisesRegex(ValueError, 'before removing'):
            self.panel('remove_node', id=second['id'])

    def test_agent_enforces_expiry_disable_and_authorization_loss(self):
        node = self.register('Remote', 'node.example.test')
        agent.write_json(agent.CONFIG, {'panel': 'https://panel.example.test', 'key': node['key'],
                                        'host': 'node.example.test', 'port': 443})
        agent.prepare_runtime()
        calls = []
        online = {'customer'}

        def command(*args, **kwargs):
            calls.append(args)
            if args[:3] == ('occtl', '--json', 'show'):
                return SimpleNamespace(stdout=json.dumps([{'Username': user} for user in online]))
            if args[:4] == ('occtl', '--', 'disconnect', 'user'):
                online.discard(args[-1])
            return SimpleNamespace(returncode=0)

        def poll(config, payload):
            reply = self.node_sync(config['key'], **payload)
            if reply is None:
                raise HTTPError('https://panel.example.test', 401, 'Revoked', {}, None)
            return reply

        with ExitStack() as stack:
            stack.enter_context(patch.object(agent, 'command', command))
            stack.enter_context(patch.object(agent, 'local_health', return_value=self.vpn_health))
            stack.enter_context(patch.object(agent, 'fetch', side_effect=poll))
            agent.synchronize()
            agent.synchronize()
            self.assertEqual(self.panel('nodes')['nodes'][0]['status'], 'ready')
            self.assertIn(ACCOUNT, agent.PASSWD.read_text())
            self.assertEqual((agent.LIMITS / 'customer').read_text(), 'max-same-clients = 2\n')
            self.assertEqual(agent.PASSWD.stat().st_mode & 0o777, 0o600)
            with patch.object(agent.time, 'time', return_value=self.now + 1000):
                agent.synchronize()
            self.assertNotIn(ACCOUNT, agent.PASSWD.read_text())
            self.assertIn(('occtl', '--', 'disconnect', 'user', 'customer'), calls)
            metadata = helper.load_meta()
            metadata['users']['customer']['status'] = 'disabled'
            helper.META.write_text(json.dumps(metadata))
            agent.synchronize()
            self.assertNotIn('customer', agent.PASSWD.read_text())
            self.panel('remove_node', id=node['id'])
            with self.assertRaises(HTTPError):
                agent.synchronize()
            self.assertEqual(agent.PASSWD.read_text(), '')
            self.assertFalse(agent.SNAPSHOT.exists())

    def test_agent_clears_old_accounts_after_an_unreachable_panel_outlives_lease(self):
        agent.write_json(agent.CONFIG, {'host': 'node.example.test', 'port': 443})
        agent.prepare_runtime()
        agent.PASSWD.write_text(ACCOUNT + '\n')
        agent.write_json(agent.SNAPSHOT, {'deadline': 100, 'accounts': {'customer': [ACCOUNT, 0, 1]}})
        inactive = SimpleNamespace(returncode=3)
        with patch.object(agent, 'boot_seconds', return_value=101), \
                patch.object(agent, 'local_health', return_value={}), \
                patch.object(agent, 'command', return_value=inactive), \
                patch.object(agent, 'fetch', side_effect=OSError('panel down')):
            with self.assertRaisesRegex(OSError, 'panel down'):
                agent.synchronize()
        self.assertEqual(agent.PASSWD.read_text(), '')
        self.assertFalse(agent.SNAPSHOT.exists())

    def test_invalid_snapshot_never_writes_a_password_file(self):
        records = {'customer': ['customer:*:anything\nother:*:injectedHash', 0, 1]}
        revision = hashlib.sha256(json.dumps(records, sort_keys=True).encode()).hexdigest()
        with self.assertRaisesRegex(ValueError, 'Invalid VPN account credentials'):
            agent.validate_accounts(records, revision)
        with self.assertRaisesRegex(ValueError, 'revision does not match'):
            agent.validate_accounts({'customer': [ACCOUNT, 0, 1]}, revision)


if __name__ == '__main__':
    unittest.main()
