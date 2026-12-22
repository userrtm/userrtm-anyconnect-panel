"""Timer recovery, explicit test delivery and restore checks against isolated state."""
import json
import time
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from test_gateway_reload import OLD, NAME, hub_config
from test_hub_health36 import verified
from test_local_tls47 import stalled
from test_diagnostics37 import web, login, BASE, HEADERS
from test_health_dispatch53 import monitor, installed, enable, report, tick, BAD
from test_health_telegram53 import bot


URL = '/api/diagnostics/health/'
TEST = {'op': 'vpn_health_test', 'confirm': 'send_test'}
RECOVERY = {'op': 'vpn_health_recovery', 'enabled': True}
VERIFY = {'op': 'vpn_health_verify', 'confirm': 'verify_backup'}


@pytest.mark.parametrize('path,request_data', [
    ('recovery', RECOVERY), ('telegram-test', TEST), ('verify-backup', VERIFY)
])
def test_health_actions_require_explicit_admin_post(web, monitor, path, request_data):
    client = login(web)
    visitor = login(web, name=None)
    url = URL + path
    payload = {k: v for k, v in request_data.items() if k != 'op'}
    assert client.get(url, base_url=BASE).status_code == 405
    assert visitor.post(url, json=payload, base_url=BASE, headers=HEADERS).status_code == 401
    assert client.post(url, json=payload, base_url=BASE).status_code == 400
    assert client.post(url, json=payload, base_url=BASE.replace('https:', 'http:'), headers=HEADERS).status_code == 403
    for data in ['[]', '{}', '{"enabled":1}', '{"enabled":true,"enabled":false}',
                 '{"confirm":"send_test","confirm":"send_test"}', '{"confirm":"other"}',
                 json.dumps({**payload, 'server': 'ignored'})]:
        assert client.post(url, data=data, base_url=BASE, content_type='application/json', headers=HEADERS).status_code == 400
    web.helper.assert_not_called()
    enable(monitor)
    web.helper.side_effect = monitor.locked_action
    monitor.verify_standby_backup = Mock()
    response = client.post(url, json=payload, base_url=BASE, headers=HEADERS)
    assert response.status_code == 200 and 'no-store' in response.headers['Cache-Control']
    web.helper.assert_called_once_with(request_data)
    if path == 'recovery':
        assert response.json['recovery']['enabled'] is True
    else:
        assert client.post(url, json=payload, base_url=BASE, headers=HEADERS).status_code == 429
    assert monitor.verify_standby_backup.call_count == int(path == 'verify-backup')
    assert monitor.send_health_alerts.call_count == int(path == 'telegram-test')
    for malformed in [dict(request_data, unexpected=1), {'op': request_data['op']}]:
        with pytest.raises(ValueError, match='health_invalid'):
            monitor.locked_action(malformed)


def test_one_message_only_to_existing_opted_in_chat(bot):
    h = bot
    with pytest.raises(ValueError, match='health_telegram_required'):
        h.locked_action(TEST)
    enable(h)
    data = h.locked_action(TEST)
    assert data['test']['ok'] is True and data['delivery'] is None
    h.client.request.assert_called_once()
    content = json.loads(h.client.request.call_args.args[2])
    assert content['chat_id'] == h.telegram_settings()['chat_id']
    assert content['text'] == 'UserrTM · VPN sağlık takibi · Test bildirimi. Bu bir arıza uyarısı değildir.'
    assert not h.BACKUP_STATUS.exists()
    with pytest.raises(ValueError, match='health_cooldown'):
        h.locked_action(TEST)
    h.save_telegram_settings({**h.telegram_settings(), 'chat_id': '-777'})
    assert report(h)['test'] is None
    with pytest.raises(ValueError, match='health_telegram_required'):
        h.locked_action(TEST)
    h.client.request.assert_called_once()


def test_failed_test_does_not_change_alarm_queue(monitor):
    h = monitor
    enable(h)
    h.send_health_alerts.return_value = False
    assert h.locked_action(TEST)['test'] == {'at': h.now, 'ok': False}
    assert report(h)['delivery'] is None
    tick(h, BAD)
    h.send_health_alerts.return_value = True
    assert tick(h, BAD)['delivery'] == 'ok'
    assert h.locked_action(TEST)['test']['ok'] is True
    assert len(report(h)['events']) == 2


@pytest.fixture
def fleet(verified, stalled, tmp_path):
    h, panel, _, _, action, enroll, sync = verified
    panel['active_vpn_service'] = Mock(return_value={'InvocationID': 'a'})
    panel['command'].return_value.returncode = 0
    panel['lineage'](NAME).mkdir()
    for file in ('fullchain.pem', 'privkey.pem'):
        (panel['lineage'](NAME) / file).write_text('fixture')
    enroll(NAME, '1.1.1.1', 'B')
    sync()
    assert all(g.get('applied') for g in h['load_tunnels']()['gateways'].values())
    meta = h['load_meta']()
    meta['tunnel_policy']['managed'].append(NAME)
    h['save_meta'](meta)
    clock = SimpleNamespace(now=int(time.time()) - 100)
    h['time'] = SimpleNamespace(**vars(time))
    h['time'].time = lambda: clock.now
    panel['time'].time = lambda: clock.now
    h.update(HEALTH_DB=tmp_path / 'health.db', TELEGRAM_BACKUP=tmp_path / 'telegram.json',
             BACKUP_STATUS=tmp_path / 'backup.json', BACKUP_DIR=tmp_path / 'backups',
             read_tunnel_sessions=Mock(return_value=[]), health_echo=Mock(return_value=None),
             health_metrics=lambda: dict(queue=0, limit=100, sessions=0, other=0, service=True))
    panel['command'].reset_mock()
    h['config_check'].reset_mock()
    registry = h['load_tunnels']()
    for live in registry['gateways'].values():
        live['progress']['gateway_applied_at'] = clock.now - 100
        live.update(error='public_timeout', tls_local='tls_timeout')
    h['save_tunnels'](registry)

    def advance(error='public_timeout', seconds=30):
        clock.now += seconds
        records = h['load_tunnels']()
        samples = []
        for key, entry in records['gateways'].items():
            entry.update(last_seen=clock.now, diagnostic_at=clock.now, error=error, tls_local='tls_timeout' if error else None)
            entry['diagnostic_checks']['wg_handshake_at'] = clock.now
            samples.append(dict(gateway=key, domain=key, error=error, local=entry['tls_local'], attempts=2 if error else 1, ms=50))
        h['save_tunnels'](records)
        return h['record_vpn_health'](samples)

    def restarts():
        return [c for c in panel['command'].call_args_list if 'try-restart' in c.args]

    def attempt():
        panel['automatic_recovery'](h)

    return h, panel, advance, attempt, restarts


def test_recovery_requires_three_new_samples_then_latches_until_verified_good(fleet):
    h, panel, advance, attempt, restarts = fleet
    assert h['locked_action']({'op': 'vpn_health'})['recovery']['enabled'] is False
    for _ in range(3):
        assert advance() is False
    h['locked_action'](RECOVERY)
    for _ in range(2):
        assert advance() is True
        attempt()
        assert not restarts()
    advance()
    panel['active_vpn_service'].side_effect = [{'InvocationID': x} for x in 'aab']
    panel['local_tls_status'].side_effect = lambda *a, **kw: 'tls_timeout' if 'address' in kw else 'ok'
    attempt()
    assert len(restarts()) == 1
    assert h['locked_action']({'op': 'vpn_health'})['recovery']['status'] == 'restarted'
    advance(seconds=4000)
    for _ in range(3):
        assert advance() is False
        attempt()
    assert len(restarts()) == 1
    advance(None)
    advance(None)
    with h['health_database']() as (_, state):
        assert state['auto_latched'] is False


@pytest.mark.parametrize('problem', ['missing_wg', 'session', 'unknown', 'healthy', 'disable', 'stale',
                                      'local_ok', 'changed', 'recent', 'service', 'prior_attempt', 'partial'])
def test_automatic_recovery_aborts_on_uncertainty(fleet, problem):
    h, panel, advance, attempt, restarts = fleet
    h['locked_action'](RECOVERY)
    for _ in range(3):
        advance()
    registry = h['load_tunnels']()
    other = registry['gateways'][NAME]
    if problem == 'session':
        h['read_tunnel_sessions'].return_value = [{'State': 'connected'}]
    elif problem == 'unknown':
        h['read_tunnel_sessions'].side_effect = ValueError('tunnel_sessions')
    elif problem == 'missing_wg':
        other['diagnostic_checks']['wg_handshake'] = False
    elif problem == 'healthy':
        other['error'] = None
    elif problem == 'disable':
        h['config_check'].side_effect = lambda **kw: h['locked_action'](dict(RECOVERY, enabled=False))
    elif problem == 'stale':
        other['last_seen'] -= 120
    elif problem == 'local_ok':
        panel['local_tls_status'].return_value = 'ok'
    elif problem == 'changed':
        def mutate(**kw):
            other['progress']['forwarding_id'] = 'updated'
            h['save_tunnels'](registry)
        h['config_check'].side_effect = mutate
    elif problem == 'recent':
        other['progress']['gateway_applied_at'] = int(h['time'].time()) - 10
    elif problem == 'partial':
        with h['health_database']() as (db, _):
            db.execute('UPDATE samples SET local=NULL WHERE domain=?', (NAME,))
    else:
        with h['health_database']() as (_, state):
            if problem == 'prior_attempt':
                state['auto_attempt'] = state['last_sample'] - 300
            else:
                state['metrics']['service'] = None
    h['save_tunnels'](registry)
    attempt()
    assert not restarts()
