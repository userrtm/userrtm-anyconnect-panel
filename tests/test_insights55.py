"""Use the timer, SQLite report and authenticated dashboard without network calls."""
import json

import pytest

from test_diagnostics37 import web, login, BASE
from test_health_dispatch53 import monitor, installed, report, tick, GOOD, BAD, DOMAIN

SLOW = dict(GOOD, ms=2000)
RETRY = dict(GOOD, ms=62, attempts=2)
SECOND = dict(SLOW, domain='second.example.test', gateway='two')
LOAD = dict(sessions=20, other=0, limit=100, cpu=15, ram=25, service=True, queue=0)


def delay(data):
    return data['gateways'][0]['delay']


def test_empty_history_and_partial_inventory_do_not_imply_idle_capacity(monitor):
    h = monitor
    unknown = dict(remaining=None, peak_24h=None, predicted_30m=None, level='unknown', samples=0)
    assert report(h)['capacity'] == unknown
    assert delay(report(h)) == dict(reason='unknown', slow_count=0, peak_ms=None, last_at=None)
    h.health_metrics = lambda: dict(LOAD, other=None)
    partial = tick(h, GOOD)
    assert partial['capacity'] == unknown
    assert delay(partial) == dict(reason='ok', slow_count=0, peak_ms=50, last_at=None)
    h.health_metrics = lambda: dict(LOAD, sessions=0)
    idle = tick(h, BAD)
    assert idle['capacity'] == dict(remaining=100, peak_24h=0, predicted_30m=None, level='normal', samples=1)
    assert delay(idle) == dict(reason='local_tls', slow_count=1, peak_ms=50, last_at=h.now)


@pytest.mark.parametrize('metrics,level,remaining', [
    ({'sessions': 78, 'other': 1}, 'normal', 21),
    ({'sessions': 78, 'other': 2}, 'busy', 20),
    ({'sessions': 94, 'other': 1}, 'critical', 5),
    ({'sessions': 101}, 'critical', 0),
    ({'cpu': 95}, 'critical', 80),
    ({'ram': 80}, 'busy', 80),
    ({'queue': 8}, 'busy', 80),
    ({'limit': 0}, 'unknown', None),
    ({'limit': None}, 'unknown', None),
    ({'service': False}, 'unknown', None),
    ({'service': None}, 'unknown', None),
    ({'sessions': None}, 'unknown', None),
])
def test_resource_pressure_and_shared_slot_thresholds(monitor, metrics, level, remaining):
    h = monitor
    with h.health_database() as (db, _):
        h.record_health_load(db, h.now, dict(LOAD, **metrics))
    data = report(h)['capacity']
    assert (data['level'], data['remaining'], data['predicted_30m']) == (level, remaining, None)


def history(h, start=20, change=0, omit=(), modifications=None):
    """Five readings per five-minute bucket, oldest bucket first."""
    with h.health_database() as (db, _):
        for age in range(1740, -1, -60):
            if age not in omit:
                values = dict(LOAD, sessions=start + change * (5 - age // 300))
                values.update((modifications or {}).get(age, {}))
                h.record_health_load(db, h.now - age, values)


@pytest.mark.parametrize('start,change,forecast', [(10, 2, 33), (25, 0, 25), (30, -4, 0)])
def test_forecast_uses_six_equal_weight_buckets_and_clamps_decline(monitor, start, change, forecast):
    h = monitor
    history(h, start, change, omit=(1560, 1680, 60))
    data = report(h)['capacity']
    assert data == dict(samples=27, remaining=100 - (start + 5 * change), level='normal',
                        peak_24h=max(start, start + 5 * change), predicted_30m=forecast)


@pytest.mark.parametrize('changes', [
    {900: {'service': False}}, {900: {'service': None}}, {900: {'other': None}},
    {900: {'limit': 64}}, {900: {'sessions': True}}, {900: {'sessions': -1}},
    {900: {'other': 10**7 + 1}}, {0: {'limit': 0}}, {0: {'sessions': None}},
])
def test_missing_or_changed_history_suppresses_forecast(monitor, changes):
    h = monitor
    history(h, modifications=changes)
    data = report(h)['capacity']
    assert data['predicted_30m'] is None
    if 0 in changes:
        assert data['level'] == 'unknown' and data['remaining'] is None


@pytest.mark.parametrize('gap', ['oldest', 'middle', 'stale', 'sparse'])
def test_no_prediction_through_unobserved_periods(monitor, gap):
    h = monitor
    with h.health_database() as (db, _):
        for age in range(1770, -1, -30):
            if ((gap == 'oldest' and age > 1590) or (gap == 'middle' and 510 <= age <= 660)
                    or (gap == 'stale' and age < 210)
                    or (gap == 'sparse' and 900 <= age < 1200 and age not in (960, 1080))):
                continue
            h.record_health_load(db, h.now - age, LOAD)
    data = report(h)['capacity']
    assert data['predicted_30m'] is None
    if gap == 'stale':
        assert (data['remaining'], data['level'], data['peak_24h']) == (None, 'unknown', 20)


def test_24_hour_cutoff_prunes_historical_evidence_and_excludes_future_samples(monitor):
    h = monitor
    h.health_metrics = lambda: dict(LOAD, sessions=92)
    original = tick(h, RETRY)
    observed = h.now
    assert delay(original)['reason'] == 'capacity'
    h.health_metrics = lambda: dict(LOAD, sessions=10)
    h.now += 86400 - 1
    before = report(h)
    assert delay(before)['reason'] == 'capacity'
    assert before['capacity']['peak_24h'] == 92 and before['capacity']['remaining'] is None
    h.now += 1
    with h.health_database() as (db, _):
        db.execute('INSERT INTO load_history(at,workers,active) VALUES(?,?,1)', (h.now + 1, 200))
        db.execute('INSERT INTO delay_links(domain,at) VALUES(?,?)', (DOMAIN, h.now + 1))
    cutoff = report(h)
    assert not delay(cutoff)['slow_count'] and cutoff['capacity']['peak_24h'] is None
    assert tick(h, GOOD, seconds=0)['capacity']['peak_24h'] == 10
    with h.health_database() as (db, _):
        assert db.execute('SELECT count(*) FROM delay_links').fetchone()[0] == 0
        assert [x[0] for x in db.execute('SELECT at FROM load_history')] == [observed + 86400]


def test_shared_delay_same_tick_dedup_and_private_authenticated_report(monitor, web):
    h = monitor
    registry = h.load_tunnels()
    registry['gateways']['two'] = dict(hub_key='fixture', desired={'domain': SECOND['domain']})
    h.load_tunnels = lambda: registry
    h.health_metrics = lambda: dict(LOAD, _peers={'10.78.0.4': 20})
    h.record_vpn_health([SLOW, SLOW, SECOND])
    web.helper.side_effect = h.locked_action
    url = '/api/diagnostics/health'
    assert login(web, name=None).get(url, base_url=BASE).status_code == 401
    response = login(web).get(url, base_url=BASE)
    assert response.status_code == 200 and response.cache_control.no_store
    assert response.json['capacity']['samples'] == 1
    for row in response.json['gateways']:
        assert row['delay'] == dict(last_at=h.now, slow_count=1, peak_ms=2000, reason='multiple')
    assert '_peers' not in response.text and '10.78.0.4' not in response.text
    with h.health_database() as (db, state):
        assert '10.78.0.4' not in json.dumps(state)
        assert db.execute('SELECT count(*) FROM load_history').fetchone()[0] == 1
    assert delay(tick(h, RETRY))['reason'] == 'retry'  # other gateway was slow earlier
    h.send_health_alerts.assert_not_called()


@pytest.mark.parametrize('sample,reason', [
    (dict(BAD, error='public_expired'), 'certificate'),
    (dict(BAD, error='public_name'), 'certificate'),
    (dict(BAD, local='cert'), 'certificate'),
    (dict(BAD, error='dns'), 'dns'),
    (dict(BAD, error='wireguard'), 'wireguard'),
    (dict(BAD, error='public_tcp', local='ok'), 'external'),
    (dict(BAD, error='stale', local=None), 'ok'),
    (dict(BAD, local='tls'), 'local_tls'),
    (RETRY, 'retry'),
    (SLOW, 'unknown'),
])
def test_later_busy_host_does_not_explain_a_past_incident(monitor, sample, reason):
    h = monitor
    tick(h, sample)
    incident = h.now
    h.health_metrics = lambda: dict(LOAD, sessions=95, queue=10)
    h.health_host_usage = lambda previous: (96, 95, None)
    result = tick(h, dict(GOOD, ms=1999))
    # A missing heartbeat has its own incident and supplies no latency measurement.
    measured = sample.get('error') != 'stale'
    assert delay(result) == dict(last_at=incident if measured else None, reason=reason, slow_count=int(measured),
                                 peak_ms=2000 if sample == SLOW else 1999)
    assert not result['recovery']['enabled']


@pytest.mark.parametrize('age,loss,reason', [(0, 20, 'loss'), (90, 20, 'loss'), (91, 20, 'unknown'),
                                              (-1, 20, 'unknown'), (0, 0, 'unknown')])
def test_only_contemporaneous_loss_evidence_counts(monitor, age, loss, reason):
    h = monitor
    with h.health_database() as (db, state):
        state['links'] = {DOMAIN: dict(identity='test', loss_at=h.now - age, loss_pct=loss)}
    tick(h, SLOW, seconds=0)
    assert delay(tick(h, GOOD))['reason'] == reason


@pytest.mark.parametrize('snapshot,reason', [
    ({'sessions': 79, 'other': 1, 'limit': 100}, 'capacity'),
    ({'queue': 8, 'cpu': 100}, 'queue'), ({'ram': 90}, 'load'),
    ({'sessions': 99, 'limit': 100}, 'unknown'), ({}, 'unknown'),
])
def test_upgrade_reads_legacy_event_snapshot_without_fabricating_a_load_series(monitor, snapshot, reason):
    h = monitor
    with h.health_database() as (db, _):
        db.execute('DROP TABLE load_history')
        db.execute('DROP TABLE delay_links')
        db.execute('INSERT INTO samples VALUES(?,?,?,?,?,?,?)', (h.now, DOMAIN, 6282, 1, None, None, None))
        if snapshot:
            event = dict(snapshot, domain=DOMAIN, kind='latency', state='observed', at=h.now)
            db.execute('INSERT INTO events(at,data,pending) VALUES(?,?,0)', (h.now, json.dumps(event)))
    data = report(h)
    assert delay(data) == dict(last_at=h.now, slow_count=1, peak_ms=6282, reason=reason)
    assert data['capacity'] == dict(samples=0, remaining=None, peak_24h=None, predicted_30m=None, level='unknown')
    assert delay(tick(h, GOOD))['reason'] == reason
