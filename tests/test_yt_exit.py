"""Non-privileged tests of the Tiran network controller and rollback journal."""
import base64
import json
from pathlib import Path
import runpy
import time

import pytest


SCRIPT = Path(__file__).resolve().parents[1] / 'scripts' / 'yt_exit.py'
ex = runpy.run_path(str(SCRIPT))['cleanup'].__globals__
WG = ex['WG']


def peer(n):
    return {'ip': f'10.244.231.{n}', 'endpoint': f'8.8.8.{n}',
            'public_key': base64.b64encode(bytes([n]) * 32).decode()}


def config(*peers):
    return {'role': 'exit', 'exit_id': 'a' * 24, 'enabled': True, 'ip': '10.244.231.1',
            'port': 51986, 'peers': list(peers)}


@pytest.mark.parametrize('bad', [
    {'role': 'source'}, {'enabled': False}, {'enabled': 1}, {'ip': '10.244.231.4'},
    {'port': 65536}, {'port': True}, {'port': 443}, {'port': '51986'}, {'exit_id': 'x'},
    {'peers': [peer(2)] * 33}, {'peers': [peer(2), dict(peer(3), ip=peer(2)['ip'])]},
    {'peers': [peer(2), dict(peer(3), public_key=peer(2)['public_key'])]},
    {'peers': [dict(peer(2), public_key='A' * 43 + '=')]},
    {'peers': [dict(peer(2), public_key='Invalid')]}, {'peers': [None]},
])
def test_reject_invalid_settings(bad):
    with pytest.raises(ValueError):
        ex['Network']({**config(peer(2)), **bad}, '/unused')


@pytest.mark.parametrize('endpoint', ['::1', '127.0.0.1', '10.0.0.1', '8.8.8.8; drop', '192.168.3.2',
                                      '224.0.0.1', '100.64.0.1', '169.254.169.254', '168.63.129.16'])
def test_public_sources_only(endpoint):
    with pytest.raises(ValueError):
        ex['settings'](config(dict(peer(2), endpoint=endpoint)))


@pytest.mark.parametrize('ip', ['10.244.231.0', '10.244.231.1', '10.244.231.255', '10.244.232.2', '8.8.8.8/32'])
def test_peer_boundaries(ip):
    with pytest.raises(ValueError):
        ex['settings'](config(dict(peer(2), ip=ip)))


def test_scoped_nft_and_shared_public_endpoint():
    identity, peers = ex['settings'](config(peer(2), dict(peer(3), endpoint=peer(2)['endpoint'])))
    state = {'table': 'userrtm_yt_al_' + '1' * 16, 'wan': 'eth0', 'ifindex': 3, 'guard': True, 'port': identity[1]}
    rules = ex['firewall'](state, peers)
    assert 'sources4 { 8.8.8.2 }' in rules
    assert 'tunnels4 { 10.244.231.2, 10.244.231.3 }' in rules
    assert f'meta nfproto ipv4 iifname "eth0" oifname != "{WG}" drop' in rules
    assert 'ip saddr @sources4 udp dport 51986' in rules and 'udp dport 51986 drop' in rules
    assert 'ip saddr @tunnels4 ip daddr 10.244.231.1 icmp type echo-request' in rules
    assert '169.254.0.0/16' in rules and 'ct status dnat drop' in rules
    assert 'tcp dport { 80, 443 }' in rules and 'udp dport 443' in rules and 'ct direction reply' in rules
    assert rules.count('masquerade') == 1 and 'ip saddr @tunnels4 meta mark' in rules
    assert 'flush ruleset' not in rules and 'ip6' not in rules
    assert 'oifname !=' not in ex['firewall'](dict(state, guard=False), peers)
    assert 'add element' not in ex['elements'](state['table'], {})
    with pytest.raises(ValueError):
        ex['firewall'](dict(state, wan='eth0" drop'), peers)


class Host:
    """Recording model for our own objects only. No kernel changes."""
    def __init__(self, path):
        self.network = {'eth0': {'ifname': 'eth0', 'ifindex': 3}, 'wg0': {'ifname': 'wg0', 'ifindex': 7}}
        self.commands = []
        self.table = ''
        self.peers = {}
        self.access = set()
        self.routes = []
        self.wg_key = path / 'private'
        self.wg_key.write_text('local-only\n')
        self.wg_key.chmod(0o600)
        self.wan = path / 'eth0' / 'forwarding'
        self.wan.parent.mkdir()
        self.wan.write_text('0\n')
        (path / WG).mkdir()
        self.conflict = False
        self.fail_once = ()

    def __call__(self, *args, data=None, missing=False):
        self.commands.append((args, data))
        if self.fail_once and args[:len(self.fail_once)] == self.fail_once:
            self.fail_once = ()
            raise RuntimeError('simulated failure')
        if args == ('ip', '-j', '-d', 'link', 'show'):
            return json.dumps(list(self.network.values()))
        if args[:4] == ('ip', '-j', '-4', 'route'):
            if args[-1] == 'all':
                return json.dumps(self.routes)
            return '[{"dev":"eth0"}]'
        if args[:4] == ('ip', '-j', '-4', 'addr'):
            return '[]'
        if args[:3] == ('ip', 'link', 'add'):
            self.network[args[4]] = {'ifname': args[4], 'flags': [], 'linkinfo': {'info_kind': 'wireguard'}}
        elif args[:3] == ('ip', 'link', 'set') and args[5] == 'alias':
            self.network[args[4]]['ifalias'] = args[6]
        elif args[:3] == ('ip', 'link', 'set') and args[5] == 'name':
            self.network[args[6]] = dict(self.network.pop(args[4]), ifname=args[6])
        elif args[:3] == ('ip', 'link', 'del'):
            del self.network[args[4]]
            self.peers.clear()
        elif args[:3] == ('ip', 'link', 'set') and args[-1] == 'up':
            self.network[WG]['flags'].append('UP')
        elif args[0] == 'ss' and self.conflict:
            return 'busy'
        elif args[:2] == ('wg', 'set') and 'peer' in args:
            i = 3
            while i < len(args):
                assert args[i] == 'peer'
                key = args[i+1]
                if args[i+2] == 'remove':
                    self.peers.pop(key)
                    i += 3
                else:
                    self.peers[key] = args[i+3]
                    i += 4
        elif args == ('wg', 'show', WG, 'allowed-ips'):
            return '\n'.join(f'{key}\t{allowed}' for key, allowed in self.peers.items())
        elif args == ('wg', 'show', WG, 'latest-handshakes'):
            return '\n'.join(f'{key}\t{int(time.time()) - 10 if i == 0 else 0}' for i, key in enumerate(self.peers))
        elif args == ('nft', 'list', 'tables'):
            return self.table + '\ntable ip unrelated'
        elif args == ('nft', '-f', '-') and data.startswith('table '):
            self.table = data.split(' {')[0]
        elif args[:2] == ('nft', 'delete'):
            assert ' '.join(args[2:]) == self.table
            self.table = ''
        elif args[:4] == ('nft', '-j', 'list', 'table'):
            return json.dumps({'nftables': [{'counter': {'name': name, 'bytes': value}}
                                             for name, value in [('from_de', 123), ('to_de', 654)]]})
        elif args[0] == 'iptables':
            spec = args[4:]
            if args[3] == '-C':
                return '' if spec in self.access else None
            if args[3] == '-D':
                self.access.remove(spec)
            else:
                self.access.add(spec)
        return ''

    def clean(self, initial='0'):
        assert set(self.network) == {'eth0', 'wg0'}
        assert not self.table and not self.peers and not self.access
        assert not ex['RUNTIME'].exists()
        assert self.wan.read_text().strip() == initial
        assert 'local-only' not in str(self.commands)
        assert not any('sysctl' in args or 'flush ruleset' in (data or '') for args, data in self.commands)


@pytest.fixture
def host(tmp_path, monkeypatch):
    model = Host(tmp_path)
    for k, v in dict(run=model, RUNTIME=tmp_path / 'journal.json', IPV4=tmp_path, IPV6=tmp_path / 'no-v6').items():
        monkeypatch.setitem(ex, k, v)
    return model


@pytest.mark.parametrize('initial', ['0', '1'])
def test_multi_server_live_reconfigure_then_close(host, initial):
    host.wan.write_text(initial)
    net = ex['Network'](config(peer(2)), host.wg_key)
    net.start()
    assert len(host.access) == 4 and host.wan.read_text().strip() == '1'
    assert net.tick() == dict(state='ready', rx_bytes=123, tx_bytes=654, ping_ms=None, sessions=1)
    host.commands.clear()
    net.reconfigure(config(peer(2), peer(3)))
    assert host.peers == {peer(i)['public_key']: f'10.244.231.{i}/32' for i in [2, 3]}
    assert 'remove' not in str(host.commands) and peer(2)['public_key'] not in str(host.commands)
    assert not any(args[:2] == ('ip', 'link') for args, _ in host.commands)
    assert not any('delete table' in (data or '') for _, data in host.commands)
    assert net.tick()['sessions'] == 1
    net.reconfigure(config(peer(3)))
    assert set(host.peers) == {peer(3)['public_key']}
    net.reconfigure(config())
    assert not host.peers and net.tick()['state'] == 'waiting'
    net.close()
    net.close()
    host.clean(initial)


@pytest.mark.parametrize('command', [
    ('ip', 'link', 'add'), ('ip', 'link', 'set'), ('wg', 'set', WG, 'private-key'), ('nft', '-c'),
    ('nft', '-f'), ('iptables', '-w', '3', '-I'), ('wg', 'set', WG, 'peer'),
    ('ip', 'link', 'set', 'dev', WG, 'up'),
])
def test_setup_rollback(host, command):
    host.fail_once = command
    with pytest.raises(RuntimeError, match='simulated'):
        ex['Network'](config(peer(2)), host.wg_key).start()
    host.clean()


def test_existing_xui_listener_and_existing_network_untouched(host):
    net = ex['Network'](config(peer(2)), host.wg_key)
    host.conflict = True
    with pytest.raises(ValueError, match='port'):
        net.start()
    host.conflict = False
    host.routes = [{'dst': '10.244.0.0/16'}]
    with pytest.raises(ValueError, match='subnet'):
        net.start()
    host.clean()
    host.network[WG] = {'ifname': WG}
    with pytest.raises(ValueError, match='exists'):
        net.start()
    assert not any(args[:2] == ('ip', 'link') for args, _ in host.commands)


def test_peer_change_failure_restores_old_peers(host):
    net = ex['Network'](config(peer(2)), host.wg_key)
    net.start()
    host.fail_once = ('nft', '-f')
    with pytest.raises(RuntimeError):
        net.reconfigure(config(peer(3)))
    assert set(host.peers) == {peer(2)['public_key']}
    assert net.tick()['state'] == 'ready'
    net.close()
    host.clean()


def test_crash_recovery_does_not_remove_foreign_interface(host):
    ex['Network'](config(peer(2)), host.wg_key).start()
    host.network[WG]['ifalias'] = 'another-service'
    ex['cleanup']()
    assert WG in host.network and host.network['wg0']['ifindex'] == 7
    assert not host.table and not host.access and host.wan.read_text().strip() == '0'


def test_reboot_recovery_and_runtime_failure(host):
    ex['Network'](config(peer(2)), host.wg_key).start()
    ex['cleanup']()
    host.clean()
    second = ex['Network'](config(peer(2)), host.wg_key)
    second.start()
    host.fail_once = ('nft', '-j')
    with pytest.raises(RuntimeError):
        second.tick()
    host.clean()


def test_waits_until_a_peer_handshakes_and_expires_stale_peer(host, monkeypatch):
    net = ex['Network'](config(peer(2)), host.wg_key)
    net.start()

    def simulate(*args, **kwargs):
        if args == ('wg', 'show', WG, 'latest-handshakes'):
            return f"{peer(2)['public_key']}\t{stamp}"
        return host(*args, **kwargs)

    monkeypatch.setitem(ex, 'run', simulate)
    for stamp, expected in [(0, 'waiting'), (int(time.time()), 'ready'), (int(time.time()) - 181, 'waiting')]:
        report = net.tick()
        assert report['state'] == expected
        assert report['sessions'] == int(expected == 'ready')
    net.close()
    host.clean()


def test_exit_refuses_insecure_key_without_any_network_operations(host):
    host.wg_key.chmod(0o644)
    with pytest.raises(ValueError, match='Protected'):
        ex['Network'](config(peer(2)), host.wg_key).start()
    assert not host.commands
    host.clean()


def test_no_arbitrary_recovery_targets(host):
    for changes in [{'wan': 'eth0\n'}, {'table': 'other'}, {'guard': 'no'}, {'ifindex': '1'}, {'port': 1}]:
        data = dict(table='userrtm_yt_al_' + '1' * 16, port=51986, wan='eth0', ifindex=3, guard=True)
        ex['journal']({**data, **changes})
        with pytest.raises(ValueError):
            ex['cleanup']()
        assert not host.commands
        ex['RUNTIME'].unlink()
