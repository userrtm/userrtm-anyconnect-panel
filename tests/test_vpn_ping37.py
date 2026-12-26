"""Exercise the privileged client probe without contacting any host."""
import fcntl
import json
import subprocess
import time
from types import SimpleNamespace

import pytest

from test_tunnel_policy import IP, MAIN, ONE, TWO, call, customer, hub, installed, ref


def worker(i=0, source=ONE):
    return {'ID': 101 + i, 'State': 'connected', 'Username': 'alice', 'Device': f'vpns{i}',
            'Remote IP': IP[source], 'IPv4': f'10.20.30.{10 + i}', 'P-t-P IPv4': '10.20.30.1',
            'raw_connected_at': int(time.time()), 'MTU': '1262'}


@pytest.fixture
def probe(hub):
    h = hub
    h.probe_tun_bytes = lambda target: None  # The fixture has no kernel TUN device.
    h.CONFIG.write_text(h.CONFIG.read_text() + 'ipv4-network = 10.20.30.0\nipv4-netmask = 255.255.255.0\n')
    p = SimpleNamespace(h=h, rows=[worker()], commands=[], replies=[4, 2], after_ping=lambda: None,
                        link={}, route={}, addr={}, check_lock=False, request={**ref(h, 'alice'), 'gateway': ONE})

    def run(args, timeout):
        assert 0 < timeout <= 2.5
        if p.check_lock:
            with h.CUSTOMER_LOCK.open('a') as lock:
                # BlockingIOError would cause the supposedly successful probe to fail.
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if args == ['occtl', '--json', 'show', 'users']:
            return subprocess.CompletedProcess(args, 0, json.dumps(p.rows))
        if args[:3] == ['ip', '-j', '-4']:
            if args[3:6] == ['addr', 'show', 'dev']:
                i = int(args[6].removeprefix('vpns'))
                addr = {'family': 'inet', 'local': '10.20.30.1', 'address': worker(i)['IPv4'], **p.addr}
                info = {'ifindex': 10 + i, 'ifname': f'vpns{i}', 'mtu': 1262,
                        'flags': ['UP', 'POINTOPOINT'], 'addr_info': [addr], **p.link}
            else:
                assert args[3:5] == ['route', 'get']
                i = int(args[5].split('.')[-1]) - 10
                info = {'dev': f'vpns{i}', 'dst': args[5], 'prefsrc': '10.20.30.1', **p.route}
            return subprocess.CompletedProcess(args, 0, json.dumps([info]))
        assert args[:6] == ['env', 'LC_ALL=C', 'ping', '-4', '-n', '-I']
        i = int(args[6].removeprefix('vpns'))
        assert args[-1] == worker(i)['IPv4']
        count = int(args[8])
        assert count in (5, 2)
        assert args[7:-1] == ['-c', str(count), '-i', '0.2', '-W', '1', '-w', '2',
                              '-M', 'do', '-s', '56' if count == 5 else '1234']
        p.commands.append(args)
        p.after_ping()
        received = p.replies[count == 2]
        stdout = (f'--- {args[-1]} ping statistics ---\n'
                  f'{count} packets transmitted, {received} received, 0% packet loss, time 801ms\n')
        if received:
            stdout += 'rtt min/avg/max/mdev = 52.300/65.221/91.905/12.345 ms\n'
        return subprocess.CompletedProcess(args, int(received != count), stdout)

    h.run = run
    p.measure = lambda **kwargs: call(h, 'client_probe', **{**p.request, **kwargs})
    return p


def test_observed_route_ping_loss_and_df_at_negotiated_mtu(probe):
    probe.check_lock = True
    assert probe.measure() == {'status': 'ok', 'total': 1, 'tested': 1, 'samples': [{
        'sent': 5, 'received': 4, 'loss_pct': 20, 'latency_ms': 65.221,
        'jitter_ms': 12.345, 'mtu': 1262, 'mtu_ok': True, 'mtu_sent': 2, 'mtu_received': 2,
        'negotiated': 'unknown', 'flow': {'state': 'unknown', 'down_bytes': None, 'up_bytes': None,
        'duration_ms': 0, 'transport': 'unknown', 'tcp_sent_bytes': None, 'tcp_received_bytes': None}}]}
    assert len(probe.commands) == 2
    probe.rows[0]['Remote IP'] = IP[MAIN]
    del probe.rows[0]['raw_connected_at']
    probe.rows[0]['Connected at'] = time.strftime('%Y-%m-%d %H:%M')
    probe.h.CONFIG.write_text('ipv4-network = 10.20.30.0/24\n')
    probe.replies = [1, 0]
    sample, = probe.measure(gateway='local')['samples']
    assert sample['mtu_ok'] is False and sample['loss_pct'] == 80 and sample['jitter_ms'] is None


def test_two_workers_max_only_on_observed_gateway(probe):
    probe.rows = [worker(1), worker(0), worker(3, TWO), worker(2), worker(4, MAIN)]
    data = probe.measure()
    assert (data['total'], data['tested'], len(data['samples'])) == (3, 2, 2)
    assert sorted(cmd[6] for cmd in probe.commands) == ['vpns0', 'vpns0', 'vpns1', 'vpns1']
    assert 'alice' not in json.dumps(data) and '10.20.' not in json.dumps(data)


def test_silent_client_is_inconclusive(probe):
    probe.replies = [0, 0]
    sample, = probe.measure()['samples']
    assert len(probe.commands) == 1 and sample['received'] == 0
    assert all(sample[key] is None for key in ('loss_pct', 'latency_ms', 'jitter_ms', 'mtu_ok'))


@pytest.mark.parametrize('bad', [
    {'username': 'bob'}, {'expected_profile': 'x' * 43}, {'gateway': TWO}, {'gateway': 'unknown'},
    {'address': '10.20.30.11'}, {'device': 'vpns1'}, {'target': 'example.org'}, {'count': 500},
])
def test_no_arbitrary_destinations_or_cross_account_probes(probe, bad):
    assert probe.measure(**bad)['status'] == 'unavailable'
    assert not probe.commands


@pytest.mark.parametrize('wrong', [
    {'IPv4': '10.20.30.1'}, {'IPv4': '1.1.1.1'}, {'IPv4': '10.20.30.255'}, {'IPv4': '10.20.30.11'},
    {'IPv4': 1}, {'IPv4': '10.20.30.10 -f'}, {'P-t-P IPv4': '10.20.30.2'},
    {'Device': 'eth0'}, {'Device': '../vpns0'}, {'MTU': '1501'}, {'MTU': 1261}, {'ID': '0'},
    {'Username': 'bob'}, {'Remote IP': IP[TWO], 'vhost': ONE}, {'State': 'disconnected'},
    {'raw_connected_at': 1}, {'raw_connected_at': 'invalid'}, {'Remote IP': '', 'vhost': ONE},
])
def test_invalid_or_stale_session(probe, wrong):
    probe.rows[0].update(wrong)
    assert probe.measure()['status'] == 'unavailable'
    assert not probe.commands


@pytest.mark.parametrize('section,bad', [
    ('link', {'flags': ['UP']}), ('link', {'ifname': 'vpns9'}), ('link', {'mtu': 1254}),
    ('addr', {'address': '10.20.30.11'}), ('addr', {'local': '10.20.30.2'}),
    ('route', {'dev': 'eth0'}), ('route', {'gateway': '10.20.30.2'}), ('route', {'type': 'local'}),
])
def test_only_kernel_confirmed_point_to_point_peer(probe, section, bad):
    getattr(probe, section).update(bad)
    assert probe.measure()['status'] == 'unavailable'
    assert not probe.commands


@pytest.mark.parametrize('field', ['IPv4', 'Device', 'ID'])
def test_refuse_ambiguous_live_worker(probe, field):
    probe.rows.append({**worker(1, TWO), field: probe.rows[0][field], 'Username': 'bob'})
    assert probe.measure()['status'] == 'unavailable'
    assert not probe.commands


@pytest.mark.parametrize('bad', [
    '', 'ipv4-network = 10.20.30.0', 'ipv4-network = 10.20.31.0/24', 'ipv4-network = 0.0.0.0/0',
    'ipv4-network = 10.20.30.0/24\nipv4-network = 10.20.30.0/24',
])
def test_require_an_unambiguous_private_vpn_pool(probe, bad):
    probe.h.CONFIG.write_text(bad)
    assert probe.measure()['status'] == 'unavailable'
    assert not probe.commands


def test_probe_skips_busy_account_store(probe):
    with probe.h.CUSTOMER_LOCK.open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        assert probe.measure()['status'] == 'unavailable'
    assert not probe.commands


@pytest.mark.parametrize('change', ['reused', 'detached', 'renumbered', 'after_df', 'profile'])
def test_discard_results_after_change_and_no_second_batch_if_identity_lost(probe, change):
    def change_identity():
        if change == 'reused':
            probe.rows[0]['ID'] += 1
        elif change == 'detached':
            probe.rows.clear()
        elif change == 'renumbered':
            probe.link.update(ifindex=99)
        elif change == 'profile':
            meta = probe.h.load_meta()
            meta['users']['alice']['profile_token'] = 'z' * 43
            probe.h.save_meta(meta)
        elif len(probe.commands) == 2:
            probe.rows[0]['Remote IP'] = IP[TWO]
    probe.after_ping = change_identity
    assert probe.measure() == {'status': 'changed', 'total': 1, 'tested': 0, 'samples': []}
    assert len(probe.commands) == (2 if change == 'after_df' else 1)


def test_unavailable_binary_does_not_disclose_command_or_private_ip(probe):
    def failure():
        raise subprocess.TimeoutExpired(probe.commands[-1], 2.5)
    probe.after_ping = failure
    assert probe.measure() == {'status': 'unavailable', 'total': 1, 'tested': 0, 'samples': []}


def test_verify_again_after_short_write_without_repeating_packets(probe, monkeypatch):
    sleeps = []
    with probe.h.CUSTOMER_LOCK.open('a') as lock:
        def release(delay):
            sleeps.append(delay)
            fcntl.flock(lock, fcntl.LOCK_UN)

        def write_once():
            if len(probe.commands) == 1:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)

        probe.after_ping = write_once
        monkeypatch.setattr(probe.h, 'time', SimpleNamespace(sleep=release, time=time.time))
        assert probe.measure()['status'] == 'ok'
        assert sleeps == [0.02]
        assert len(probe.commands) == 2


def test_measurement_remains_unavailable_when_account_stays_busy(probe):
    with probe.h.CUSTOMER_LOCK.open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        result = probe.measure()
    assert result == {'status': 'unavailable', 'total': 0, 'tested': 0, 'samples': [], 'reason': 'busy'}
    assert not probe.commands
