"""Health history uses actual helper dispatch and a private, isolated database."""
import json
import sqlite3

import pytest

from test_diagnostics37 import web, login, BASE, HEADERS
from test_health_dispatch53 import monitor, installed, tick, report, GOOD, BAD, DOMAIN

GET = '/api/diagnostics/health'
SET = GET + '/telegram'


def test_admin_https_csrf_and_exact_shapes(web, monitor):
    client = login(web)
    visitor = login(web, name=None)
    values = {'json': {'enabled': True}, 'headers': HEADERS}
    assert visitor.get(GET, base_url=BASE).status_code == 401
    assert visitor.post(SET, base_url=BASE, **values).status_code == 401
    assert client.get(GET, base_url=BASE.replace('https:', 'http:')).status_code == 403
    assert client.post(SET, base_url=BASE.replace('https:', 'http:'), **values).status_code == 403
    assert client.post(SET, base_url=BASE, json={'enabled': True}).status_code == 400
    assert client.get(SET, base_url=BASE).status_code == 405
    assert client.post(GET, base_url=BASE, **values).status_code == 405
    assert client.post(SET+'?chat=4', base_url=BASE, **values).status_code == 400
    for data in ['[]', '{}', 'true', '{"enabled":true,"enabled":false}', '{"enabled":true,"op":"expire"}',
                 '{"enabled":"1"}', '{"enabled":1}', '{"enabled":null}', '{"enabled":false}' + ' '*65]:
        response = client.post(SET, base_url=BASE, headers=HEADERS, content_type='application/json', data=data)
        assert response.status_code == 400 and response.json['code'] == 'health_invalid'
    web.helper.assert_not_called()
    web.helper.side_effect = monitor.locked_action
    initial = client.get(GET, base_url=BASE)
    assert initial.status_code == 200 and not initial.json['enabled']
    assert initial.json['gateways'][0]['at'] is None
    assert 'no-store' in initial.headers['Cache-Control']
    response = client.post(SET, base_url=BASE, **values)
    assert response.status_code == 200 and response.json['enabled']
    assert monitor.health_destination().encode() not in response.data
    assert b'chat_id' not in response.data and b'123456:' not in response.data
    assert not client.post(SET, base_url=BASE, headers=HEADERS, json={'enabled': False}).json['enabled']
    monitor.send_health_alerts.assert_not_called()


@pytest.mark.parametrize('message,status', [('health_telegram_required', 409), ('private', 503)])
def test_helper_failures_are_redacted(web, message, status):
    web.helper.side_effect = RuntimeError(message)
    reply = login(web).post(SET, base_url=BASE, headers=HEADERS, json={'enabled': True})
    assert reply.status_code == status and b'private' not in reply.data


def test_limits_snapshot_and_recovery(monitor):
    h = monitor
    baseline = h.health_metrics
    usage = h.health_host_usage
    h.health_metrics = lambda: dict(queue=8, limit=100, sessions=78, other=2, service=False)
    h.health_host_usage = lambda prev: (90, 91, None)
    assert not tick(h, GOOD)['alerts']
    assert {a['kind'] for a in tick(h, GOOD)['alerts']} == {'sessions', 'queue', 'service'}
    critical = tick(h, GOOD)
    assert {a['kind'] for a in critical['alerts']} == {'sessions','queue','service','cpu','ram'}
    assert critical['events'][0]['queue'] == 8 and critical['events'][0]['other'] == 2
    h.health_metrics = lambda: dict.fromkeys(('queue','limit','sessions','other','service'))
    h.health_host_usage = lambda prev: (None, None, None)
    assert len(tick(h, None)['alerts']) == 5
    h.health_metrics = baseline
    h.health_host_usage = usage
    assert tick(h, GOOD)['alerts']
    assert not tick(h, GOOD)['alerts']
    h.send_health_alerts.assert_not_called()


def test_single_miss_is_not_an_outage_and_expiry_is_advanced(monitor):
    h = monitor
    initial = tick(h, BAD)
    assert not initial['alerts'] and initial['events'][0]['state'] == 'observed'
    expired_soon = h.now + 14 * 86400
    current = tick(h, dict(GOOD, expires=expired_soon))
    assert [a['kind'] for a in current['alerts']] == ['certificate']
    assert current['gateways'][0]['expires'] == expired_soon
    assert tick(h, BAD)['gateways'][0]['expires'] == expired_soon
    new_leaf = dict(GOOD, expires=h.now+89*86400)
    assert tick(h, new_leaf)['alerts']
    assert not tick(h, new_leaf)['alerts']
    assert tick(h, dict(GOOD, attempts=2))['alerts'] == []
    assert tick(h, dict(GOOD, ms=2100))['alerts'][0]['kind'] == 'latency'


def test_24_hour_cutoff_rejects_unregistered_and_unmeasured(monitor):
    h = monitor
    wrong = dict(GOOD, domain='other.example.test')
    h.record_vpn_health([wrong, dict(GOOD, attempts=None), dict(GOOD, gateway='missing')])
    assert report(h)['gateways'][0]['checks'] == 0
    tick(h, dict(BAD, private='secret', local='not for logging'))
    current = tick(h, GOOD, seconds=86399)
    assert current['gateways'][0]['checks'] == 2 and current['gateways'][0]['failures'] == 1
    assert current['events'][0]['local'] is None
    assert 'secret' not in json.dumps(current)
    assert h.HEALTH_DB.stat().st_mode & 0o777 == 0o600
    for suffix in ('', '-journal', '-wal', '-shm'):
        assert h.runtime_backup_path('etc/ocserv-panel/vpn-health.sqlite3'+suffix)
    newer = tick(h, None, seconds=1)
    assert newer['gateways'][0]['checks'] == 1
    assert not newer['events'] and newer['gateways'][0]['failures'] == 0
    with sqlite3.connect(h.HEALTH_DB) as db:
        assert db.execute('SELECT count(*) FROM samples').fetchone()[0] == 1


def test_history_rejects_links_and_world_readable_files(monitor, tmp_path):
    h = monitor
    target = tmp_path / 'unrelated'
    target.write_bytes(b'original')
    h.HEALTH_DB.symlink_to(target)
    with pytest.raises(OSError):
        report(h)
    assert target.read_bytes() == b'original'
    h.HEALTH_DB.unlink()
    h.HEALTH_DB.touch()
    h.HEALTH_DB.chmod(0o644)
    with pytest.raises(OSError):
        report(h)


def test_metrics_parse_only_counts_and_never_report_unavailable_as_zero(installed):
    h = installed
    h.vpn_service_checks = lambda **kwargs: {'ocserv_queue': 2,'ocserv_max_clients':100, 'ocserv_active':True}
    h.read_tunnel_sessions = lambda **kwargs: [{'State':'connected','Username':'secret'}, {'State':'auth'}]
    assert h.health_metrics() == dict(sessions=1,other=1,limit=100,service=True,queue=2)
    h.read_tunnel_sessions = lambda **kwargs: [{'Username':'secret'}]
    assert h.health_metrics()['sessions'] is None
    h.read_tunnel_sessions = lambda **kwargs: []
    assert h.health_metrics()['sessions'] == 0
