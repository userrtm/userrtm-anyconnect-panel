"""Synthetic ingress. No WireGuard, nftables, host networking or panel access."""
import importlib.util
import json
import re
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest


OLD = dict(address='10.78.0.2', endpoint='192.0.2.1:51821', public_key='A' * 43 + '=',
           tcp_port=443, udp_port=4443)
NEW = dict(OLD, endpoint='192.0.2.3:51822', public_key='B' * 43 + '=')
CONFIG = dict(panel='https://panel.example.test:8443', hub=True)


def field(text, name):
    return re.search(rf'(?m)^{name} = (\S+)', text)[1]


class Ingress:
    def __init__(self, tmp_path):
        spec = importlib.util.spec_from_file_location('ingress', Path(__file__).parents[1] / 'scripts/tunnel-agent.py')
        self.agent = a = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(a)
        a.CONFIG = tmp_path / 'gateway.json'
        a.ROUTE, a.WG_CONFIG = tmp_path / 'applied.json', tmp_path / 'userrtm.conf'
        mtu = tmp_path / 'mtu'
        mtu.write_text('1372')
        self.device = tmp_path / a.WG
        self.device.mkdir()
        a.Path = lambda *parts: {'mtu': mtu, a.WG: self.device}.get(parts[-1], Path(*parts))
        a.interface_to = lambda address: a.WG if address == a.HUB else 'eth0'
        a.exists = lambda: True
        a.has_recent_handshake = lambda key: '[Peer]' in self.runtime and key == field(self.runtime, 'PublicKey')
        a.command = self.command
        a.fetch = lambda config, report: {'hub': self.target}
        self.target = NEW
        self.addresses = {OLD['address']}
        self.rules = a.hub_rules('eth0', OLD, 1372)
        self.header = '[Interface]\nPrivateKey = ' + 'C' * 43 + '=\nListenPort = 51111\n\n'
        self.runtime = self.header + '[Peer]' + self.settings(OLD).split('[Peer]')[1]
        a.write(a.CONFIG, json.dumps(CONFIG))
        a.write(a.WG_CONFIG, self.settings(OLD))
        a.write(a.ROUTE, json.dumps(self.record(OLD)))
        self.events = []
        self.failure = None
        self.writer = a.write
        a.write = self.write

    def settings(self, hub):
        text = self.agent.gateway_wireguard('C' * 43 + '=', hub)
        return text.replace('Address =', 'DNS = 192.0.2.53\nMTU = 1372\nAddress =').replace(' = 25\n', ' = 17\n')

    def record(self, hub):
        return dict(hub=hub, version=self.agent.RELAY_RULES_VERSION, public='eth0', mtu=1372)

    def state(self):
        return (self.runtime, set(self.addresses), self.rules, self.agent.WG_CONFIG.read_bytes(),
                self.agent.ROUTE.read_bytes(), self.agent.CONFIG.read_bytes())

    def stage(self, stage):
        self.events.append(stage)
        if stage == self.failure:
            self.failure = None
            raise OSError('simulated ' + stage)

    def write(self, path, text):
        self.stage({self.agent.WG_CONFIG: 'disk-wg', self.agent.ROUTE: 'disk-route', self.agent.CONFIG: 'disk-config'}[path])
        self.writer(path, text)

    def command(self, *args, text=None, **kwargs):
        a = self.agent
        stdout = ''
        if args in (('wg', 'show', a.WG, 'public-key'), ('wg', 'pubkey')):
            stdout = 'P' * 43 + '=\n'
        elif args == ('wg', 'showconf', a.WG):
            stdout = self.runtime
        elif args == ('getent', 'ahosts', 'new.example.test'):
            assert 0 < kwargs['timeout'] <= 4
            self.stage('resolve')
            stdout = '192.0.2.3 STREAM new.example.test\n192.0.2.3 DGRAM\n'
        elif args[:3] == ('wg', 'show', a.WG) and args[-1] in ('allowed-ips', 'endpoints'):
            for peer in self.runtime.split('[Peer]')[1:]:
                label = 'AllowedIPs' if args[-1] == 'allowed-ips' else 'Endpoint'
                stdout += field(peer, 'PublicKey') + '\t' + field(peer, label) + '\n'
        elif args == ('wg', 'syncconf', a.WG, '/dev/stdin'):
            assert text.startswith(self.header)
            assert 'MTU =' not in text and 'DNS =' not in text
            if self.failure != 'ignored':
                self.runtime = text
            else:
                self.failure = None
            self.stage('peer')
        elif args == ('ip', '-j', '-4', 'addr', 'show', 'dev', a.WG):
            stdout = json.dumps([dict(addr_info=[dict(family='inet', local=ip, prefixlen=32)
                                                for ip in self.addresses])])
        elif args[:3] == ('ip', '-4', 'addr') and args[3] in ('add', 'del'):
            assert args[4].endswith('/32') and args[5:] == ('dev', a.WG)
            self.stage(args[3])
            (self.addresses.add if args[3] == 'add' else self.addresses.remove)(args[4][:-3])
            if self.failure == args[3] + '-timeout':
                self.failure = None
                raise subprocess.TimeoutExpired(args, 8)
        elif args[0] == 'ping':
            assert args[args.index('-I') + 1] in self.addresses and args[-1] == a.HUB
            self.stage('probe')
        elif args[0] == 'ss':
            pass
        elif args == ('nft', '-n', 'list', 'table', 'ip', a.TABLE):
            stdout = self.rules
        elif args == ('nft', '-c', '-f', '-'):
            self.stage('preflight')
        elif args == ('nft', '-f', '-'):
            self.stage('firewall')
            self.rules = text.removeprefix('delete table ip ' + a.TABLE + '\n')
            if self.failure == 'nft-timeout':
                self.failure = None
                raise subprocess.TimeoutExpired(args, 8)
        else:
            pytest.fail(f'unexpected operation {args}')
        return SimpleNamespace(stdout=stdout, returncode=0)

    def check(self, expected):
        a = self.agent
        assert self.runtime == self.header + '[Peer]' + self.settings(expected).split('[Peer]')[1]
        assert a.WG_CONFIG.read_text() == self.settings(expected)
        assert a.WG_CONFIG.stat().st_mode & 0o777 == 0o600
        assert self.addresses == {expected['address']}
        assert self.rules == a.hub_rules('eth0', expected, 1372)
        assert a.read_json(a.ROUTE) == self.record(expected)


@pytest.fixture
def lab(tmp_path):
    return Ingress(tmp_path)


@pytest.mark.parametrize('target', [NEW, dict(OLD, endpoint=NEW['endpoint']), dict(OLD, public_key=NEW['public_key'])])
def test_changed_hub_reconciles_without_resetting_forwarding(lab, target):
    lab.target = target
    lab.agent.sync_hub_gateway(CONFIG)
    lab.check(target)
    assert 'firewall' not in lab.events and lab.events.count('peer') == 1
    lab.events.clear()
    for _ in range(120):
        lab.agent.sync_hub_gateway(CONFIG)
    assert not lab.events


def test_previously_recorded_but_unapplied_update_is_repaired(lab):
    lab.writer(lab.agent.ROUTE, json.dumps(lab.record(NEW)))
    lab.agent.sync_hub_gateway(CONFIG)
    lab.check(NEW)
    assert 'firewall' not in lab.events


def test_runtime_allowed_ip_drift_and_missing_peer(lab):
    lab.target = OLD
    for damaged in (lab.runtime.replace('10.78.0.1/32', '10.78.0.9/32'), lab.header):
        lab.runtime = damaged
        lab.agent.sync_hub_gateway(CONFIG)
        lab.check(OLD)


def test_address_and_forwarding_port_change(lab):
    lab.target = dict(NEW, address='10.78.0.9', udp_port=4445)
    lab.agent.sync_hub_gateway(CONFIG)
    lab.check(lab.target)
    assert lab.events.index('add') < lab.events.index('probe') < lab.events.index('del')


@pytest.mark.parametrize('stage', ['preflight', 'add', 'peer', 'ignored', 'probe', 'firewall',
                                   'nft-timeout', 'del', 'disk-wg', 'disk-route', 'add-timeout', 'del-timeout'])
def test_failure_restores_runtime_and_files_then_retries(lab, stage):
    lab.target = dict(NEW, address='10.78.0.9', udp_port=4445)
    previous = lab.state()
    lab.failure = stage
    with pytest.raises((OSError, ValueError, RuntimeError, subprocess.SubprocessError)):
        lab.agent.sync_hub_gateway(CONFIG)
    assert lab.state() == previous
    lab.agent.sync_hub_gateway(CONFIG)
    lab.check(lab.target)


def test_direct_panel_address_and_validation(lab):
    lab.target = dict(NEW, endpoint='panel.example.test:51822')
    lab.agent.sync_hub_gateway(dict(CONFIG, panel_ip='192.0.2.3'))
    lab.check(NEW)
    before = lab.state()
    lab.target = dict(NEW, public_key='invalid')
    with pytest.raises(ValueError):
        lab.agent.sync_hub_gateway(CONFIG)
    assert lab.state() == before


def test_port_change_only_keeps_session_and_does_not_reload_wireguard(lab):
    lab.target = dict(OLD, tcp_port=4433)
    lab.agent.sync_hub_gateway(CONFIG)
    lab.check(lab.target)
    assert 'peer' not in lab.events and 'disk-wg' not in lab.events


def test_missing_hub_is_not_a_removal_request(lab):
    a = lab.agent
    before = lab.state()
    a.clear_route = lambda: lab.stage('cleared')
    for reply in ({}, {'hub': None, 'desired': None}, {'desired': {'target': ''}}):
        a.fetch = lambda config, report: reply
        with pytest.raises((KeyError, ValueError)):
            a.sync_hub_gateway(CONFIG)
        assert not lab.events and before == lab.state()
    removal = dict(id='a' * 24, domain='relay.example.test', target='')
    replies = []
    def fetch(config, report):
        replies.append(report)
        return {'desired': removal}
    a.fetch = fetch
    a.sync_hub_gateway(CONFIG)
    assert lab.events == ['cleared'] and replies[-1]['applied'] == removal['id']


def test_unexpected_extra_peer_is_never_replaced(lab):
    lab.runtime += '[Peer]\nPublicKey = ' + 'D' * 43 + '=\nAllowedIPs = 10.77.0.2/32\n'
    before = lab.state()
    with pytest.raises(ValueError):
        lab.agent.sync_hub_gateway(CONFIG)
    assert not lab.events and before == lab.state()


def test_changed_dns_host_same_port_requires_numeric_readback(lab):
    a = lab.agent
    lab.target = dict(OLD, endpoint='new.example.test:51821')
    previous = lab.state()
    for failure in ('resolve', 'ignored'):
        lab.failure = failure
        with pytest.raises((OSError, ValueError, RuntimeError)):
            a.sync_hub_gateway(CONFIG)
        assert lab.state() == previous
    a.sync_hub_gateway(CONFIG)
    assert field(lab.runtime, 'Endpoint') == '192.0.2.3:51821'
    assert a.WG_CONFIG.read_text() == lab.settings(lab.target)
    assert a.read_json(a.ROUTE) == lab.record(lab.target)
    lab.events.clear()
    a.sync_hub_gateway(CONFIG)
    assert not lab.events


@pytest.mark.parametrize('failure', ['probe', 'disk-config', 'disk-route'])
def test_existing_hub_enrollment_uses_live_transaction(lab, failure):
    a = lab.agent
    lab.target = dict(NEW, endpoint='panel.example.test:51822')
    previous = lab.state()
    lab.failure = failure
    with pytest.raises(OSError):
        a.configure_gateway(None, '192.0.2.3')
    assert previous == lab.state()
    a.configure_gateway(None, '192.0.2.3')
    lab.check(NEW)
    assert a.read_json(a.CONFIG) == dict(CONFIG, panel_ip='192.0.2.3')
    lab.events.clear()
    a.configure_gateway(None, '192.0.2.3')
    assert not lab.events


def test_enrollment_while_stopped_only_changes_files(lab):
    a = lab.agent
    lab.device.rmdir()
    previous = lab.state()
    lab.failure = 'disk-config'
    with pytest.raises(OSError):
        a.configure_gateway(None, '192.0.2.3')
    assert previous == lab.state()
    a.configure_gateway(None, '192.0.2.3')
    assert a.WG_CONFIG.read_text() == lab.settings(NEW)
    assert a.read_json(a.CONFIG) == dict(CONFIG, panel_ip='192.0.2.3')
    assert a.read_json(a.ROUTE) == lab.record(OLD)
    assert all(event.startswith('disk-') for event in lab.events)
