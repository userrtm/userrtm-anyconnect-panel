"""Synthetic, offline user-initiated diagnostics. No network or host counters."""
import json
from types import SimpleNamespace

import pytest

from test_restore_integration import installed
from test_ios_routing63 import SECOND, THIRD, NOW, fetch, routes


@pytest.fixture
def probe(installed, tmp_path):
    h = installed
    names = [f'g{i}.example.test' for i in range(5)]
    gates = {name: dict(hub_address=f'10.78.0.{i+2}', hub_key=str(i),
                        applied=dict(domain=name, target='local')) for i, name in enumerate(names)}
    h.save_tunnels({'gateways': gates})
    h.PASSWD.write_text('alice:*:fixture\n')
    h.save_meta({'users': {'alice': dict(profile_token='A' * 43, tunnels=names)}})
    h.CONFIG.write_text('tcp-port = 443\nipv4-network = 192.168.10.0/24\n')
    h.CUSTOMER_LOCK.parent.mkdir(exist_ok=True, parents=True)
    path = h.Path
    h.Path = lambda name: tmp_path if name == '/sys/class/net' else path(name)
    p = SimpleNamespace(h=h, names=names, elapsed=0, pings=[], delta=(0, 0), small=5, large=2,
                        mutate=lambda: None, tcp=lambda line: line, rows=[], dirs=[])
    for i, domain in enumerate(names):
        dev = f'vpns{i}'
        d = tmp_path / dev
        (d / 'statistics').mkdir(parents=True)
        (d / 'ifindex').write_text(str(i + 10))
        for field in ('tx_bytes', 'rx_bytes'):
            (d / 'statistics' / field).write_text('1000')
        p.dirs.append(d)
        p.rows.append({'State': 'connected', 'Username': 'alice', 'ID': 100 + i, 'Device': dev,
                       'raw_connected_at': 1800000000, 'MTU': 1262, 'IP': gates[domain]['hub_address'],
                       'IPv4': f'192.168.10.{i+10}', 'P-t-P IPv4': '192.168.10.1', 'DTLS cipher': 'fixture'})
    h.read_tunnel_sessions = lambda **kw: p.rows

    def sleep(seconds):
        assert seconds == 3 and not p.pings
        p.elapsed += seconds
        for d in p.dirs:
            for field, delta in zip(('tx_bytes', 'rx_bytes'), p.delta):
                (d / 'statistics' / field).write_text(str(1000 + delta))
        p.mutate()

    h.time = SimpleNamespace(monotonic=lambda: p.elapsed, sleep=sleep)

    def run(args, timeout):
        if args[0] == 'ss':
            assert args[-1] == 'sport = :443' and timeout <= 0.5
            lines = [f'0 0 10.78.0.1:443 {r["IP"]}:1234 users:(("ocserv-worker",pid={r["ID"]},fd=3)) '
                     f'ino:{134+r["ID"]} sk:abc bytes_sent:{200+p.elapsed} bytes_received:{100+2*p.elapsed}'
                     for r in p.rows]
            output = p.tcp('\n'.join(lines))
        elif args[0] == 'ip':
            if args[3] == 'addr':
                i = int(args[-1][4:])
                output = json.dumps([dict(ifname=args[-1], ifindex=i+10, flags=['UP', 'POINTOPOINT'],
                                          mtu=1262, addr_info=[dict(family='inet', local='192.168.10.1',
                                                                   address=p.rows[i]['IPv4'])])])
            else:
                i = int(args[-1].split('.')[-1]) - 10
                output = json.dumps([dict(dev=f'vpns{i}', dst=args[-1], prefsrc='192.168.10.1')])
        else:
            assert args[:3] == ['env', 'LC_ALL=C', 'ping']
            n = int(args[args.index('-c') + 1])
            p.pings.append((args[args.index('-I')+1], n, args[args.index('-s')+1]))
            output = (f'{n} packets transmitted, {p.large if n == 2 else p.small} received,\n'
                      'rtt min/avg/max/mdev = 1/2/3/0.8 ms\n')
        return SimpleNamespace(returncode=0, stdout=output, stderr='')

    h.run = run
    h.worker_socket_inodes = lambda pid: {str(134 + int(pid))}
    p.call = lambda i=0: h.client_probe(dict(op='client_probe', username='alice',
                                           expected_profile='A'*43, gateway=names[i]))
    return p


@pytest.mark.parametrize('i,delta,state', [(0, (0, 0), 'idle'), (1, (0, 10), 'up_only'),
                                         (2, (18, 0), 'down_only'), (3, (20, 1), 'both'),
                                         (4, (9876543, 729), 'both')])
def test_five_ingresses_are_isolated_before_echo(probe, i, delta, state):
    p = probe
    p.delta = delta
    reply = p.call(i)
    assert reply['status'] == 'ok' and reply['tested'] == reply['total'] == 1
    sample, = reply['samples']
    assert sample['negotiated'] == 'dtls'
    assert sample['flow'] == dict(state=state, down_bytes=delta[0], up_bytes=delta[1], duration_ms=3000,
                                  transport='unknown', tcp_sent_bytes=3, tcp_received_bytes=6)
    assert p.pings == [(f'vpns{i}', 5, '56'), (f'vpns{i}', 2, '1234')]
    for private in ['192.168', '10.78.', 'alice', 'vpns', 'fixture', 'example.test', 'AAAA']:
        assert private not in json.dumps(reply)


@pytest.mark.parametrize('small,large,ok', [(5, 2, True), (5, 1, False), (1, 0, False),
                                            (0, 0, None), (5, 3, None)])
def test_exact_df_reply_count_and_no_loss_claim_without_summary(probe, small, large, ok):
    probe.small, probe.large = small, large
    sample, = probe.call()['samples']
    assert sample['mtu_ok'] is ok
    assert sample['mtu_sent'] == (2 if ok is not None else 0)
    assert sample['mtu_received'] == (large if ok is not None else None)
    assert sample['flow']['state'] == 'idle'
    assert len(probe.pings) == (2 if small else 1)


@pytest.mark.parametrize('failure', ['unknown', 'negative', 'index', 'duplicate', 'worker', 'revoked'])
def test_reset_or_replacement_never_returns_spurious_counters(probe, failure):
    p = probe

    def mutate():
        if failure == 'index':
            (p.dirs[0] / 'ifindex').write_text('900')
        elif failure == 'unknown':
            (p.dirs[0] / 'statistics/tx_bytes').unlink()
        elif failure == 'worker':
            p.rows[0]['ID'] += 100
        elif failure == 'duplicate':
            p.rows.append(p.rows[0].copy())
        elif failure == 'revoked':
            p.h.save_meta({'users': {}})

    p.mutate, p.delta = mutate, (-1, 12) if failure == 'negative' else (11, 12)
    reply = p.call()
    if failure in ('worker', 'revoked', 'duplicate'):
        assert reply['status'] == 'changed' and not reply['samples'] and not p.pings
    else:
        flow = reply['samples'][0]['flow']
        assert flow['state'] == 'unknown' and flow['down_bytes'] is flow['up_bytes'] is None


@pytest.mark.parametrize('change', [lambda s: s + '\n' + s, lambda s: s.replace('sk:abc', 'sk:def'),
                                    lambda s: s.replace('ino:234', 'ino:153'),
                                    lambda s: s.replace('10.78.0.2', '10.78.0.4'),
                                    lambda s: s.replace('bytes_sent:203', 'bytes_sent:1'),
                                    lambda s: s.replace('bytes_received', 'missing')])
def test_ambiguous_socket_never_implies_active_transport(probe, change):
    probe.mutate = lambda: setattr(probe, 'tcp', change)
    flow = probe.call()['samples'][0]['flow']
    assert flow['tcp_sent_bytes'] is flow['tcp_received_bytes'] is None
    assert flow['transport'] == 'unknown'


@pytest.mark.parametrize('rates,verdict', [([0]*3, None), ([0.049]*3, None), ([0.25]*3, 'bad'),
                                           ([4]*2, None), ([0.25]*3 + [4]*3, None),
                                           ([0] + [4]*3, 'good')])
def test_inconclusive_transfer_does_not_promote_standby_or_penalize_idle(routes, rates, verdict):
    h = routes
    gates = h.load_tunnels()['gateways']
    identity = h.health_link_identity(gates, SECOND, SECOND)
    link = {'since': NOW - 180, 'users': {}}
    counters = {i: {i: 0} for i in range(len(rates))}
    with h.health_database() as (db, _):
        for step in range(7):
            now = NOW - 180 + step*30
            if step:
                counters = {i: {i: old[i] + round((4 if step <= 3 else rates[i]) * 3750000)}
                            for i, old in counters.items()}
            h.slowdown_window(link, now, counters)
            h.slowdown_history_add(db, SECOND, identity, link['summary'], 3)
        assert h.ios_entry_health(db, gates, SECOND, NOW) == verdict
        if max(rates) < 0.05:
            assert db.execute('SELECT count(*) FROM slowdown_windows').fetchone()[0] == 3
            assert db.execute('SELECT count(*) FROM slowdown_unconfirmed').fetchone()[0] == 1
    assert fetch(h)['tunnel_domain'] == (SECOND if verdict == 'good' else THIRD)
    with h.health_database() as (db, _):
        h.slowdown_history_prune(db, NOW + 61, {SECOND: identity})
        assert db.execute('SELECT count(*) FROM slowdown_unconfirmed').fetchone()[0] == 0


def test_two_workers_share_one_interval_and_never_sum_deltas(probe):
    p = probe
    p.rows[1]['IP'] = p.rows[0]['IP']
    p.mutate = lambda: (p.dirs[1] / 'statistics/rx_bytes').write_text('4111')
    reply = p.call()
    assert p.elapsed == 3 and reply['total'] == reply['tested'] == 2
    assert [s['flow']['up_bytes'] for s in reply['samples']] == [0, 3111]


@pytest.mark.parametrize('cipher,expected', [('TLS1.3', 'tls'), (None, 'unknown')])
def test_negotiation_is_separate_from_socket_activity(probe, cipher, expected):
    probe.rows[0].pop('DTLS cipher')
    probe.rows[0]['TLS cipher'] = cipher
    result = probe.call()['samples'][0]
    assert result['negotiated'] == expected and result['flow']['transport'] == 'unknown'


def test_changed_negotiation_discards_measurement_before_echo(probe):
    probe.mutate = lambda: probe.rows[0].update({'DTLS cipher': '(no dtls)'})
    result = probe.call()
    assert result['status'] == 'changed' and result['samples'] == [] and not probe.pings

def test_tcp_accounting_requires_kernel_socket_ownership(probe, tmp_path):
    import runpy
    from pathlib import Path
    from types import SimpleNamespace
    import os
    sockets = runpy.run_path(str(Path(__file__).resolve().parents[1]/'helper/ocserv-panel-helper'))['worker_socket_inodes']
    tmp_path = tmp_path / 'fd'
    tmp_path.mkdir()
    (tmp_path/'1').symlink_to('socket:[12345]')
    (tmp_path/'2').symlink_to('/dev/null')
    sockets.__globals__['os'] = SimpleNamespace(scandir=lambda p: os.scandir(tmp_path), readlink=os.readlink)
    assert sockets('42') == {'12345'} and not sockets('../other')
    probe.h.worker_socket_inodes = lambda pid: set()
    flow = probe.call()['samples'][0]['flow']
    assert flow['tcp_sent_bytes'] is flow['tcp_received_bytes'] is None
