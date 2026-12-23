"""Public and privileged API, DB state across ticks and end-to-end Telegram decisions."""
import json
import time

import pytest

from test_diagnostics37 import web, login, BASE, HEADERS
from test_health_dispatch53 import enable, report, monitor, tick, GOOD, BAD, DOMAIN, batches, installed
from test_metrics54 import links, beat
from test_slowdown57 import device

ENDPOINT = '/api/diagnostics/health/'
OP = 'vpn_health_slowdown'


def set_mode(h, mode, **fields):
    return h.locked_action(dict(op=OP, mode=mode, **fields))['slowdown']


@pytest.mark.parametrize('bad', [
    {}, {'mode': 'alert', 'minutes': 1}, {'mode': 'off', 'enabled': True}, {'mode': 'observe'},
    {'mode': ['observe']}, {'mode': 'unknown'}, {'mode': 'observe', 'minutes': False},
    *[dict(mode='observe', minutes=m) for m in (0, -1, 525601, 1.0, '60', True, None, {})]
])
def test_invalid_schedules_have_no_side_effects(monitor, web, bad):
    with pytest.raises(ValueError, match='health_invalid'):
        monitor.locked_action(dict(op=OP, **bad))
    reply = login(web).post(ENDPOINT+'slowdown', base_url=BASE, headers=HEADERS, json=bad)
    assert reply.status_code == 400
    web.helper.assert_not_called()


@pytest.mark.parametrize('path,body', [('slowdown', dict(mode='observe', minutes=1440)),
                                       ('panel-watch', dict(enabled=True))])
def test_admin_only_https_csrf_strict_shape(web, monitor, path, body):
    path = ENDPOINT + path
    client = login(web)
    visitor = login(web, name=None)
    assert visitor.post(path, base_url=BASE, headers=HEADERS, json=body).status_code == 401
    assert client.post(path, base_url=BASE.replace('https:', 'http:'), headers=HEADERS, json=body).status_code == 403
    assert client.post(path, base_url=BASE, json=body).status_code == 400
    assert client.post(path+'?chat=5', base_url=BASE, json=body, headers=HEADERS).status_code == 400
    for data in ['{"mode":"off","mode":"alert"}', '{"enabled":true,"enabled":false}', '{"enabled":1}',
                 '{"op":"vpn_health_recovery","enabled":true}', '[]', '{}', '{"mode":{"mode":"off"}}']:
        assert client.post(path, base_url=BASE, headers=HEADERS, content_type='application/json', data=data).status_code == 400
    web.helper.assert_not_called()
    web.helper.side_effect = monitor.locked_action
    reply = client.post(path, base_url=BASE, headers=HEADERS, json=body)
    assert reply.status_code == 200 and not reply.json['recovery']['enabled']
    assert reply.json['panel_watch']['enabled'] == path.endswith('panel-watch')
    assert (reply.json['slowdown']['mode'] == 'observe') == path.endswith('slowdown')
    assert 'no-store' in reply.headers['Cache-Control']


def test_duration_survives_reload_restarts_expires_and_can_be_stopped(monitor):
    h = monitor
    assert report(h)['slowdown']['mode'] == 'off'
    enable(h)
    start = set_mode(h, 'observe', minutes=1440)
    assert start['until'] == h.now + 86400 and not start['notify']
    h.now += 86399
    assert report(h)['slowdown'] == start
    h.now += 1
    assert report(h)['slowdown']['mode'] == 'alert'
    assert report(h)['slowdown']['notify']
    assert tick(h, None)['slowdown']['mode'] == 'alert'
    assert set_mode(h, 'observe', minutes=525600)['until'] == h.now + 31536000
    h.now += 1000
    assert set_mode(h, 'observe', minutes=1)['until'] == h.now + 60
    assert set_mode(h, 'alert')['until'] is None
    assert set_mode(h, 'off')['mode'] == 'off'
    assert tick(h, None, seconds=1000)['slowdown']['mode'] == 'off'
    assert report(h)['enabled'] and not report(h)['recovery']['enabled']
    h.send_health_alerts.assert_not_called()


def prepare(h):
    rows = [device(h, n) for n in range(3)]
    def snapshot():
        metrics = h.HealthMetrics(queue=0, limit=100, sessions=3, other=0, service=True)
        metrics.inventory = rows
        return metrics
    h.health_metrics = snapshot
    enable(h)

    def transfer(speed=2, seconds=30):
        for row in rows:
            row['TX'] += round(speed * seconds * 125000)
        return beat(h, seconds=seconds)['slowdown']
    return transfer


def test_observation_is_silent_and_requires_three_new_votes_after_cutoff(links):
    h = links
    transfer = prepare(h)
    set_mode(h, 'observe', minutes=3)
    transfer(0, 0)
    for _ in range(3):
        transfer()
    for _ in range(3):
        assert transfer(.24)['status'] == 'suspect'
    config = report(h)['slowdown']
    assert config['mode'] == 'alert' and config['windows'] == 3 and config['suspects'] == 3
    for _ in range(5):
        transfer(.24, 15)
    assert not report(h)['alerts']
    h.send_health_alerts.assert_not_called()
    transfer(.24, 15)
    assert batches(h) == [['open']]
    events = h.send_health_alerts.call_args.args[1]
    h.time = time
    message = h._health_message(events)
    assert DOMAIN in message and '3/3' in message and '0.24' in message and '2.00' in message
    assert 'şüphesi' in message and 'DPI' not in message and 'yavaş' in message
    assert '2 tünel' in h._health_message(events + [dict(events[0], domain='second.example.test')])
    assert h._health_message([dict(events[0], mbps='not public')]) is None
    for private in ('private_account_', 'private_cookie', '10000000', '10.78.0.2'):
        assert private not in message and private not in json.dumps(config)
        assert private.encode() not in h.HEALTH_DB.read_bytes()


def test_no_idle_recovery_and_no_replay_after_off(links):
    h = links
    transfer = prepare(h)
    set_mode(h, 'alert')
    for speed in [2, 2, 2, 2, .5, .5, 0, .5, .5]:
        transfer(speed)
    assert not batches(h)
    transfer(.5)
    assert batches(h) == [['open']]
    for speed in [0, 0, 2, 0, 2]:
        transfer(speed)
    assert report(h)['alerts'] and batches(h) == [['open']]
    transfer()
    assert batches(h) == [['open'], ['resolved']]
    h.now += 1000
    h.send_health_alerts.return_value = False
    for speed in [2, 2, 2, 2, .5, .5, .5]:
        transfer(speed)
    assert batches(h)[-1] == ['open'] and report(h)['delivery'] == 'failed'
    set_mode(h, 'off')
    with h.health_database() as (db, state):
        assert 'slowdown_data' not in state
        assert not db.execute('SELECT 1 FROM events WHERE pending=1').fetchone()
    transfer(2, 360)
    assert len(batches(h)) == 3 and not report(h)['alerts']


def test_destination_change_or_replaced_peer_cannot_inherit_votes(links):
    h = links
    transfer = prepare(h)
    set_mode(h, 'alert')
    for speed in [2, 2, 2, 2, .4, .4]:
        transfer(speed)
    h.peers['one']['hub_key'] = 'Z' * 43 + '='
    assert not transfer(.4)['eligible']
    assert not batches(h)
    h.health_destination = lambda: 'other-chat'
    transfer(.4)
    assert report(h)['slowdown']['mode'] == 'off' and not report(h)['enabled']


def test_four_missing_reports_are_one_sync_incident_not_four_vpn_failures(monitor):
    h = monitor
    new = {str(n): {'hub_key': 'x', 'desired': {'domain': f'site{n}.example.test'}} for n in range(4)}
    h.load_tunnels = lambda: {'gateways': new}
    enable(h)
    def sample(stale, keys='0123'):
        h.now += 30
        h.record_vpn_health([dict(GOOD, gateway=k, domain=new[k]['desired']['domain'],
                                  error='stale' if stale else None) for k in keys])
    sample(True)
    sample(True)
    result = report(h)
    assert batches(h) == [['open']]
    assert [a['kind'] for a in result['alerts']] == ['panel_sync']
    assert all(not g['checks'] and not g['failures'] and not g['delay']['slow_count'] for g in result['gateways'])
    event = result['events'][0]
    assert event['affected'] == 4
    sample(False, '012')
    sample(False, '012')
    sample(False, '3')
    assert report(h)['alerts'] and batches(h) == [['open']]
    sample(False)
    assert batches(h) == [['open'], ['resolved']]
    h.time = time
    text = h._health_message([event])
    assert '4 tünel' in text and 'VPN girişi' not in text and 'site3.example.test' in text


def test_stale_cannot_clear_a_real_gateway_failure(monitor):
    h = monitor
    enable(h)
    for reading in [BAD, BAD, GOOD, dict(BAD, error='stale'), GOOD]:
        tick(h, reading)
    assert batches(h) == [['open']] and report(h)['alerts'][0]['kind'] == 'gateway'
    tick(h, GOOD)
    assert batches(h) == [['open'], ['resolved']]


def test_web_alert_uses_unique_local_results_and_toggle_keeps_latch(monitor):
    h = monitor
    enable(h)
    def probe(status):
        with h.health_database() as (_, state):
            state['panel_watch'] = dict(status=status, at=h.now, identity='internal', count=2,
                                        latched=True, attempt=h.now-300)
    for _ in range(2):
        probe('timeout')
        tick(h, GOOD, 15)
        tick(h, GOOD, 15)
    assert not batches(h)
    probe('timeout')
    assert tick(h, GOOD, 15)['alerts'][0]['kind'] == 'panel_web'
    on = h.locked_action(dict(op='vpn_health_panel_watch', enabled=True))
    assert on['panel_watch']['enabled'] and not on['recovery']['enabled']
    assert 'internal' not in json.dumps(on)
    with h.health_database() as (_, state):
        assert state['panel_watch']['latched'] and not state['panel_watch']['count']
        assert state['panel_watch_epoch'] == 1
    for _ in range(2):
        probe('ok')
        tick(h, GOOD, 15)
    assert batches(h) == [['open'], ['resolved']]


def test_migration_suppresses_stale_legacy_pair_but_keeps_history(monitor):
    h = monitor
    enable(h)
    with h.health_database() as (db, state):
        state['tracks'] = {'gateway:' + DOMAIN: dict(kind='gateway', domain=DOMAIN, at=h.now, since=h.now, paired=True)}
        for age, phase in [(120, 'open'), (90, 'resolved'), (0, 'open')]:
            data = dict(at=h.now-age, kind='gateway', domain=DOMAIN, state=phase,
                        reason='stale' if phase == 'open' else None)
            db.execute('INSERT INTO events(at,data,pending) VALUES(?,?,1)', (data['at'], json.dumps(data)))
    tick(h, GOOD)
    after = tick(h, GOOD)
    assert not batches(h) and not after['alerts'] and len(after['events']) == 3


def test_new_destination_gets_only_fresh_votes(links):
    h = links
    transfer = prepare(h)
    enable(h, False)
    set_mode(h, 'alert')
    for speed in [2, 2, 2, 2, .4, .4, .4]:
        transfer(speed)
    assert not batches(h) and report(h)['alerts']
    enable(h)
    for _ in range(2):
        transfer(.4)
    assert not batches(h)
    transfer(.4)
    assert batches(h) == [['open']]
