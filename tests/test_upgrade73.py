"""Simulate the previous updater on a four-ingress hub with customer data.

The fixture uses the release's real package, backup and rollback paths. It
records systemctl calls instead of controlling any services or VPN sessions.
"""
import base64
import json
import runpy
import zipfile

import pytest

import update_panel as updater
from test_update_safety import CANDIDATE, ROOT, installation
from test_yt_upgrade import install_candidate, prior_updater


def populate_four_ingress_hub(env):
    names = [f'entry{i}.example.test' for i in range(1, 5)]
    gates = {name: dict(hub_address=f'10.78.0.{i+1}',
                        hub_key=base64.b64encode(bytes([i])*32).decode(),
                        applied=dict(target='local', domain=name))
             for i, name in enumerate(names, 1)}
    render = runpy.run_path(str(ROOT / 'scripts/tunnel-hub.py'))['vhost_config']
    # Preserve the custom global MTU, per-entry overrides and mobile settings.
    config = updater.CONFIG.read_text() + (
        'max-clients = 100\nkeepalive = 30\ndpd = 90\nmobile-dpd = 300\n'
        'switch-to-tcp-timeout = 25\ntry-mtu-discovery = false\n'
        'use-occtl = true\nconfig-per-user = /etc/ocserv/config-per-user\n'
        'connect-script = /usr/local/sbin/ocserv-panel-traffic\n'
        'disconnect-script = /usr/local/sbin/ocserv-panel-traffic\n')
    rendered = render(config, set(names))
    head, sep, body = rendered.partition(f'[vhost:{names[0]}]')
    assert sep and 'mtu = 1290' in body
    rendered = head + sep + body.replace('mtu = 1290', 'mtu = 1320', 1)
    users = {'alice': dict(status='active', max_same_clients=10, tunnel='*', tunnel_all=True)}
    for i in range(99):
        account = f'test{i}'
        users[account] = dict(status='active', max_same_clients=2,
                              tunnel=names[i%4], tunnels=[names[i%4], names[(i+1)%4]])
        env.retained['etc/ocserv/config-per-user/' + account] = b'max-same-clients = 2\n'
    env.retained['etc/ocserv-panel/tunnel.json'] = json.dumps(dict(gateways=gates)).encode()
    hub_key = base64.b64encode(b'h'*32).decode()
    env.retained['etc/ocserv-panel/tunnel-hub.json'] = json.dumps(dict(public_key=hub_key)).encode()
    env.retained['etc/ocserv-panel/users.json'] = json.dumps(
        dict(users=users, tunnel_policy=dict(managed=names))).encode()
    env.retained['etc/ocserv/ocpasswd'] = ''.join(f'{name}::test-hash\n' for name in users).encode()
    env.retained['etc/ocserv/ocserv.conf'] = rendered.encode()
    for path, data in env.retained.items():
        (env.root / path).write_bytes(data)
    env.active.update(['ocserv.service', 'ocserv-nat.service'])


def assert_network_untouched(env):
    assert all((env.root / name).read_bytes() == value for name, value in env.retained.items())
    for cmd in env.commands:
        if cmd[0] == 'systemctl' and any(unit in cmd for unit in ('ocserv.service', 'ocserv-nat.service')):
            assert cmd[1] == 'is-active', cmd
        assert cmd[0] not in ('occtl', 'wg', 'wg-quick', 'nft', 'iptables', 'ip'), cmd


@pytest.mark.parametrize('outcome', ['success', 'bad-backup', 'missing-hub', 'bad-health'])
@pytest.mark.parametrize('previous,revision', [
    ('1.8.72', '19fb0b23f7cef1e43123f22a87a38e7a7e2d58dc'),
    ('1.8.73', '66f27038239710533c08e97593fbc6f1b618f634'),
    ('1.8.74', '19bf3395a296e6b0e9342f15f98f4e519845b34c'),
    ('1.8.89', 'v1.8.89'),
])
def test_four_ingress_online_update_and_recovery(installation, outcome, previous, revision):
    env = installation
    old, before = prior_updater(previous, revision)
    populate_four_ingress_hub(env)
    if previous in ('1.8.73', '1.8.74'):
        # Include the registration of an unenrolled server alongside a live one.
        first, pending = '1' * 24, '2' * 24
        registry = dict(active=first, standby='', nodes={
            first: dict(name='West', host='west.example.test', port=443, token_digest='a' * 64,
                        admission=True, last_seen=1796000300, telemetry={'sessions': 2}),
            pending: dict(name='Pending', host='pending.example.test', port=443, token_digest='b' * 64)},
            admission=dict(epoch='', slots={first: {'other': {'101': {'at': 1796000300}}}}))
        if previous == '1.8.74':
            registry['nodes'][first]['version'] = previous
            registry['nodes'][pending]['private'] = True
            customer_path = 'etc/ocserv-panel/users.json'
            rows = json.loads(env.retained[customer_path])
            rows['users']['test0']['nodes'] = [first]
            env.retained[customer_path] = json.dumps(rows).encode()
            (env.root / customer_path).write_bytes(env.retained[customer_path])
        path = 'etc/ocserv-panel/nodes.json'
        env.retained[path] = json.dumps(registry).encode()
        (env.root / path).write_bytes(env.retained[path])
    if outcome in ('bad-backup', 'missing-hub'):
        if outcome == 'bad-backup':
            env.retained['var/lib/ocserv-panel/panel.db'] = b'broken'
            expected_error = 'SQLite'
        else:
            del env.retained['etc/ocserv-panel/tunnel-hub.json']
            expected_error = 'WireGuard hub settings'
        with pytest.raises(ValueError, match=expected_error):
            install_candidate(old)
        assert not env.commands and not updater.list_snapshots()
        assert all(path.read_bytes() == data for path, data in before.items())
        return

    checked = []

    def health(version):
        checked.append(version)
        if version == CANDIDATE and outcome == 'bad-health':
            raise RuntimeError('simulated panel failure')

    old['wait_for_panel'] = health
    if outcome == 'bad-health':
        with pytest.raises(RuntimeError, match='simulated panel failure'):
            install_candidate(old)
        assert checked == [CANDIDATE, previous]
    else:
        install_candidate(old)
        assert checked == [CANDIDATE]
        assert json.loads(updater.STATUS.read_text())['phase'] == 'installed'
        assert (updater.APP / 'VERSION').read_text().strip() == CANDIDATE
    assert_network_untouched(env)
    backup, = env.backups.glob('userrtm-panel-pre-update-*.zip')
    assert backup.stat().st_mode & 0o777 == 0o600
    with zipfile.ZipFile(backup) as z:
        assert z.testzip() is None
        for name, expected in env.retained.items():
            assert z.read('root/' + name) == expected
    snapshot, = updater.list_snapshots()
    assert snapshot['version'] == previous
    if outcome == 'success':
        env.cli('--rollback', snapshot['id'])
        assert json.loads(updater.STATUS.read_text())['phase'] == 'rolled_back'
    assert all(path.read_bytes() == data for path, data in before.items())
    assert_network_untouched(env)
