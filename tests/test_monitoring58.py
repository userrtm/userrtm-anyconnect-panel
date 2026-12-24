"""Upgrade, authentication and notifications for aggregate tunnel history."""
import json
import time

import pytest

from test_diagnostics37 import web, login, BASE, HEADERS
from test_health_dispatch53 import monitor, installed, tick, report, GOOD, BAD, DOMAIN, enable, batches
from test_metrics54 import links, beat, peer
from test_monitoring57 import set_mode, prepare, ENDPOINT
from test_slowdown57 import device
from test_traffic55 import active, rate

READ = ENDPOINT + 'slowdown-history'
CHANGE = ENDPOINT + 'sensitivity'
SECOND = 'two.example.test'


def history(h, domain=DOMAIN, **kw):
    return h.locked_action(dict(op='vpn_health_history', domain=domain, **kw))


def change(h, minimum=2, domain=DOMAIN):
    return h.locked_action(dict(op='vpn_health_sensitivity', domain=domain, minimum=minimum))


def test_history_and_policy_are_admin_https_only_with_strict_fields(links, web):
    h = links
    client, guest = login(web), login(web, name=None)
    secure = dict(base_url=BASE, headers=HEADERS)
    body = dict(domain=DOMAIN, minimum=2)
    for path, method, kwargs in [(READ, 'GET', dict(query_string={'domain': DOMAIN})),
                                 (CHANGE, 'POST', dict(json=body))]:
        assert guest.open(path, method=method, **kwargs, **secure).status_code == 401
        assert client.open(path, method=method, base_url=BASE.replace('https:', 'http:'),
                           headers=HEADERS, **kwargs).status_code == 403
    assert client.post(CHANGE, json=body, base_url=BASE).status_code == 400
    assert client.get(CHANGE, **secure).status_code == 405
    assert client.post(READ, **secure).status_code == 405
    assert client.post(CHANGE + '?extra=1', json=body, **secure).status_code == 400
    for raw in ['{"domain":"x.test","minimum":2,"minimum":3}', '{"minimum":2}',
                '{"domain":"x.test","minimum":true}', '{"minimum":2.0,"domain":"x.test"}',
                '{"domain":"x.test","minimum":2,"op":"vpn_health"}',
                '{"domain":"x.test","minimum":{"minimum":2}}', 'null', '[]']:
        assert client.post(CHANGE, content_type='application/json', data=raw, **secure).status_code == 400
    for query in ['', '?domain=x.test&domain=x.test', '?domain=x.test&before=4&before=5',
                  '?domain=x.test&minimum=2', '?domain=x.test&before=-1', '?domain=x.test&before=1234567890123']:
        assert client.get(READ + query, **secure).status_code == 400
    web.helper.assert_not_called()
    web.helper.side_effect = h.locked_action
    reply = client.post(CHANGE, json=body, **secure)
    assert reply.status_code == 200 and reply.json['gateways'][0]['minimum'] == 2
    assert reply.json['slowdown']['history'] and reply.json['slowdown']['mode'] == 'off'
    response = client.get(READ, query_string=dict(domain=DOMAIN, before=h.now), **secure)
    assert response.status_code == 200 and 'no-store' in response.headers['Cache-Control']
    assert len(response.json['hours']) == 24 and not response.json['total']
    assert not batches(h)


@pytest.mark.parametrize('bad', ['x', 'stranger.example.test', '127.0.0.1', '', DOMAIN+' ', None, {},
                                 DOMAIN.upper(), 'https://'+DOMAIN, 'x.invalid\n'])
def test_unregistered_or_malformed_domains_are_rejected(links, web, bad):
    h = links
    with pytest.raises(ValueError, match='health_invalid'):
        change(h, 2, bad)
    with pytest.raises(ValueError, match='health_invalid'):
        history(h, bad)
    client = login(web)
    web.helper.side_effect = h.locked_action
    assert client.post(CHANGE, base_url=BASE, headers=HEADERS,
                       json=dict(domain=bad, minimum=2)).status_code == 400
    assert report(h)['gateways'][0]['minimum'] == 3


@pytest.mark.parametrize('bad', [True, 1, 4, '2', 2.0, {}, None])
def test_privileged_validation(links, bad):
    with pytest.raises(ValueError, match='health_invalid'):
        change(links, bad)
    with pytest.raises(ValueError, match='health_invalid'):
        history(links, before=bad if type(bad) is not int else -1)


def test_upgrade_preserves_observation_deadline_and_does_not_invent_legacy_incidents(links):
    h = links
    transfer = prepare(h)
    original = set_mode(h, 'observe', minutes=1440)
    with h.health_database() as (db, state):
        db.execute('DROP TABLE slowdown_windows')
        state['slowdown'].update(windows=31, suspects=2)
    assert history(h)['total'] == 0
    transfer(0, 0)
    for _ in range(3):
        transfer()
    for _ in range(3):
        transfer(.24)
    status = report(h)['slowdown']
    assert status['until'] == original['until'] and status['windows'] == 34 and status['suspects'] == 5
    assert not batches(h)
    data = history(h)
    assert data['total'] == 3 and data['next_before'] is None
    assert data['hours'][-1]['count'] == 6 and data['hours'][-1]['eligible_count'] == 3
    assert data['suspects'][0] == dict(at=h.now, eligible=3, slow=3, active=3, mbps=.24, baseline=2, minimum=3)
    assert history(h, before=h.now)['suspects'] == data['suspects'][1:]
    assert 'private_account_' not in json.dumps(data) and '10.78.' not in json.dumps(data)
    until = change(h)['slowdown']['until']
    assert until == original['until'] and history(h) == data
    set_mode(h, 'off')
    assert history(h) == data
    tick(h, None, seconds=86400)
    assert not history(h)['total']
    with h.health_database() as (db, state):
        assert not db.execute('SELECT 1 FROM slowdown_windows').fetchone()


def test_sensitive_mode_compares_two_accounts_in_one_tunnel_never_just_one(links):
    h = links
    h.peers['two'] = peer(SECOND, 3, h.now)
    rows = [dict(device(h, n), IP=f'10.78.0.{2+n//2}:4040') for n in range(4)]
    def snapshot():
        m = h.HealthMetrics(queue=0, limit=100, sessions=4, other=0, service=True)
        m.inventory = rows
        return m
    def advance(rates):
        for row, speed in zip(rows, rates):
            row['TX'] += round(speed * 30 * 125000)
        h.peers['two']['last_seen'] = h.now+30
        beat(h, seconds=30)
        return report(h)
    h.health_metrics = snapshot
    enable(h)
    set_mode(h, 'alert')
    reply = change(h)
    assert [g['minimum'] for g in reply['gateways']] == [2, 3]
    assert not reply['recovery']['enabled'] and not reply['panel_watch']['enabled']
    for _ in range(6):
        advance([2]*4)
    for _ in range(3):
        advance([.24, 2, .24, .24])
    assert not batches(h)
    for _ in range(3):
        reply = advance([.24]*4)
    assert batches(h) == [['open']]
    assert history(h)['total'] == 3 and history(h, SECOND)['total'] == 0
    assert history(h)['suspects'][0]['minimum'] == 2
    assert reply['alerts'][0]['domain'] == DOMAIN
    opened = h.send_health_alerts.call_args.args[1]
    for _ in range(2):
        advance([2]*4)
    assert batches(h) == [['open'], ['resolved']]
    h.time = time
    message = h._health_message(opened)
    assert '2/2' in message and '2.00 Mbps' in message and '0.24 Mbps' in message and 'Hassas' in message
    assert 'private' not in message and SECOND not in message
    assert h._health_message([dict(opened[0], minimum=3)]) is None
    assert h._health_message([dict(opened[0], minimum=True)]) is None


def test_new_policy_resets_pending_votes_reuses_reference_and_never_resets_timer(links):
    h = links
    transfer = prepare(h)
    set_mode(h, 'alert')
    for s in [2, 2, 2, 2, .4, .4]:
        transfer(s)
    assert not batches(h)
    change(h)
    assert transfer(.4)['serial'] is None
    for _ in range(2):
        assert transfer(.4)['eligible'] == 3
    assert not batches(h)
    change(h)  # Reconfirming an unchanged policy cannot reset the streak.
    transfer(.4)
    assert batches(h) == [['open']]
    change(h, 3)
    assert report(h)['alerts'] and not report(h)['slowdown']['until']
    transfer()
    transfer()
    transfer()
    assert batches(h) == [['open'], ['resolved']]


def test_replacement_or_duplicate_cannot_inherit_sensitivity_or_history(links):
    h = links
    transfer = prepare(h)
    change(h)
    set_mode(h, 'observe', minutes=7)
    for s in [2, 2, 2, 2, .4]:
        transfer(s)
    assert history(h)['total'] == 1
    h.peers['one']['hub_key'] = 'Z' * 43 + '='
    assert not history(h)['total']
    g = report(h)['gateways'][0]
    assert g['minimum'] == 3 and g['slowdown']['status'] == 'unknown'
    transfer()
    h.peers['two'] = peer(DOMAIN, 3, h.now)
    with pytest.raises(ValueError):
        change(h)
    assert report(h)['gateways'][0]['minimum'] is None


@pytest.mark.parametrize('code', ['temporary', 'resolver', 'not_found', 'empty', 'ipv4_mismatch', 'ipv6', 'multiple'])
def test_safe_dns_reason_reaches_latest_event_delay_and_telegram(monitor, code):
    h = monitor
    enable(h)
    fault = dict(BAD, error='dns', local=None, dns_reason=code)
    tick(h, fault)
    second = tick(h, fault)
    assert second['events'][0]['dns_reason'] == second['gateways'][0]['dns_reason'] == code
    opened = h.send_health_alerts.call_args.args[1]
    ok = tick(h, GOOD)
    assert 'dns_reason' not in ok['gateways'][0] and ok['gateways'][0]['delay']['dns_reason'] == code
    tick(h, GOOD)
    assert batches(h) == [['open'], ['resolved']]
    h.time = time
    assert h.DNS_REASONS[code] in h._health_message(opened)


def test_private_resolver_output_never_recorded(monitor):
    h = monitor
    for raw in ['private 192.0.2.9', {'name': 'private'}, ['resolver'], True]:
        reply = tick(h, dict(BAD, error='dns', dns_reason=raw))
        assert 'dns_reason' not in json.dumps(reply) and 'private' not in json.dumps(reply)
    assert b'private' not in h.HEALTH_DB.read_bytes()


def test_link_congestion_uses_total_rate_and_session_count_only(active):
    h = active
    for _ in range(3):
        rate(h, 1, loss=True)
    # Loss probes finish outside the sampling lock, the next tick dispatches their events.
    tick(h, None, seconds=15)
    opened = h.send_health_alerts.call_args.args[1]
    h.time = time
    msg = h._health_message(opened)
    assert '8.00 Mbps' in msg and '1.00 Mbps' in msg and '1 açık oturum' in msg
    assert 'not-for-sharing' not in msg and '10.78.' not in msg
