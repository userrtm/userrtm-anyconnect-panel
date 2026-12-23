"""Replay occtl snapshots in an isolated host. No VPN, customer devices or Telegram."""
import json
from datetime import datetime

import pytest

from test_restore_integration import installed


HOST = 'one.example.test'
SECOND = 'two.example.test'


def gateway(domain, ip, now):
    return dict(desired={'domain': domain}, applied={'domain': domain, 'target': 'local'},
                hub_address=ip, hub_key='A' * 43 + '=', registered_at=now - 100, last_seen=now)


def device(h, number):
    return dict(State='connected', Username='private_account_%d' % number,
                ID=str(10000000 + number), raw_connected_at=h.now - 17, TX=0, RX=0,
                IP='10.78.0.2:4020', vhost=SECOND, Cookie='private_cookie')


@pytest.fixture
def host(installed):
    h = installed
    h.now = 1800000000
    h.gateways = {'a': gateway(HOST, '10.78.0.2', h.now), 'b': gateway(SECOND, '10.78.0.3', h.now)}
    h.state = {'existing': True}
    h.rows = [device(h, n) for n in range(3)]
    h.mode = 'observe'
    h.slowdown_mode = lambda state, now: h.mode
    return h


def step(h, rates=(), seconds=30, fresh=True):
    h.now += seconds
    if fresh:
        for g in h.gateways.values():
            g['last_seen'] = h.now
    if rates:
        for row, rate in zip(h.rows, rates):
            row['TX'] = int(row['TX']) + round(rate * seconds * 125000)
    h.slowdown_sample(None, h.state, h.now, h.gateways, h.health_gateways(h.gateways), h.rows)
    h.state = json.loads(json.dumps(h.state))
    return h.slowdown_report(h.state, h.now, HOST)


def train(h, rate=1.6):
    assert step(h, seconds=0)['serial'] is None
    for _ in range(3):
        assert step(h, [rate]*len(h.rows))['eligible'] == 0


def test_real_elapsed_windows_reference_quorum_and_recovery(host):
    h = host
    train(h)
    first = step(h, [.24, .3, 2], seconds=17)
    assert first['status'] == 'insufficient'
    assert first['serial'] == h.now - 17
    result = step(h, [.24, .3, 2], seconds=16)
    assert result == dict(at=h.now, serial=h.now, status='suspect', online=3, active=3,
                          eligible=3, slow=2, mbps=.3, baseline=1.6)
    assert step(h, seconds=0) == result
    h.mode = 'alert'
    assert step(h, [.59, .60, .85])['status'] == 'insufficient'
    assert step(h, [1.01, .25, 1.4])['status'] == 'normal'
    # Neither a stalled sample nor a slow single account is enough evidence.
    quiet = step(h, [.04, .20, 0])
    assert quiet['online'] == 3 and quiet['active'] == 1
    assert quiet['status'] == 'insufficient'


def test_rate_and_drop_are_both_required_and_rx_never_counts(host):
    h = host
    train(h, rate=1)
    for row in h.rows:
        row['RX'] = 999999999
    assert step(h, [.51, .51, .60])['slow'] == 0
    assert step(h, [.5, .5, .05])['status'] == 'suspect'
    assert step(h, [.049, .049, .049])['active'] == 0


def test_busy_but_normally_slow_accounts_do_not_teach_a_false_outage(host):
    h = host
    train(h, rate=.88)
    for _ in range(12):
        r = step(h, [.2, .2, .2])
        assert r['status'] == 'insufficient' and r['active'] == 3
        assert r['eligible'] == 0 and r['baseline'] is None


def test_worker_set_stable_and_one_vote_per_account_per_verified_ingress(host):
    h = host
    h.rows.extend([dict(device(h, 3), Username=h.rows[0]['Username']),
                   dict(device(h, 4), Username=h.rows[0]['Username'], IP='[::ffff:10.78.0.3]:9090'),
                   dict(device(h, 5), IP='', vhost=HOST),
                   dict(device(h, 6), IP='203.0.113.1', vhost=HOST)])
    train(h)
    r = step(h, [.2, .2, .2, 1.2, 5, 5, 5])
    assert r['online'] == 3 and r['eligible'] == 3 and r['slow'] == 2
    assert h.slowdown_report(h.state, h.now, SECOND)['online'] == 1
    del h.rows[3]
    r = step(h, [.2, .2, .2])
    assert r['active'] == 2 and r['status'] == 'insufficient'


@pytest.mark.parametrize('bad', [
    dict(ID='0'), dict(ID='99999999999'), dict(raw_connected_at=1900000000), dict(raw_connected_at=1),
    dict(TX='invalid'), dict(TX=-1), dict(TX=2**64), dict(TX=False), dict(ID='other'),
    dict(ID='321'), dict(raw_connected_at=1800000012), dict(TX=0), dict(Username='newcustomer'),
    {'Connected at': '2020-01-01 01:00'},
])
def test_invalid_or_replaced_workers_never_bridge_windows(host, bad):
    h = host
    train(h)
    h.rows[0].update(bad)
    step(h, seconds=15)
    h.rows[0]['TX'] = 80_000_000
    r = step(h, [0, .4, .4], seconds=15)
    assert r['status'] == 'insufficient' and r['active'] == 2 and r['eligible'] == 2


@pytest.mark.parametrize('reason', ['missing', 'duplicate', 'stale', 'ambiguous', 'secret', 'overflow', 'wg'])
def test_unknown_snapshot_breaks_continuity(host, reason):
    h = host
    train(h)
    assert step(h, [.2]*3)['status'] == 'suspect'
    assert h.slowdown_report(h.state, h.now + 61, HOST)['status'] == 'unknown'
    if reason == 'missing':
        h.rows = None
    elif reason == 'duplicate':
        h.rows[0]['ID'] = h.rows[1]['ID']
        h.rows[0].pop('TX')
    elif reason == 'stale':
        h.gateways['a']['last_seen'] -= 100
    elif reason == 'ambiguous':
        h.gateways['b']['hub_address'] = '10.78.0.2'
    elif reason == 'secret':
        h.SECRET_KEY.unlink()
    elif reason == 'wg':
        h.gateways['a'].update(diagnostic_at=h.now, diagnostic_checks={'wg_handshake': False})
    else:
        h.rows *= 342
    assert step(h, fresh=False)['status'] == 'unknown'
    assert not h.state.get('slowdown_data', {}).get('links', {}).get(HOST)


def test_old_occtl_minute_and_string_tx_peer_replacement_and_sampling_gaps(host):
    h = host
    for row in h.rows:
        row['Connected at'] = datetime.fromtimestamp(row.pop('raw_connected_at')).strftime('%Y-%m-%d %H:%M')
        row['TX'] = '42'
    train(h)
    assert step(h, [.2]*3)['status'] == 'suspect'
    h.gateways['a']['hub_key'] = 'B' * 43 + '='
    assert step(h, [.2]*3)['serial'] is None
    assert step(h, [.2]*3)['eligible'] == 0
    assert step(h, [.2]*3, seconds=65)['serial'] is None
    assert step(h, seconds=-1)['serial'] is None


def test_private_storage_bounded_expires_and_clears_on_disable(host):
    h = host
    train(h)
    for _ in range(24):
        step(h, [1.25]*3)
    private = h.state['slowdown_data']
    assert all(len(u['history']) == 20 for u in private['links'][HOST]['users'].values())
    encoded = json.dumps(h.state)
    for value in ('private_account', 'private_cookie', '10.78.', json.dumps(h.rows[0]['ID']),
                  str(h.rows[0]['raw_connected_at']), 'integration-secret'):
        assert value not in encoded
    for _ in range(21):
        step(h, [0]*3)
    assert step(h, [.3]*3)['eligible'] == 0
    h.rows = []
    assert step(h)['online'] == 0
    assert not h.state['slowdown_data']['links'][HOST]['users']
    h.mode = 'off'
    assert step(h)['status'] == 'unknown'
    assert h.state == {'existing': True}
