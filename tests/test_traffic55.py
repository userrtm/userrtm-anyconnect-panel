"""Authenticated WireGuard totals and opt-in speed alerts. No real network calls."""
import json
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from test_diagnostics37 import web, login, BASE, HEADERS
from test_health_dispatch53 import monitor, installed, tick, report, enable, GOOD, DOMAIN
from test_metrics54 import beat, links, peer


SPEED = {'op': 'vpn_health_speed', 'enabled': True}
URL = '/api/diagnostics/health/speed'


def test_daily_monthly_totals_cross_utc_hour_and_month_and_distinguish_zero(links):
    h = links
    h.now = int(datetime(2028, 2, 29, 23, 59, 30, tzinfo=timezone.utc).timestamp())
    start = beat(h, seconds=10, rx=10_000_000_000)['traffic']
    assert start == dict(day_bytes=None, month_bytes=None, day_seconds=0, month_seconds=0)
    # First twenty seconds fall in February, the next twenty in March.
    march = beat(h, seconds=40, rx=10_400_000_000, tx=200_000_000)['traffic']
    assert march == dict(day_bytes=300_000_000, month_bytes=300_000_000, day_seconds=20, month_seconds=20)
    # Same heartbeat, same usage. A valid zero-traffic interval has coverage.
    assert tick(h, None, seconds=10)['gateways'][0]['traffic'] == march
    march = beat(h, seconds=10, rx=10_400_000_000, tx=200_000_000)['traffic']
    assert march == dict(day_bytes=300_000_000, month_bytes=300_000_000, day_seconds=40, month_seconds=40)
    next_day = beat(h, seconds=86400, rx=11_400_000_000, tx=900_000_000)['traffic']
    assert next_day == dict(day_bytes=None, month_bytes=300_000_000, day_seconds=0, month_seconds=40)
    current = beat(h, seconds=15, rx=11_400_000_000, tx=900_000_000)['traffic']
    assert current == dict(day_bytes=0, month_bytes=300_000_000, day_seconds=15, month_seconds=55)


def test_upgrade_retains_old_hourly_bytes_once_rolls_expired_hours_to_month_and_expires(links):
    h = links
    h.now = int(datetime(2026, 12, 21, 12, tzinfo=timezone.utc).timestamp())
    with h.health_database() as (db, _):
        for hours_ago in (24 * 20, 169, 168, 167, 1, 0):
            h.health_add_hour(db, DOMAIN, h.now - hours_ago * 3600, rx=200, tx=100, seconds=120)
            h.health_add_hour(db, 'second.example.test', h.now - hours_ago * 3600, rx=2000, tx=1000, seconds=120)
    expected = dict(day_bytes=600, month_bytes=1800, day_seconds=240, month_seconds=720)
    assert report(h)['gateways'][0]['traffic'] == expected
    for _ in range(3):
        data = tick(h, None)['gateways'][0]
        assert data['traffic'] == expected
        assert len(data['history']) == 3
    with h.health_database() as (db, _):
        assert db.execute('SELECT count(*) FROM past_traffic WHERE domain=?', (DOMAIN,)).fetchone()[0] == 2
    assert tick(h, None, seconds=86400 * 10)['gateways'][0]['traffic']['month_bytes'] == 1800
    assert tick(h, None, seconds=86400)['gateways'][0]['traffic']['month_bytes'] is None
    with h.health_database() as (db, _):
        assert db.execute('SELECT count(*) FROM past_traffic').fetchone()[0] == 0


def test_repeated_out_of_order_reset_and_replaced_heartbeats_do_not_bill_spurious_bytes(links):
    h = links
    beat(h, rx=1000)
    first = beat(h, rx=2000)['traffic']
    h.peers['one']['diagnostic_at'] -= 5
    h.peers['one']['diagnostic_checks']['wg_rx'] = 1500
    assert tick(h, None, seconds=5)['gateways'][0]['traffic'] == first
    assert beat(h, rx=3000)['traffic']['month_bytes'] == 2000
    assert beat(h, rx=0)['traffic']['month_bytes'] == 2000
    h.peers['one']['hub_key'] = 'B' * 43 + '='
    assert beat(h, rx=10**11)['traffic']['month_bytes'] == 2000
    assert beat(h, rx=10**11 + 12)['traffic']['month_bytes'] == 2012


def test_request_requires_authenticated_explicit_opt_in_and_bound_chat(web, monitor):
    h = monitor
    client, visitor = login(web), login(web, name=None)
    web.helper.side_effect = h.locked_action
    post = dict(base_url=BASE, headers=HEADERS, json={'enabled': True})
    assert not report(h)['speed_enabled']
    assert visitor.post(URL, **post).status_code == 401
    assert client.get(URL, base_url=BASE).status_code == 405
    assert client.post(URL, base_url=BASE, json=post['json']).status_code == 400
    assert client.post(URL, **post).status_code == 409
    assert not enable(h)['speed_enabled']
    for malformed in (dict(SPEED, domain=DOMAIN), dict(SPEED, enabled=1), {'op': SPEED['op']}):
        with pytest.raises(ValueError, match='health_invalid'):
            h.locked_action(malformed)
    assert client.post(URL, **post).json['speed_enabled']
    assert not report(h)['recovery']['enabled']
    assert not enable(h, False)['speed_enabled']
    assert not enable(h)['speed_enabled']
    h.send_health_alerts.assert_not_called()


@pytest.fixture
def active(installed):
    h = installed
    h.now = 1796000300
    h.time = SimpleNamespace(time=lambda: h.now)
    h.peers = {'one': peer(DOMAIN, 2, h.now)}
    h.load_tunnels = lambda: {'gateways': h.peers}
    h.vpn_service_checks = lambda **kw: {'ocserv_queue': 0, 'ocserv_max_clients': 100, 'ocserv_active': True}
    h.rows = [{'State': 'connected', 'IP': '10.78.0.2:4040', 'Username': 'not-for-sharing'}]
    h.read_tunnel_sessions = lambda **kw: h.rows
    h.health_host_usage = lambda previous: (15, 25, None)
    h.save_telegram_settings({'token': '123456:' + 'T' * 33, 'chat_id': '-77', 'interval_hours': 'off'})
    h.send_health_alerts = Mock(return_value=True)
    h.health_echo = lambda ip: (5, 5)
    assert enable(h)['enabled']
    assert h.locked_action(SPEED)['speed_enabled']
    h.rx = 0
    beat(h, seconds=60)
    for _ in range(3):
        rate(h, 8)
    return h


def rate(h, mbps, *, loss=False, sample=GOOD):
    h.rx += int(mbps * 60 * 1_000_000 / 8)
    h.health_echo = lambda ip: (5, 4 if loss else 5)
    return beat(h, seconds=60, rx=h.rx, sample=sample)


def speed_sent(h):
    return [event['state'] for call in h.send_health_alerts.call_args_list
            for event in call.args[1] if event['kind'] == 'speed']


def incident(h):
    for _ in range(3):
        rate(h, 1, loss=True)
    info = report(h)
    assert any(e['kind'] == 'speed' for e in info['alerts'])
    assert any(e['kind'] == 'speed' and e['state'] == 'open' for e in info['events'])


def test_sustained_congested_drop_and_verified_recovery_no_idle_resolution_or_customer_details(active):
    h = active
    for _ in range(2):
        rate(h, 1, loss=True)
        assert not report(h)['alerts']
    rate(h, 1, loss=True)
    for _ in range(4):
        rate(h, 1, loss=True)
    assert speed_sent(h) == ['open']
    assert report(h)['alerts'][0]['kind'] == 'speed'
    for _ in range(2):
        rate(h, 0)
    assert speed_sent(h) == ['open'] and report(h)['alerts']
    rate(h, 8)
    assert report(h)['alerts']
    rate(h, 8)
    assert not report(h)['alerts']
    tick(h, None, seconds=15)
    assert speed_sent(h) == ['open', 'resolved']
    with h.health_database() as (db, state):
        report_data = h.health_report(db, state, h.now, h.health_destination(), {'one': DOMAIN})
        details = json.dumps(state) + json.dumps(report_data)
        assert report_data['speed_enabled'] and 'not-for-sharing' not in details and '10.78.' not in details


def test_second_incident_during_cooldown_does_not_send_unpaired_recovery(active):
    h = active
    for _ in range(2):
        incident(h)
        for _ in range(4):
            rate(h, 8)
        assert not report(h)['alerts']
    assert speed_sent(h) == ['open', 'resolved']
    events = [row['state'] for row in report(h)['events'] if row['kind'] == 'speed']
    assert events == ['resolved', 'open', 'resolved', 'open']


def test_delivery_failure_retries_only_with_existing_opt_in(active):
    h = active
    h.send_health_alerts.side_effect = [False, True]
    incident(h)
    assert tick(h, None, seconds=15)['delivery'] == 'failed'
    assert tick(h, None, seconds=299)['delivery'] == 'failed'
    assert tick(h, None, seconds=1)['delivery'] == 'ok'
    assert speed_sent(h) == ['open', 'open']
    assert len(report(h)['events']) == 1


@pytest.mark.parametrize('mode', ['idle', 'unchecked', 'normal', 'other_peer', 'disconnect', 'sessions',
                                   'disabled', 'stale', 'reset', 'isolated_loss'])
def test_drop_without_sustained_independent_evidence_never_alerts(active, mode):
    h = active
    if mode == 'disabled':
        assert not h.locked_action(dict(SPEED, enabled=False))['speed_enabled']
    elif mode == 'other_peer':
        h.rows[0].update(IP='10.78.0.3', vhost=DOMAIN)
    elif mode == 'sessions':
        h.rows *= 2
    elif mode == 'disconnect':
        h.rows = []
    elif mode == 'unchecked':
        h.peers['one']['diagnostic_checks'].pop('wg_handshake')
    for i in range(5):
        if mode == 'reset':
            h.rx = 0
        if mode == 'stale':
            tick(h, None, seconds=65)
        rate(h, 0 if mode == 'idle' else 1, loss=mode != 'normal' and (mode != 'isolated_loss' or i != 2))
    assert not report(h)['alerts']
    h.send_health_alerts.assert_not_called()


def test_delayed_tls_can_substitute_for_loss_and_preserves_existing_alerts(active):
    h = active
    for _ in range(3):
        rate(h, 1, sample=dict(GOOD, ms=2200))
    assert {a['kind'] for a in report(h)['alerts']} == {'speed', 'latency'}
    h.locked_action(dict(SPEED, enabled=False))
    assert {a['kind'] for a in report(h)['alerts']} == {'latency'}
    rate(h, 8)
    rate(h, 8)
    assert not speed_sent(h)
    assert [e['kind'] for call in h.send_health_alerts.call_args_list for e in call.args[1]] == ['latency', 'latency']


@pytest.mark.parametrize('change', ['disable', 'rotate', 'peer', 'stop_all'])
def test_pending_alarm_cancelled_on_permission_or_identity_change(active, change):
    h = active
    incident(h)
    if change == 'rotate':
        h.save_telegram_settings({**h.telegram_settings(), 'chat_id': '-88'})
    elif change == 'disable':
        h.locked_action(dict(SPEED, enabled=False))
    elif change == 'peer':
        h.peers['one']['hub_key'] = 'B' * 43 + '='
    else:
        enable(h, False)
    tick(h, None, seconds=15)
    data = report(h)
    assert not data['alerts'] and data['speed_enabled'] is (change == 'peer')
    h.send_health_alerts.assert_not_called()


def test_telegram_speed_message_uses_only_allowlisted_label_timestamp_and_domain(installed):
    h = installed
    payload = dict(kind='speed', domain=DOMAIN, state='open', at=1796000300,
                   private='not-for-sharing', raw='10.78.0.2')
    message = h._health_message([payload, dict(payload, state='resolved')])
    assert 'hız düşüşü' in message and 'Düzeldi' in message and DOMAIN in message
    assert 'not-for-sharing' not in message and '10.78.' not in message


def test_delay_correlates_with_same_probe_loss_not_an_unrelated_earlier_sample(active):
    h = active
    rate(h, 6, loss=True, sample=dict(GOOD, ms=2100))
    assert report(h)['gateways'][0]['delay']['reason'] == 'loss'
    rate(h, 6, loss=False, sample=dict(GOOD, ms=2400))
    assert report(h)['gateways'][0]['delay']['reason'] == 'unknown'
