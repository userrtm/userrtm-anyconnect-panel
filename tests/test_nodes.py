import hashlib
import importlib.machinery
import importlib.util
import json
import os
import tempfile
import time
import unittest
from contextlib import ExitStack
from contextlib import ExitStack
from io import BytesIO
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
tunnel_agent = load('tunnel_agent', ROOT / 'scripts/tunnel-agent.py')
tunnel_hub = load('tunnel_hub', ROOT / 'scripts/tunnel-hub.py')
ACCOUNT = 'customer:*:$5$example$notAnActualPasswordHash'


class NodeTests(unittest.TestCase):
    def setUp(self):
        self.contexts = ExitStack()
        self.addCleanup(self.contexts.close)
        directory = self.contexts.enter_context(tempfile.TemporaryDirectory())
        self.root = Path(directory)
        self.now = int(time.time())
        self.contexts.enter_context(patch.multiple(
            helper, NODES=self.root / 'nodes.json', META=self.root / 'users.json',
            PASSWD=self.root / 'primary.passwd', CUSTOMER_LOCK=self.root / 'panel.lock',
            SECRET_KEY=self.root / 'secret_key', TUNNEL=self.root / 'tunnel.json',
            HUB_CONFIG=self.root / 'hub.json',
            ACME_EMAIL_FILE=self.root / 'acme-email',
        ))
        helper.SECRET_KEY.write_text('fixture-panel-key')
        write_config = helper.write_config_file
        self.contexts.enter_context(patch.object(helper, 'write_config_file', side_effect=lambda path, data, mode:
                                       write_config(path, data, mode, (os.getuid(), os.getgid()))))
        helper.PASSWD.write_text(
            f'{ACCOUNT}\nlegacy:*:$6$old$keptWithoutMetadata\nsuspended:*:!$6$hash$lockedByOcpasswd\n'
        )
        helper.META.write_text(json.dumps({'users': {
            'customer': {'status': 'active', 'max_same_clients': 2, 'expires_at': self.now + 900,
                         'setup_password': 'encrypted-password', 'profile_token': 'private-profile', 'web_login_codes': ['otp']},
        }}))
        runtime = self.root / 'runtime'
        self.contexts.enter_context(patch.multiple(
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

    def test_session_reset_only_reaches_node_reporting_that_customer_session(self):
        first = self.register('First node', 'first.example.test')
        second = self.register('Second node', 'second.example.test')
        report = {'available': True, 'session_control': True, 'sample_time': 10,
                  'users': {'customer': {'sessions': 1, 'session_keys': ['321:1000']},
                            'legacy': {'sessions': 1, 'session_keys': ['322:1000']}}}
        self.panel('node_usage', key=first['key'], usage=report)
        self.panel('node_usage', key=second['key'], usage={**report, 'users': {'legacy': report['users']['legacy']}})
        with patch.object(helper.runpy, 'run_path', return_value={'disconnect_sessions': lambda users: 0}):
            result = self.panel('disconnect_user_sessions', username='customer')
        self.assertEqual(result, {'disconnected': 0, 'queued': 1, 'unavailable': 0})
        self.assertEqual(self.node_sync(first['key'])['disconnect_sessions'], {'customer': ['321:1000']})
        self.assertEqual(self.node_sync(second['key'])['disconnect_sessions'], {})
        self.assertEqual(self.node_sync(first['key'])['accounts']['customer'][2], 2)
        self.panel('node_usage', key=first['key'], usage={**report, 'sample_time': 11, 'users': {}})
        self.assertEqual(self.node_sync(first['key'])['disconnect_sessions'], {})

    def test_node_update_goes_only_to_the_selected_node_and_tracks_its_installed_version(self):
        selected = self.register('Primary', 'primary.example.test')
        other = self.register('Backup', 'backup.example.test')
        current, target = '1.7.4', '1.7.5'
        self.node_sync(selected['key'])
        with self.assertRaisesRegex(ValueError, 'once'):
            self.panel('queue_node_update', id=selected['id'], version=target)
        self.node_sync(selected['key'], version=current)
        with self.assertRaisesRegex(ValueError, 'No newer'):
            self.panel('queue_node_update', id=selected['id'], version=current)
        queued = self.panel('queue_node_update', id=selected['id'], version=target)
        job = self.node_sync(selected['key'], version=current)['node_update']
        self.assertEqual(queued, {'phase': 'queued', 'version': target})
        self.assertIsNone(self.node_sync(other['key'], version=current)['node_update'])
        self.assertEqual(self.panel('queue_node_update', id=selected['id'], version=target), queued)
        reply = self.node_sync(selected['key'], version=current, update_status={'id': job['id'], 'phase': 'running'})
        self.assertEqual(reply['node_update'], job)
        self.assertEqual(self.panel('nodes')['nodes'][0]['update']['phase'], 'running')
        reply = self.node_sync(selected['key'], version=target, revision=reply['revision'], **self.vpn_health,
                               update_status={'id': job['id'], 'phase': 'installed'})
        self.assertIsNone(reply['node_update'])
        self.assertEqual(self.panel('nodes')['nodes'][0]['update'], {'phase': 'installed', 'version': target})

    def test_activation_waits_for_matching_job_certificate_vpn_and_accounts_without_redispatch(self):
        selected = self.register('Primary', 'primary.example.test')
        key = selected['key']
        revision = self.node_sync(key, version='1.7.4')['revision']
        self.panel('queue_node_update', id=selected['id'], version='1.7.5')
        job = self.node_sync(key, version='1.7.4')['node_update']
        healthy = {**self.vpn_health, 'version': job['version'], 'revision': revision,
                   'update_status': {'id': job['id'], 'phase': 'installed'}}
        for change in ({'update_status': {'id': 'old', 'phase': 'failed'}},
                       {'update_status': {'id': 'old', 'phase': 'installed'}},
                       {'update_status': {'id': job['id'], 'phase': 'running'}},
                       {'certificate_expires': self.now - 5}, {'vpn_ready': False}, {'revision': 'stale'}):
            with self.subTest(change=change):
                reply = self.node_sync(key, **{**healthy, **change})
                self.assertIsNone(reply['node_update'])
                self.assertEqual(self.panel('nodes')['nodes'][0]['update']['phase'], 'verifying')
        with patch.object(helper.time, 'time', return_value=self.now + helper.NODE_UPDATE_TIMEOUT + 10):
            self.node_sync(key, **{**healthy, 'vpn_ready': False})
            self.assertEqual(self.panel('nodes')['nodes'][0]['update']['phase'], 'expired')
            self.node_sync(key, **healthy)
            self.assertEqual(self.panel('nodes')['nodes'][0]['update']['phase'], 'installed')

    def test_update_failure_wins_even_with_target_version_and_is_not_retried(self):
        selected = self.register('Primary', 'primary.example.test')
        key = selected['key']
        revision = self.node_sync(key, version='1.7.4')['revision']
        self.panel('queue_node_update', id=selected['id'], version='1.7.5')
        job = self.node_sync(key, version='1.7.4')['node_update']
        for phase in ('failed', 'installed'):
            reply = self.node_sync(key, version=job['version'], revision=revision, **self.vpn_health,
                                   update_status={'id': job['id'], 'phase': phase})
            self.assertIsNone(reply['node_update'])
            self.assertEqual(self.panel('nodes')['nodes'][0]['update']['phase'], 'failed')

    def test_agent_starts_only_the_fixed_update_service_and_does_not_repeat_a_failed_job(self):
        job = {'id': 'a' * 24, 'version': '1.7.5'}
        report = {'version': '1.7.4', 'update_status': {}}
        with patch.object(agent, 'command') as command:
            agent.accept_update({'id': 'shell command', 'version': '1.7.5'}, report)
            agent.accept_update({'id': job['id'], 'version': '1.7.3'}, report)
            command.assert_not_called()
            agent.accept_update(job, report)
            self.assertEqual(agent.read_json(agent.CONFIG.parent / 'update-request.json', {}), job)
            command.assert_called_once_with('systemctl', 'start', '--no-block', 'userrtm-node-update.service', timeout=5)
            agent.accept_update(job, {**report, 'update_status': {'id': job['id'], 'phase': 'failed'}})
            self.assertEqual(command.call_count, 1)

    def test_gateway_preserves_the_advertised_route_until_verified_and_switches_exit(self):
        target = self.register('Secondary', 'secondary.example.test')
        reply = self.node_sync(target['key'], **self.vpn_health)
        self.node_sync(target['key'], revision=reply['revision'], **self.vpn_health)
        key = self.panel('tunnel_enroll', domain='relay.example.test')['key']
        self.assertNotIn(key, repr(self.panel('tunnel_status')))
        self.assertIsNone(self.panel('tunnel_sync', key='z' * 43))
        self.panel('tunnel_sync', key=key)
        direct = {'primary_host': 'primary.example.test', 'primary_port': 443, 'backup_host': '',
                  'backup_port': 443, 'active_endpoint': 'primary'}
        with patch.object(helper, 'get_settings', return_value={'port': 443}), \
                patch.object(helper, 'public_endpoint_checks', return_value={'endpoint_dns': True, 'endpoint_tcp': False}) as probe:
            saved = self.panel('tunnel_route', target='local', address='10.77.0.2')
            local = saved['desired']
            self.assertEqual(saved['status']['phase'], 'queued')
            self.assertEqual(self.panel('tunnel_sync', key=key)['desired'], local)
            self.assertEqual(self.panel('tunnel_status')['phase'], 'gateway')
            self.panel('tunnel_sync', key=key, applied=local['id'])
            self.assertEqual(self.panel('tunnel_status')['error'], 'public_tcp')
            self.assertEqual(self.panel('tunnel_status')['phase'], 'failed')
            self.assertEqual(helper.profile_endpoints(direct)[0]['host'], 'primary.example.test')
            retry = self.panel('tunnel_route', target='local', address='10.77.0.2')['desired']
            self.assertNotEqual(retry['id'], local['id'])
            local = retry
            probe.return_value = {'endpoint_tls': True}
            self.panel('tunnel_sync', key=key, applied=local['id'])
            self.assertEqual(self.panel('tunnel_status')['phase'], 'complete')
            self.assertEqual(helper.profile_endpoints(direct)[0]['host'], 'relay.example.test')
            with self.assertRaises(ValueError):
                self.panel('tunnel_route', target=target['id'], address='10.77.0.2')
            pending = self.panel('tunnel_route', target=target['id'], address='10.77.0.3')['desired']
            self.panel('tunnel_sync', key=key, attempt=pending['id'], error='tls', applied=local['id'])
            self.assertEqual(self.panel('tunnel_status')['applied']['target'], 'local')
            self.panel('tunnel_sync', key=key, applied=pending['id'])
            self.assertEqual(self.panel('tunnel_status')['applied']['target'], target['id'])
            self.assertEqual(helper.profile_endpoints(direct)[0]['host'], 'relay.example.test')
            off = self.panel('tunnel_route', target='')['desired']
            self.panel('tunnel_sync', key=key, applied=off['id'])
            self.assertEqual(helper.profile_endpoints(direct)[0]['host'], 'primary.example.test')

    def test_delayed_tunnel_result_can_be_retried_without_changing_the_active_profile(self):
        key = self.panel('tunnel_enroll', domain='relay.example.test')['key']
        self.panel('tunnel_sync', key=key)
        with patch.object(helper, 'get_settings', return_value={'port': 443}):
            first = self.panel('tunnel_route', target='local', address='10.77.0.2')['desired']
            self.panel('tunnel_sync', key=key)
            with patch.object(helper.time, 'time', return_value=self.now + helper.TUNNEL_TIMEOUT + 1):
                self.assertEqual(self.panel('tunnel_status')['phase'], 'unconfirmed')
                retry = self.panel('tunnel_route', target='local', address='10.77.0.2')['desired']
            self.assertNotEqual(first['id'], retry['id'])
            self.panel('tunnel_sync', key=key, applied=first['id'])
            self.assertIsNone(self.panel('tunnel_status')['applied'])

    def test_gateway_removal_waits_for_forwarding_to_stop_and_revokes_enrollment(self):
        key = self.panel('tunnel_enroll', domain='relay.example.test')['key']
        self.panel('tunnel_sync', key=key)
        with patch.object(helper, 'get_settings', return_value={'port': 443}), \
                patch.object(helper, 'public_endpoint_checks', return_value={'endpoint_tls': True}):
            route = self.panel('tunnel_route', target='local', address='10.77.0.2')['desired']
            self.panel('tunnel_sync', key=key, applied=route['id'])
        removal = self.panel('tunnel_remove')['status']
        self.assertTrue(removal['removing'])
        self.assertEqual(removal['applied'], route)
        off = self.panel('tunnel_sync', key=key, applied=route['id'])['desired']
        self.assertEqual(off['target'], '')
        self.assertEqual(self.panel('tunnel_remove')['status']['desired'], off)
        with self.assertRaisesRegex(ValueError, 'confirm removal'):
            self.panel('tunnel_route', target='local', address='10.77.0.2')
        self.assertEqual(self.panel('tunnel_sync', key=key, applied=off['id']), {'desired': None})
        self.assertIsNone(self.panel('tunnel_status')['domain'])
        self.assertIsNone(self.panel('tunnel_sync', key=key, applied=off['id']))
        next_key = self.panel('tunnel_enroll', domain='relay.example.test')['key']
        self.assertNotEqual(key, next_key)
        self.assertIsNone(self.panel('tunnel_remove')['status']['domain'])

    def test_second_gateway_can_connect_while_legacy_removal_is_pending(self):
        first, second = 'first-relay.example.test', 'second-relay.example.test'
        old_key = self.panel('tunnel_enroll', domain=first)['key']
        self.panel('tunnel_sync', key=old_key)
        with patch.object(helper, 'get_settings', return_value={'port': 443}), \
                patch.object(helper, 'public_endpoint_checks', return_value={'endpoint_tls': True}):
            old = self.panel('tunnel_route', gateway=first, target='local', address='10.77.0.2')['desired']
            self.panel('tunnel_sync', key=old_key, applied=old['id'])
        helper.TUNNEL.write_text(json.dumps(helper.load_tunnels()['gateways'][first]))
        self.assertTrue(self.panel('tunnel_remove', gateway=first)['status']['removing'])
        self.assertTrue(self.panel('tunnel_status', gateway=first)['can_force_remove'])
        new_key = self.panel('tunnel_enroll', domain=second)['key']
        self.assertNotEqual(new_key, old_key)
        self.assertIsNone(self.panel('tunnel_sync', key=new_key)['desired'])
        self.assertEqual(self.panel('tunnel_sync', key=old_key)['desired']['target'], '')
        self.assertEqual(self.panel('tunnel_key', gateway=second)['key'], new_key)
        self.assertNotIn(new_key, repr(self.panel('tunnel_status', gateway=second)))
        with self.assertRaisesRegex(ValueError, 'separate exit'):
            self.panel('tunnel_route', gateway=second, target='local', address='10.77.0.2')

        node = self.register('Second exit', 'second-exit.example.test')
        sync = self.node_sync(node['key'], **self.vpn_health)
        self.node_sync(node['key'], revision=sync['revision'], **self.vpn_health)
        second_route = self.panel('tunnel_route', gateway=second, target=node['id'], address='10.77.0.2')['desired']
        with patch.object(helper, 'public_endpoint_checks', return_value={'endpoint_tls': True}):
            self.panel('tunnel_sync', key=old_key, applied=second_route['id'])
            self.assertIsNone(self.panel('tunnel_status', gateway=second)['applied'])
            self.panel('tunnel_sync', key=new_key, applied=second_route['id'])
        self.assertIsNone(self.panel('tunnel_remove', gateway=first, force=True)['status']['domain'])
        self.assertIsNone(self.panel('tunnel_sync', key=old_key))
        status = self.panel('tunnel_status', gateway=second)
        self.assertEqual(status['gateways'], [{'domain': second, 'removing': False}])
        self.assertEqual(status['applied'], second_route)
        self.panel('route_nodes', active=f'tunnel:{second}', standby='')
        network = {'primary_host': 'primary.example.test', 'primary_port': 443, 'backup_host': '',
                   'backup_port': 443, 'active_endpoint': 'primary'}
        self.assertEqual(helper.profile_endpoints(network)[0]['host'], second)

    def test_gateway_configures_a_supplied_exit_public_key_before_checking_tls(self):
        key = self.panel('tunnel_enroll', domain='relay.example.test')['key']
        self.panel('tunnel_sync', key=key)
        route_form = {'target': 'local', 'address': '10.77.0.2', 'public_key': 'A' * 43 + '='}
        with patch.object(helper, 'get_settings', return_value={'port': 443}):
            with self.assertRaisesRegex(ValueError, 'Update the gateway'):
                self.panel('tunnel_route', **route_form)
            self.panel('tunnel_sync', key=key, peer_config=True)
            with self.assertRaisesRegex(ValueError, 'WireGuard public key'):
                self.panel('tunnel_route', **{**route_form, 'public_key': 'invalid'})
            command = self.panel('tunnel_route', **route_form)['desired']
            self.assertIsNone(self.panel('tunnel_sync', key=key)['desired'])
            self.assertEqual(self.panel('tunnel_sync', key=key, peer_config=True)['desired'], command)
        route = tunnel_agent.checked_route(command)
        with patch.object(tunnel_agent, 'wireguard_peer', return_value=None), \
                patch.object(tunnel_agent, 'add_peer') as add_peer, \
                patch.object(tunnel_agent, 'verify_route', return_value='tls') as verify:
            self.assertEqual(tunnel_agent.activate(route)['error'], 'tls')
            add_peer.assert_called_once_with(route_form['address'], route_form['public_key'])
            verify.assert_called_once_with(route)
            add_peer.side_effect = ValueError('conflicting assignment')
            verify.reset_mock()
            self.assertEqual(tunnel_agent.activate(route)['error'], 'peer_config')
            verify.assert_not_called()

    def test_automatic_gateways_share_the_main_exit_and_swap_verified_profiles(self):
        first, second = 'ingress-one.example.test', 'ingress-two.example.test'
        hub = {'endpoint': 'exit.example.test:51821', 'public_key': 'C' * 43 + '=',
               'tcp_port': 443, 'udp_port': 4443}
        helper.HUB_CONFIG.write_text(json.dumps(hub))
        old = self.panel('tunnel_enroll', domain=first, automatic=True, public_ip='8.8.8.8')['key']
        new = self.panel('tunnel_enroll', domain=second, automatic=True, public_ip='1.1.1.1')['key']
        public1, public2 = 'A' * 43 + '=', 'B' * 43 + '='
        one = self.panel('tunnel_sync', key=old, wireguard_key=public1, forwarding_ready=True)['hub']
        two = self.panel('tunnel_sync', key=new, wireguard_key=public2, forwarding_ready=True)['hub']
        self.assertEqual((one['address'], two['address']), ('10.78.0.2', '10.78.0.3'))
        with self.assertRaisesRegex(ValueError, 'different WireGuard key'):
            self.panel('tunnel_sync', key=old, wireguard_key=public2)
        self.assertEqual(self.panel('tunnel_status', gateway=first)['phase'], 'certificate')
        with self.assertRaisesRegex(ValueError, 'Verify the VPN tunnel'):
            self.panel('route_nodes', active=f'tunnel:{first}', standby='')

        states = helper.load_tunnels()['gateways']
        self.assertEqual(tunnel_hub.peers(helper.load_tunnels()), {public1: one['address'], public2: two['address']})
        tunnel_hub.update_results(helper.__dict__, {domain: (state['desired'], None) for domain, state in states.items()})
        network = {'primary_host': 'exit.example.test', 'primary_port': 443, 'backup_host': '',
                   'backup_port': 443, 'active_endpoint': 'primary'}
        self.panel('route_nodes', active=f'tunnel:{first}', standby=f'tunnel:{second}')
        self.assertEqual([x['host'] for x in helper.profile_endpoints(network)], [first, second, 'exit.example.test'])
        self.panel('route_nodes', active=f'tunnel:{second}', standby=f'tunnel:{first}')
        self.assertEqual([x['host'] for x in helper.profile_endpoints(network)], [second, first, 'exit.example.test'])
        with patch.object(helper, 'run') as command:
            self.panel('tunnel_remove', gateway=first, force=True)
            command.assert_called_once_with(['wg', 'set', 'userrtm-hub', 'peer', public1, 'remove'], timeout=3)
        self.assertIsNone(self.panel('tunnel_sync', key=old, wireguard_key=public1))
        self.assertEqual([x['host'] for x in helper.profile_endpoints(network)], [second, 'exit.example.test'])
        self.assertNotEqual(self.panel('tunnel_enroll', domain=first, automatic=True, public_ip='8.8.8.8')['key'], old)

    def test_domain_change_checks_dns_and_public_tls_before_switching_profiles(self):
        original, candidate = 'old.example.test', 'new.example.test'
        helper.HUB_CONFIG.write_text(json.dumps({'endpoint': 'exit.example.test:51821',
            'public_key': 'C' * 43 + '=', 'tcp_port': 443, 'udp_port': 443}))
        key = self.panel('tunnel_enroll', domain=original, automatic=True, public_ip='8.8.8.8')['key']
        peer = 'B' * 43 + '='
        before = self.panel('tunnel_sync', key=key, wireguard_key=peer, forwarding_ready=True)['hub']
        self.contexts.enter_context(patch.multiple(tunnel_hub, LOCK=self.root / 'hub.lock', RETRIES=self.root / 'retry'))
        self.contexts.enter_context(patch.object(tunnel_hub, 'vpn_ports', return_value=(443, 443)))
        self.contexts.enter_context(patch.object(tunnel_hub, 'reconcile_firewall'))
        self.contexts.enter_context(patch.object(tunnel_hub, 'reconcile_peers'))
        self.contexts.enter_context(patch.object(tunnel_hub, 'valid_cert', return_value=True))
        dns = self.contexts.enter_context(patch.object(tunnel_hub, 'dns_matches', return_value=True))
        vhosts = self.contexts.enter_context(patch.object(tunnel_hub, 'reconcile_vhosts'))
        checks = self.contexts.enter_context(patch.object(helper, 'public_endpoint_checks', return_value={'endpoint_tls': True}))
        def sync():
            tunnel_hub.synchronize_hub(helper.__dict__)
            return self.panel('tunnel_status', gateway=original)
        first = sync()['applied']
        self.panel('route_nodes', active='tunnel:' + original, standby='')
        def published():
            return self.panel('nodes')['tunnels'][self.panel('nodes')['active']]['host']
        def change(host, revision):
            return self.panel('tunnel_domain', gateway=original, domain=host, expected=revision)['status']
        with self.assertRaises(ValueError):
            change('127.0.0.1', first['id'])
        pending = change(candidate, first['id'])['desired']
        with self.assertRaisesRegex(ValueError, 'already registered'):
            self.panel('tunnel_enroll', domain=candidate)
        with self.assertRaisesRegex(ValueError, 'Refresh'):
            change(original, first['id'])
        dns.return_value = False
        self.assertEqual(sync()['error'], 'dns')
        self.assertEqual(vhosts.call_args.args[1], {original})
        self.assertEqual(published(), original)
        dns.return_value = True
        checks.return_value = {'endpoint_tls': False}
        self.assertEqual(sync()['error'], 'public_tls')
        self.assertEqual(vhosts.call_args.args[1], {original, candidate})
        self.assertEqual(published(), original)
        change(original, pending['id'])
        tunnel_hub.update_results(helper.__dict__, {original: (pending, None)})
        self.assertEqual(published(), original)
        change(candidate, first['id'])
        checks.return_value = {'endpoint_tls': True}
        result = sync()
        self.assertEqual(result['phase'], 'complete')
        self.assertEqual(result['gateways'][0]['published'], candidate)
        self.assertEqual(published(), candidate)
        # Selection IDs remain stable. Diagnostics must use the actual published hostname.
        selected = 'tunnel:' + original
        config = self.root / 'ocserv.conf'
        config.write_text('[vhost:' + candidate + ']\nmtu = 1320\n')
        traffic = {'recovery_checks': lambda body: {'checked_mtu': 'mtu = 1320' in body},
                   'live_sessions': lambda timeout: [{'vhost': candidate, 'State': 'connected'},
                                              {'vhost': original, 'State': 'connected'}],
                   'dtls_session': lambda session: True}
        with patch.object(helper, 'CONFIG', config), patch.object(helper, 'vpn_service_checks', return_value={}), \
                patch.object(helper, 'diagnostic_targets', return_value={selected: {'host': candidate, 'port': 443}}), \
                patch.object(helper, 'gateway_endpoint_checks', return_value={'endpoint_tls': True}) as endpoint, \
                patch.object(helper, 'run', return_value=SimpleNamespace(returncode=1)), \
                patch.object(helper.runpy, 'run_path', return_value=traffic), \
                patch.object(helper, 'check_whatsapp_media', return_value={}) as media:
            diagnosis = helper.diagnose_target(selected)
            endpoint.assert_called_once_with(candidate, helper.load_tunnels()['gateways'][original])
            media.assert_called_once_with(config.read_text(), candidate)
            self.assertTrue(diagnosis['checked_mtu'])
            self.assertEqual(diagnosis['sessions_dtls'], 1)
        self.assertEqual(self.panel('tunnel_sync', key=key, wireguard_key=peer, forwarding_ready=True)['hub'], before)
        self.assertEqual(tunnel_hub.peers(helper.load_tunnels()), {peer: before['address']})

    def test_automatic_ingress_only_forwards_vpn_and_http_challenge_ports(self):
        settings = {'address': '10.78.0.2', 'endpoint': 'exit.example.test:51821',
                    'public_key': 'C' * 43 + '=', 'tcp_port': 443, 'udp_port': 4443}
        config = tunnel_agent.gateway_wireguard('A' * 43 + '=', settings)
        self.assertIn('AllowedIPs = 10.78.0.1/32', config)
        rules = tunnel_agent.hub_rules('eth0', settings)
        self.assertIn('tcp dport 80 dnat to 10.78.0.1:18080', rules)
        self.assertIn('tcp dport 443 dnat to 10.78.0.1:443', rules)
        self.assertIn('udp dport 443 dnat to 10.78.0.1:4443', rules)
        self.assertNotIn('dport 8443', rules)
        self.assertIn('iifname "userrtm-hub" drop', tunnel_hub.access_rules(443, 4443))

    def test_gateway_traffic_only_exposes_recent_samples_from_selected_gateway(self):
        domain = 'relay.example.test'
        sample = dict(wg_handshake_at=self.now - 14, tcp_rx=100, tcp_tx=0, udp_rx=5)
        registry = {'gateways': {domain: {'hub_address': '10.78.0.2', 'diagnostic_at': self.now,
                                          'diagnostic_checks': {**sample, 'speed_ready': True}}}}
        with patch.object(helper, 'load_tunnels', return_value=registry):
            result = self.panel('tunnel_traffic_sample', gateway=domain)
            self.assertEqual(result, {'sample_at': self.now, **sample})
            with self.assertRaises(ValueError):
                self.panel('tunnel_traffic_sample', gateway='other.example.test')
            registry['gateways'][domain]['diagnostic_at'] -= 70
            self.assertEqual(self.panel('tunnel_traffic_sample', gateway=domain), {'sample_at': None})

    def test_gateway_speed_job_is_single_use_and_bound_to_registered_gateway(self):
        helper.HUB_CONFIG.write_text(json.dumps({'endpoint': 'exit.example.test:51821',
                                                 'public_key': 'C' * 43 + '=',
                                                 'tcp_port': 443, 'udp_port': 443}))
        domain, other = 'relay.example.test', 'backup.example.test'
        keys = {}
        for index, name in enumerate((domain, other), 1):
            token = self.panel('tunnel_enroll', domain=name, automatic=True, public_ip=f'8.8.8.{index}')['key']
            public = chr(64 + index) * 43 + '='
            keys[name] = (token, public)
            self.panel('tunnel_sync', key=token, wireguard_key=public, forwarding_ready=True,
                       checks={'speed_ready': True, 'wg_mtu': 1420})

        with patch.object(helper.shutil, 'which', return_value='/usr/bin/iperf3'), \
                patch.object(helper, 'run', return_value=SimpleNamespace(returncode=0)) as system:
            job = self.panel('tunnel_speed_start', gateway=domain)
            self.assertEqual(job['phase'], 'queued')
            self.assertEqual(system.call_args.args[0][-2:], [domain, job['id']])
            with self.assertRaisesRegex(ValueError, 'already running'):
                self.panel('tunnel_speed_start', gateway=other)

        registry = helper.load_tunnels()
        registry['gateways'][domain]['speed_test']['phase'] = 'running'
        helper.save_tunnels(registry)
        measurements = {kind: {'mbps': 32.5} for kind in ('tcp_up', 'tcp_down', 'udp_up', 'udp_down')}
        measurements['loaded_ping'] = {'latency_ms': float('nan'), 'loss_pct': 0}
        report = {'id': job['id'], 'results': measurements}
        response = self.panel('tunnel_sync', key=keys[other][0], wireguard_key=keys[other][1],
                              speed_result=report)
        self.assertNotIn('speed_job', response)
        self.assertEqual(self.panel('tunnel_speed_status', gateway=domain)['phase'], 'running')
        self.panel('tunnel_sync', key=keys[domain][0], wireguard_key=keys[domain][1], speed_result=report)
        finished = self.panel('tunnel_speed_status', gateway=domain)
        self.assertEqual(finished['phase'], 'complete')
        self.assertEqual(finished['finished_at'], finished['last_success_at'])
        self.assertEqual(finished['results']['loaded_ping'], {'loss_pct': 0})

    def test_hub_sync_keeps_live_speed_leases_and_checks_private_diagnostics_rules(self):
        rendered = tunnel_hub.access_rules(443, 443)
        for rule in ('ip saddr @registered_peers ip daddr 10.78.0.1 icmp type echo-request',
                     'ip saddr @registered_peers ip saddr @speed_peer ip daddr 10.78.0.1 tcp dport 5202 accept',
                     'ip saddr @registered_peers ip saddr @speed_peer ip daddr 10.78.0.1 udp dport 5202 accept'):
            self.assertIn(rule, rendered)
        with patch.object(tunnel_hub, 'FIREWALL_LOCK', self.root / 'firewall.lock'), \
                patch.object(tunnel_hub, 'command', return_value=SimpleNamespace(returncode=0, stdout=rendered)) as nft:
            tunnel_hub.reconcile_firewall(443, 443, ['10.78.0.2'])
            for attempt in nft.call_args_list[1:]:
                rules = attempt.kwargs['data']
                self.assertIn('registered_peers', rules)
                self.assertNotIn('delete table', rules)
                self.assertNotIn('speed_peer', rules)
            tunnel_hub.speed_lease('10.78.0.2', open_port=True)
            self.assertIn('speed_peer { 10.78.0.2 timeout 85s }', nft.call_args.kwargs['data'])

    def test_ingress_mss_and_counters_are_scoped_to_the_vpn(self):
        settings = {'address': '10.78.0.2', 'tcp_port': 443, 'udp_port': 443}
        rules = tunnel_agent.hub_rules('eth0', settings, mtu=1340)
        self.assertEqual(rules.count('tcp option maxseg size > 1300 tcp option maxseg size set 1300'), 2)
        for name in ('tcp_rx', 'tcp_tx', 'udp_rx', 'udp_tx'):
            self.assertIn(f'counter name "{name}" accept', rules)
        self.assertNotIn('5202', rules)

    def test_iperf_uses_receiver_throughput_loss_and_jitter(self):
        payload = {'end': {'sum_received': {'bits_per_second': 25e6, 'lost_percent': 2, 'jitter_ms': .51},
                           'sum_sent': {'bits_per_second': 35e6, 'retransmits': 7}}}
        with patch.object(tunnel_agent, 'command',
                          return_value=SimpleNamespace(stdout=json.dumps(payload), returncode=0)) as iperf:
            self.assertEqual(tunnel_agent.measure_iperf('10.78.0.2', udp=True, reverse=True),
                             {'mbps': 25.0, 'loss_pct': 2, 'jitter_ms': .51})
            self.assertIn('-R', iperf.call_args.args)
            self.assertEqual(tunnel_agent.measure_iperf('10.78.0.2'),
                             {'mbps': 25.0, 'retransmits': 7})

    def test_older_ocserv_ingress_inherits_udp_without_changing_primary_config(self):
        original = 'udp-port = 443\nmtu = 1320\nmobile-dpd = 480\n'
        domain = 'relay.example.test'
        current = tunnel_hub.vhost_config(original, {domain})
        legacy = tunnel_hub.vhost_config(original, {domain}, copy_legacy_udp=True)
        self.assertTrue(legacy.startswith(original))
        self.assertEqual(legacy.count('udp-port = 443\n'), 2)
        self.assertEqual(current.count('udp-port = 443\n'), 1)
        self.assertEqual(legacy.count('mtu = 1320\n'), 2)
        self.assertEqual(legacy.count('mobile-dpd = 480\n'), 2)

    def test_ingress_certificates_get_separate_virtual_hosts_and_acme_names(self):
        one, two = 'one.example.test', 'two.example.test'
        config = (
            'auth = "pam[service=ocserv-panel-web-login]"\n'
            'config-per-user = /etc/ocserv/config-per-user\n'
            'max-same-clients = 1\n'
            'ipv4-network = 10.20.30.0\n'
            'ipv4-netmask = 255.255.255.0\n'
            'dns = 1.1.1.1\ndns = 8.8.8.8\nroute = default\n'
            'tls-priorities = NORMAL:%SERVER_PRECEDENCE\n'
            'tcp-port = 443\ndevice = vpns\n'
            'server-cert = /existing/fullchain.pem\n'
            '[vhost:custom.example.test]\nauth = "pam"\n'
        )
        merged = tunnel_hub.vhost_config(config, {one, two})
        self.assertTrue(merged.startswith(config))
        for domain in (one, two):
            section = merged.split(f'[vhost:{domain}]\n', 1)[1].split('\n\n', 1)[0]
            self.assertIn('auth = "pam[service=ocserv-panel-web-login]"', section)
            self.assertIn('config-per-user = /etc/ocserv/config-per-user', section)
            self.assertIn('max-same-clients = 1', section)
            self.assertIn('ipv4-network = 10.20.30.0\nipv4-netmask = 255.255.255.0', section)
            self.assertIn('dns = 1.1.1.1\ndns = 8.8.8.8\nroute = default', section)
            self.assertIn('tls-priorities = NORMAL:%SERVER_PRECEDENCE', section)
            self.assertIn(f'server-cert = {tunnel_hub.lineage(domain)}/fullchain.pem', section)
            self.assertNotIn('tcp-port', section)
            self.assertNotIn('device', section)
            self.assertNotIn('auth = "pam"\n', section)
            self.assertNotIn('/existing/fullchain.pem', section)
        self.assertNotEqual(tunnel_hub.lineage(one), tunnel_hub.lineage(two))
        self.assertEqual(tunnel_hub.vhost_config(merged, {one, two}), merged)
        self.assertNotIn(f'[vhost:{one}]', tunnel_hub.vhost_config(merged, {two}))
        with patch.object(tunnel_hub, 'command') as certbot:
            tunnel_hub.cert_request(one, 'certs@example.test')
            values = certbot.call_args.args
            self.assertIn('--standalone', values)
            self.assertEqual(values[values.index('--http-01-address') + 1], '10.78.0.1')
            self.assertEqual(values[values.index('--http-01-port') + 1], '18080')
            self.assertEqual(values[-2:], ('-d', one))

    def test_public_validation_does_not_hold_the_panel_lock_or_publish_an_outdated_exit(self):
        key = self.panel('tunnel_enroll', domain='relay.example.test')['key']
        self.panel('tunnel_sync', key=key)
        with patch.object(helper, 'get_settings', return_value={'port': 443}):
            first = self.panel('tunnel_route', target='local', address='10.77.0.2')['desired']

        def probe(host, port, *, ipv4_only):
            self.assertEqual((host, port, ipv4_only), ('relay.example.test', 443, True))
            with helper.CUSTOMER_LOCK.open('a') as lock:
                helper.fcntl.flock(lock, helper.fcntl.LOCK_EX | helper.fcntl.LOCK_NB)
            self.assertEqual(self.panel('tunnel_status')['phase'], 'public')
            self.panel('tunnel_route', target='')
            return {'endpoint_tls': True}

        with patch.object(helper, 'public_endpoint_checks', side_effect=probe):
            reply = self.panel('tunnel_sync', key=key, applied=first['id'])
        self.assertEqual(reply['desired']['target'], '')
        self.assertIsNone(self.panel('tunnel_status')['applied'])

    def test_gateway_reports_the_result_without_waiting_for_another_timer_cycle(self):
        state = self.root / 'gateway-state'
        route = {'id': 'a' * 24, 'target': 'local', 'domain': 'relay.example.test', 'address': '10.77.0.2', 'port': 443}
        with patch.multiple(tunnel_agent, STATE=state, ROUTE=self.root / 'route.json', CONFIG=self.root / 'gateway.json'), \
                patch.object(tunnel_agent, 'exists', return_value=False), \
                patch.object(tunnel_agent, 'verify_route', return_value='tls'), \
                patch.object(tunnel_agent, 'fetch', return_value={'desired': route}) as fetch:
            tunnel_agent.synchronize()
        expected = {'attempt': route['id'], 'error': 'tls'}
        self.assertEqual(fetch.call_count, 2)
        self.assertEqual(fetch.call_args.args[1], expected)
        self.assertEqual(json.loads((state / 'status.json').read_text()), expected)

    def test_failed_gateway_exit_keeps_the_previous_forwarding(self):
        route = {'id': 'a' * 24, 'target': 'local', 'domain': 'relay.example.test', 'address': '10.77.0.2', 'port': 443}
        with patch.object(tunnel_agent, 'verify_route', return_value='tls'), patch.object(tunnel_agent, 'apply') as apply:
            self.assertEqual(tunnel_agent.activate(route), {'attempt': route['id'], 'error': 'tls'})
            apply.assert_not_called()
        rules = tunnel_agent.rules('eth0', '10.77.0.2', 4443)
        self.assertIn('tcp dport 443 dnat to 10.77.0.2:4443', rules)
        self.assertIn('udp dport 443 dnat to 10.77.0.2:4443', rules)
        self.assertNotIn('dport 8443', rules)
        with self.assertRaises(ValueError):
            tunnel_agent.checked_route({**route, 'address': '127.0.0.1'})

    def test_tunnel_setup_reuses_the_existing_wireguard_exit(self):
        wireguard = self.root / 'wireguard.conf'
        wireguard.write_text('existing WireGuard exit')
        with patch.multiple(tunnel_agent, WG_CONFIG=wireguard, CONFIG=self.root / 'gateway.json'), \
                patch('builtins.input', side_effect=AssertionError('unexpected setup prompt')):
            tunnel_agent.setup_exit('relay.example.test')
            with self.assertRaisesRegex(ValueError, 'public gateway DNS name'):
                tunnel_agent.setup_exit('10.77.0.1')
        self.assertEqual(wireguard.read_text(), 'existing WireGuard exit')

    def test_tunnel_certificate_issues_both_dns_names_and_only_attaches_on_success(self):
        domain = self.root / 'vpn-domain'
        domain.write_text('panel.example.test\n')
        with patch.multiple(tunnel_agent, PANEL_DOMAIN=domain, NODE_CONFIG=self.root / 'node.json'), \
                patch.object(tunnel_agent.subprocess, 'check_output', return_value='certs@example.test\n') as email, \
                patch.object(tunnel_agent.subprocess, 'run') as certbot, \
                patch.object(tunnel_agent, 'attach_certificate') as attach:
            tunnel_agent.certbot_installation('relay.example.test')
            email.assert_called_once_with(('/usr/local/sbin/ocserv-panel-helper', '--acme-email'), text=True)
            arguments = certbot.call_args.args[0]
            self.assertEqual(arguments[-4:], ['-d', 'panel.example.test', '-d', 'relay.example.test'])
            self.assertIn('--manual', arguments)
            self.assertIn('--keep-until-expiring', arguments)
            cert_dir = Path('/etc/letsencrypt/live/userrtm-tunnel')
            attach.assert_called_once_with('relay.example.test', cert_dir / 'fullchain.pem',
                                           cert_dir / 'privkey.pem', restart=False)
            attach.reset_mock()
            certbot.side_effect = tunnel_agent.subprocess.CalledProcessError(1, 'certbot')
            with self.assertRaises(tunnel_agent.subprocess.CalledProcessError):
                tunnel_agent.certbot_installation('relay.example.test')
            attach.assert_not_called()

    def test_acme_email_is_reused_and_a_domain_cannot_be_saved_as_an_address(self):
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(ValueError):
                helper.acme_email('example.test')
            self.assertFalse(helper.ACME_EMAIL_FILE.exists())
            helper.acme_email('certs@example.test')
            with patch('builtins.input', side_effect=AssertionError('unexpected prompt')):
                self.assertEqual(helper.acme_email(), 'certs@example.test')

    def test_existing_keys_become_revealable_without_rotating_connected_nodes(self):
        created = self.register('Existing node', 'old.example.test')
        registry = helper.load_nodes()
        del registry['nodes'][created['id']]['encrypted_token']
        registry['nodes'][created['id']]['last_seen'] = self.now
        helper.save_nodes(registry)
        with self.assertRaises(ValueError):
            self.panel('recover_node_key', id=created['id'])
        self.assertIsNotNone(self.node_sync(created['key']))
        self.assertEqual(self.panel('reveal_node_key', id=created['id'])['key'], created['key'])
        self.assertNotIn(created['key'].split('.')[1], helper.NODES.read_text())
        self.assertNotIn('encrypted_token', repr(self.panel('nodes')))

    def test_never_connected_legacy_key_can_be_replaced_without_deleting_the_entry(self):
        created = self.register('Pending node', 'pending.example.test')
        registry = helper.load_nodes()
        del registry['nodes'][created['id']]['encrypted_token']
        helper.save_nodes(registry)
        fresh = self.panel('recover_node_key', id=created['id'])['key']
        self.assertNotEqual(created['key'], fresh)
        self.assertEqual(fresh, self.panel('recover_node_key', id=created['id'])['key'])
        self.assertIsNone(self.node_sync(created['key']))
        self.assertEqual(self.node_sync(fresh)['host'], 'pending.example.test')

    def test_node_metrics_validation_and_target_specific_health(self):
        created = self.register('Secondary node', 'node.example.test')
        self.node_sync(created['key'], checks={'udp': False, 'nat': True, 'https': 'wrong'},
                       telemetry={'traffic': 7_000_000_000, 'cpu': 2.5, 'memory_total': 100, 'memory_used': 200},
                       **self.vpn_health)
        data = self.panel('nodes')['nodes'][0]
        self.assertEqual(data['telemetry']['traffic'], 7_000_000_000)
        self.assertEqual(data['telemetry']['cpu'], 2.5)
        self.assertIsNone(data['telemetry']['memory_used'])
        with patch.object(helper, 'diagnostic_targets', return_value={created['id']: data}), \
                patch.object(helper, 'public_endpoint_checks', return_value={'endpoint_tls': True}) as probe, \
                patch.object(helper, 'diagnostics') as local_check:
            result = helper.diagnose_target(created['id'])
            self.assertTrue(result['endpoint_tls'])
            self.assertFalse(result['udp'])
            self.assertNotIn('https', result)
            probe.assert_called_once_with('node.example.test', 443)
            local_check.assert_not_called()
        with patch.object(helper.time, 'time', return_value=self.now + helper.NODE_HEARTBEAT_MAX_AGE + 1):
            self.assertIsNone(self.panel('nodes')['nodes'][0]['telemetry'])

    def test_endpoint_probe_refuses_private_resolved_addresses(self):
        fixture = SimpleNamespace(stdout='127.0.0.1 STREAM local\n::ffff:192.168.1.1 STREAM local\n')
        with patch.object(helper, 'run', return_value=fixture), patch.object(helper.socket, 'create_connection') as connect:
            report = helper.public_endpoint_checks('local.example.test', 443)
        self.assertEqual(report, {'endpoint_dns': False, 'endpoint_tcp': None, 'endpoint_tls': None})
        connect.assert_not_called()

    def test_endpoint_probe_uses_public_answer_with_original_tls_hostname(self):
        fixture = SimpleNamespace(stdout='::1 STREAM host\n127.0.0.1 STREAM host\n93.184.216.34 STREAM host\n')
        host = 'vpn.example.test'
        with patch.object(helper, 'run', return_value=fixture), \
                patch.object(helper.socket, 'create_connection') as connect, \
                patch.object(helper.ssl, 'create_default_context') as context:
            report = helper.public_endpoint_checks(host, 8443)
        self.assertEqual(report, {'endpoint_dns': True, 'endpoint_tcp': True, 'endpoint_tls': True})
        connect.assert_called_once_with(('93.184.216.34', 8443), timeout=1.5)
        context.return_value.wrap_socket.assert_called_once_with(connect.return_value.__enter__.return_value,
                                                                 server_hostname=host)

    def test_endpoint_dns_for_literals_and_ipv4_only(self):
        fixture = SimpleNamespace(stdout='2606:4700:4700::1111 STREAM host\n')
        with patch.object(helper, 'run', return_value=fixture) as resolve, \
                patch.object(helper.socket, 'create_connection') as connect:
            report = helper.public_endpoint_checks('127.0.0.1', 443)
            self.assertIsNone(report['endpoint_dns'])
            report = helper.public_endpoint_checks('::1', 443, ipv4_only=True)
            self.assertFalse(report['endpoint_dns'])
            resolve.assert_not_called()
            report = helper.public_endpoint_checks('ipv6.example.test', 443, ipv4_only=True)
            self.assertFalse(report['endpoint_dns'])
            resolve.assert_called_once_with(['getent', 'ahostsv4', 'ipv6.example.test'], timeout=1.5)
        connect.assert_not_called()

    def test_enrollment_accepts_the_url_copied_from_the_nodes_page(self):
        self.assertEqual(agent.panel_origin('https://panel.example.test:8443/#nodes'), 'https://panel.example.test:8443')
        with self.assertRaises(ValueError):
            agent.panel_origin('https://panel.example.test/api/nodes')

    def test_customer_usage_combines_live_sessions_and_retains_stale_traffic(self):
        created = self.register('Secondary node', 'node.example.test')
        self.node_sync(created['key'])
        sample = {'available': True, 'sample_time': 100, 'recording': True,
                  'live_traffic': {'upload': 23, 'download': 37},
                  'users': {'customer': {'upload': 40, 'download': 60, 'sessions': 1, 'dtls': 1,
                                         'live_counters': {'41:100': [23, 37]}, 'connected_at': self.now - 200,
                                         'devices': [{'model': 'Node device', 'ip': 'not needed'}],
                                         'device_history': [{'model':'Node device','first_seen':self.now-400,'last_seen':self.now-200,'ip':'not needed'}]}}}
        self.assertIsNone(self.panel('node_usage', key='invalid', usage=sample))
        self.assertEqual(self.panel('node_usage', key=created['key'], usage=sample), {'received': True})
        stored = helper.read_node_usage(created['id'])
        self.assertNotIn('not needed', repr(stored))
        local = {'available': True, 'sample_time': 500, 'memory': {'used': 100},
                 'users': {'customer': {'upload': 5, 'download': 15, 'sessions': 1, 'dtls': 0,
                                        'live_counters': {'41:100': [5, 15]}, 'connected_at': self.now - 100}}}
        both = helper.merge_usage(local, {created['id']: stored}, self.now)
        user = both['users']['customer']
        self.assertEqual((user['sessions'], user['dtls'], user['counter_count']), (2, 1, 2))
        self.assertEqual((user['upload'], user['download']), (45, 75))
        self.assertEqual(user['connected_at'], self.now - 100)
        self.assertEqual(user['device_history'][0]['model'],'Node device')
        self.assertEqual(user['device_history'][0]['first_seen'],self.now-400)
        self.assertEqual(both['memory'], {'used': 100})
        self.assertTrue(both['coverage_complete'])
        self.assertEqual(both['sources']['local']['server_time'], 500)
        self.assertEqual(both['sources'][created['id']]['server_time'], 100)
        stale = helper.merge_usage(local, {created['id']: stored}, self.now + helper.NODE_HEARTBEAT_MAX_AGE + 1)
        self.assertEqual(stale['users']['customer']['sessions'], 1)
        self.assertEqual(stale['users']['customer']['upload'], 45)
        self.assertFalse(stale['coverage_complete'])
        self.assertNotIn(created['id'], stale['sources'])

    def test_usage_endpoint_failure_does_not_invalidate_the_account_lease(self):
        created = self.register('Secondary node', 'node.example.test')
        agent.write_json(agent.CONFIG, {'panel': 'https://panel.example.test', 'key': created['key'],
                                        'host': 'node.example.test', 'port': 443})
        agent.prepare_runtime()
        sample = {'summary': {}, 'usage': {'available': True, 'sample_time': 100, 'users': {}}}

        def fetch(config, report, *, action='sync'):
            if action == 'usage':
                raise HTTPError('https://panel.example.test', 401, 'Fixture rejection', {}, None)
            return self.node_sync(config['key'], **report)

        with patch.object(agent, 'fetch', side_effect=fetch) as send, \
                patch.object(agent, 'local_health', return_value=self.vpn_health), \
                patch.object(agent, 'collect_node_report', return_value=sample), \
                patch.object(agent, 'collect_connectivity', return_value={}):
            agent.synchronize()
        self.assertEqual(send.call_args.kwargs['action'], 'usage')
        self.assertIn(ACCOUNT, agent.PASSWD.read_text())
        self.assertTrue(agent.SNAPSHOT.is_file())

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

        # A local selection uses the running VPN domain and port, even when a different
        # settings endpoint is first in older profiles and a gateway has verified TLS.
        helper.TUNNEL.write_text(json.dumps({'applied': {'target': 'local', 'domain': 'relay.example.test'}}))
        with patch.object(helper, 'network_settings', return_value=network), \
                patch.object(helper, 'get_settings', return_value={'domain': 'panel-vpn.example.test', 'port': '4443'}):
            self.panel('route_nodes', active='local', standby=second['id'])
            local = helper.profile_details()
            self.assertEqual(local['network']['subscription_base_url'], network['subscription_base_url'])
            self.assertEqual([(item['host'], item['port']) for item in local['endpoints']],
                             [('panel-vpn.example.test', 4443), ('two.example.test', 9443), ('relay.example.test', 443)])
            self.panel('route_nodes', active='tunnel', standby='')
            self.assertEqual(helper.profile_details()['endpoints'][0]['host'], 'relay.example.test')
            self.panel('route_nodes', active=second['id'], standby='local')
            self.assertEqual([item['host'] for item in helper.profile_details()['endpoints']],
                             ['two.example.test', 'panel-vpn.example.test', 'relay.example.test'])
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
                return SimpleNamespace(returncode=0, stdout=json.dumps([{'Username': user} for user in online]))
            if args[:3] == ('occtl', 'terminate', 'user'):
                return SimpleNamespace(returncode=1, stdout='')
            if args[:3] == ('occtl', 'disconnect', 'user'):
                online.discard(args[-1])
            return SimpleNamespace(returncode=0, stdout='')

        def poll(config, payload):
            reply = self.node_sync(config['key'], **payload)
            if reply is None:
                raise HTTPError('https://panel.example.test', 401, 'Revoked', {},
                                BytesIO(b'{"error":"Invalid node credentials."}'))
            return reply

        with ExitStack() as stack:
            stack.enter_context(patch.object(agent, 'command', command))
            stack.enter_context(patch.object(agent, 'TRAFFIC', str(ROOT / 'helper' / 'panel-traffic')))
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
            self.assertIn(('occtl', 'disconnect', 'user', 'customer'), calls)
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
        inactive = SimpleNamespace(returncode=3, stdout='')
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
