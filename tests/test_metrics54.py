"""Private per-gateway health measurements, without live traffic or host changes."""
import json
import sqlite3
import subprocess
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from test_gateway_reload import load
from test_health_dispatch53 import monitor, installed, tick, report, GOOD, BAD, DOMAIN
from test_tunnel_policy import ONE, TWO, call, customer, hub


def ping(received=5):
    return SimpleNamespace(
        returncode=int(received != 5),
        stdout=(f'5 packets transmitted, {received} received, 0% packet loss, time 800ms\n'
                'rtt min/avg/max/mdev = 8.00/12.30/24.00/1.10 ms\n'),
    )


def peer(domain, number, now):
    return dict(desired={'domain': domain}, applied={'domain': domain, 'target': 'local'},
                last_seen=now, diagnostic_at=now, diagnostic_checks={'wg_rx': 0, 'wg_tx': 0, 'wg_handshake': True},
                hub_address=f'10.78.0.{number}', hub_key='A' * 43 + '=', registered_at=now - 100)


@pytest.fixture
def links(monitor):
    h = monitor
    h.now = h.health_hour(h.now) + 60
    h.peers = {'one': peer(DOMAIN, 2, h.now)}
    h.load_tunnels = lambda: {'gateways': h.peers}
    h.run = Mock(return_value=ping())
    return h


def beat(h, seconds=15, rx=0, tx=0, sample=None):
    entry = h.peers['one']
    entry.update(last_seen=h.now+seconds, diagnostic_at=h.now+seconds)
    entry['diagnostic_checks'].update(wg_rx=rx, wg_tx=tx)
    return tick(h, sample, seconds=seconds)['gateways'][0]


def test_real_authenticated_gateway_heartbeats_are_attributed_to_the_right_peer(hub):
    h = hub
    h.now = int(h.time.time())
    h.time = SimpleNamespace(time=lambda: h.now)
    h.health_metrics = lambda: dict(queue=0, limit=100, sessions=5, other=0, service=True)
    h.health_echo = lambda ip: (5, 5 if ip == '10.78.0.2' else 4)
    keys = {domain: call(h, 'tunnel_key', gateway=domain)['key'] for domain in (ONE, TWO)}
    for step in (0, 1):
        h.now += 16
        for i, domain in enumerate((ONE, TWO), 1):
            call(h, 'tunnel_sync', key=keys[domain], wireguard_key=h.load_tunnels()['gateways'][domain]['hub_key'],
                 forwarding_ready=True, checks={'wg_handshake': True, 'wg_rx': step * i * 2_000_000, 'wg_tx': 1})
        h.record_vpn_health([])
    rows = report(h)['gateways']
    assert [(r['domain'], r['rx_mbps'], r['tx_mbps'], r['loss_pct']) for r in rows] == [(ONE, 1, 0, 0), (TWO, 2, 0, 20)]
    assert all(value not in json.dumps(rows) for value in keys.values())


def test_gateway_rx_tx_and_bounded_icmp_outside_locks(links):
    h = links

    def echo(args, timeout):
        assert args[:7] == ['env', 'LC_ALL=C', 'ping', '-4', '-n', '-I', 'userrtm-hub']
        assert args[-1] == '10.78.0.2' and timeout <= 2.5
        with sqlite3.connect(h.HEALTH_DB, timeout=0) as db:
            db.execute('BEGIN IMMEDIATE')
        return ping(4)

    h.run.side_effect = echo
    initial = beat(h, sample=GOOD)
    assert initial['rx_mbps'] is initial['tx_mbps'] is initial['rate_at'] is None
    assert (initial['loss_pct'], initial['loss_at']) == (20, h.now)
    measured = beat(h, rx=15_000_000, tx=3_750_000, sample=BAD)
    assert (measured['rx_mbps'], measured['tx_mbps'], measured['rate_at']) == (8, 2, h.now)
    assert measured['history'] == [
        dict(at=h.health_hour(h.now), ms=50, checks=2, failures=1, rx_mbps=8, tx_mbps=2, loss_pct=20)]
    assert tick(h, None, seconds=14)['gateways'][0] == measured  # unchanged heartbeat
    assert '10.78.' not in json.dumps(measured) and 'A' * 43 not in json.dumps(measured)
    h.run.assert_called_once()
    report(h)
    h.run.assert_called_once()
    beat(h, seconds=31, rx=15_000_000, tx=3_750_000)
    assert h.run.call_count == 2


def test_time_weighting_split_at_hour_boundary_and_packet_weighting(links):
    h = links
    h.now = h.health_hour(h.now) + 3570
    h.run.side_effect = [ping(4), ping(5)]
    beat(h, seconds=10)
    current = beat(h, seconds=40, rx=40_000_000, tx=20_000_000)
    assert [row['rx_mbps'] for row in current['history']] == [8, 8]
    current = beat(h, seconds=60, rx=40_000_000, tx=20_000_000)
    assert current['rx_mbps'] == current['tx_mbps'] == 0
    assert [row['tx_mbps'] for row in current['history']] == [4, 1]
    assert [row['rx_mbps'] for row in current['history']] == [8, 2]
    assert [row['loss_pct'] for row in current['history']] == [20, 0]
    h.run.side_effect = [ping(3)]
    latest = beat(h, seconds=60, rx=40_000_000, tx=20_000_000)
    assert latest['loss_pct'] == 40 and latest['history'][-1]['loss_pct'] == 20
    assert all(row['ms'] is None and not row['checks'] for row in latest['history'])


@pytest.mark.parametrize('bad', [
    ping(0), FileNotFoundError(), subprocess.TimeoutExpired('ping', 2.5),
    SimpleNamespace(returncode=0, stdout='not a ping result'),
    SimpleNamespace(returncode=0, stdout='5 packets transmitted, 6 received,'),
])
def test_filtered_unavailable_or_invalid_is_unknown_not_inferred_loss(links, bad):
    h = links
    h.run.side_effect = [ping(), bad]
    assert beat(h)['loss_pct'] == 0
    latest = beat(h, seconds=60)
    assert latest['loss_at'] is latest['loss_pct'] is None
    assert latest['history'][0]['loss_pct'] == 0
    assert not report(h)['alerts']


def test_gateway_identity_replacement_reset_and_stale_counters_do_not_spike(links):
    h = links
    beat(h, rx=9_000, tx=10)
    assert beat(h, rx=1, tx=12)['rate_at'] is None
    assert beat(h, rx=15_000_001, tx=15)['rx_mbps'] == 8
    h.peers['one']['hub_key'] = 'B' * 43 + '='
    assert beat(h, rx=1_000_000_000, tx=32)['rate_at'] is None
    assert beat(h, seconds=181, rx=2_000_000_000, tx=400)['rx_mbps'] is None
    assert beat(h, seconds=15, rx=2_000_000_000, tx=400)['rx_mbps'] == 0
    stale = tick(h, None, seconds=66)['gateways'][0]
    assert stale['rate_at'] is stale['loss_pct'] is None
    assert beat(h, rx=3_000_000_000, tx=500)['rx_mbps'] is None


def test_no_active_probe_after_removal_duplicate_address_or_rename(links):
    h = links
    h.peers['two'] = peer('other.example.test', 2, h.now)
    tick(h, GOOD)
    h.peers.pop('two')
    h.peers['one']['applied']['domain'] = 'old.example.test'
    tick(h, GOOD)
    h.peers['one']['removing'] = True
    assert not tick(h, GOOD)['gateways']
    for ip in ('10.78.0.1', '10.78.0.255', '127.0.0.1', 'example.test', '192.0.2.3', '--help', None):
        assert h.health_echo(ip) is None
    h.run.assert_not_called()


def test_max_four_concurrent_probes_rotate_without_starvation(links):
    h = links
    for i in range(3, 10):
        h.peers[str(i)] = peer(f'gate{i}.example.test', i, h.now)
    tick(h, None, seconds=15)
    assert h.run.call_count == 4
    tick(h, None, seconds=15)
    assert len({call.args[0][-1] for call in h.run.call_args_list}) == 8
    tick(h, None, seconds=15)
    assert h.run.call_count == 8


def test_identity_change_during_probe_discards_result(links):
    h = links

    def replaced(*args, **kwargs):
        h.peers['one']['hub_address'] = '10.78.0.3'
        return ping()

    h.run.side_effect = replaced
    latest = beat(h)
    h.run.assert_called_once()
    assert latest['loss_pct'] is None and not latest['history']


def test_existing_tls_backfill_once_and_sparse_168_hour_cutoff(monitor):
    h = monitor
    start = h.health_hour(h.now)
    with h.health_database() as (db, _):
        db.execute('INSERT INTO samples VALUES(?,?,?,?,?,?,?)', (h.now, DOMAIN, 20, 1, None, None, None))
        db.execute('INSERT INTO samples VALUES(?,?,?,?,?,?,?)', (h.now, DOMAIN, 1000, 2, None, 'public_timeout', None))
    result = tick(h, GOOD)['gateways'][0]
    assert result['history'] == [
        dict(at=start, ms=35, checks=3, failures=1, rx_mbps=None, tx_mbps=None, loss_pct=None)]
    assert tick(h, None)['gateways'][0]['history'] == result['history']
    latest = tick(h, BAD, seconds=167*3600)['gateways'][0]
    assert latest['checks'] == 1 and latest['failures'] == 1
    assert [row['at'] for row in latest['history']] == [start, start+167*3600]
    assert latest['history'][-1]['ms'] is None
    final = tick(h, None, seconds=3600)['gateways'][0]
    assert final['history'] == latest['history'][-1:]
    with sqlite3.connect(h.HEALTH_DB) as db:
        assert db.execute('SELECT count(*) FROM hourly').fetchone()[0] == 1


def test_reply_rule_v2_upgrade_preserves_live_private_speed_leases(tmp_path):
    hub = load('scripts/tunnel-hub.py', 'reconcile_firewall')
    rule = hub['HEALTH_REPLY']
    assert rule.startswith('iifname "userrtm-hub" ip saddr @registered_peers ip daddr 10.78.0.1 '
                           'icmp type echo-reply ct state established accept comment ')
    current = hub['access_rules'](443, 443)
    assert current.index(rule) < current.index('drop comment')
    previous = current.replace(rule, '')
    nft = Mock(return_value=SimpleNamespace(returncode=0, stdout=previous))
    hub.update(command=nft, FIREWALL_LOCK=tmp_path / 'lock')
    assert not hub['reconcile_firewall'](443, 443, ['10.78.0.2'])
    checked, applied = nft.call_args_list[1:]
    assert checked.args == ('nft', '-c', '-f', '-') and checked.kwargs == applied.kwargs
    rules = applied.kwargs['data']
    assert 'insert rule ip userrtm_hub input ' + rule in rules
    assert 'speed_peer' not in rules and 'delete table' not in rules
    nft.return_value.stdout = current
    hub['reconcile_firewall'](443, 443, ['10.78.0.2'])
    assert 'insert rule' not in nft.call_args.kwargs['data']
