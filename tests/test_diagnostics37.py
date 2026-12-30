"""HTTPS diagnostic endpoints with Flask clients and a real isolated SQLite file."""

import subprocess
import time
from contextlib import closing
from unittest.mock import Mock

import pytest

from admin_fixture import bind_admin_session
from test_restore_integration import load_module


BASE = 'https://panel.example.test'
DEVICE = '/api/diagnostics/device/'
CLIENT = '/api/diagnostics/client'
HISTORY = '/api/diagnostics/history'
HEADERS = {'X-CSRF-Token': 'fixture'}
BINARY = 'application/octet-stream'
TEST_TIME = int(time.time()) // 3600 * 3600 + 5
PROBE = {'username': 'clientFixture', 'expected_profile': 'P' * 43, 'gateway': 'relayfixture'}
SAMPLE = {'sent': 5, 'received': 5, 'loss_pct': 0, 'latency_ms': 22, 'jitter_ms': 0.4,
          'mtu': 1262, 'mtu_ok': True}


def report(*samples):
    return {'status': 'ok', 'total': len(samples), 'tested': len(samples), 'samples': list(samples)}


def worker():
    web = load_module('diagnostics_web', 'app.py')
    web.app.testing = True
    web.helper = Mock(return_value=report(SAMPLE))
    # Keep the requests away from a minute or hour boundary.
    web.time = Mock(wraps=time)
    web.time.time.return_value = TEST_TIME
    return web


@pytest.fixture
def web(tmp_path, monkeypatch):
    monkeypatch.setenv('PANEL_SECRET_KEY', 'local-test-key')
    monkeypatch.setenv('PANEL_DB', str(tmp_path / 'panel.db'))
    return worker()


def login(web, name='admin'):
    client = web.app.test_client()
    with client.session_transaction(base_url=BASE) as session:
        bind_admin_session(web, session, name, 'fixture')
    return client


def probe(client, **fields):
    return client.post(CLIENT, base_url=BASE, headers=HEADERS, json={**PROBE, **fields})


def measure(client, mode, data=None, content_type=BINARY):
    if data is None:
        data = bytes(131072) if mode == 'upload' else b''
    return client.post(DEVICE + mode, base_url=BASE, headers=HEADERS, data=data, content_type=content_type,
                       environ_overrides={'CONTENT_LENGTH': str(len(data))})


@pytest.mark.parametrize('path,kwargs', [
    (CLIENT, {'json': PROBE}),
    (DEVICE + 'ping', {'data': b'', 'content_type': BINARY}),
    (DEVICE + 'download', {'data': b'', 'content_type': BINARY}),
    (DEVICE + 'upload', {'data': bytes(131072), 'content_type': BINARY}),
])
def test_post_only_admin_https_and_csrf(web, path, kwargs):
    visitor = login(web, name=None)
    assert visitor.post(path, base_url=BASE, headers=HEADERS, **kwargs).status_code == 401
    client = login(web)
    assert client.get(path, base_url=BASE).status_code == 405
    assert client.post(path, base_url=BASE, **kwargs).status_code == 400
    http = BASE.replace('https:', 'http:')
    assert client.post(path, base_url=http, headers=HEADERS, **kwargs).status_code == 403
    web.helper.assert_not_called()


def test_history_requires_admin_https(web):
    assert web.app.test_client().get(HISTORY, base_url=BASE).status_code == 401
    client = login(web)
    assert client.get(HISTORY, base_url=BASE.replace('https:', 'http:')).status_code == 403
    response = client.get(HISTORY, base_url=BASE)
    assert response.get_json() == {'hours': []}
    assert 'no-store' in response.headers['Cache-Control']
    web.helper.assert_not_called()


def test_device_sizes_and_no_cache(web):
    client = login(web)
    for mode, size in (('ping', 32), ('download', 524288)):
        response = measure(client, mode)
        assert response.status_code == 200 and response.mimetype == BINARY
        assert len(response.data) == response.content_length == size
        assert 'no-store' in response.headers['Cache-Control']
    assert measure(client, 'upload').get_json() == {'received': 131072}
    assert measure(client, 'unknown').status_code in (400, 404)
    for mode in ('ping', 'download', 'upload'):
        assert measure(client, mode, content_type='text/plain').status_code in (400, 415)
        assert measure(client, mode, data=b'1').status_code in (400, 413)
    for length in (0, 131071, 131073):
        assert measure(client, 'upload', data=bytes(length)).status_code in (400, 413)
    web.helper.assert_not_called()


def test_empty_ping_works_without_declared_length_but_rejects_chunked_requests(web):
    client = login(web)
    path = DEVICE + 'ping'
    assert client.post(path, base_url=BASE, headers=HEADERS, content_type=BINARY).status_code == 200
    response = client.post(path, base_url=BASE, headers={**HEADERS, 'Transfer-Encoding': 'chunked'},
                           data=b'x', content_type=BINARY)
    assert response.status_code == 400
    response = client.post(path, base_url=BASE, headers=HEADERS, data=b'x', content_type=BINARY,
                           environ_overrides={'CONTENT_LENGTH': '', 'wsgi.input_terminated': True})
    assert response.status_code == 400
    web.helper.assert_not_called()


def test_device_limits_per_mode_shared_between_workers(web):
    client = login(web)
    other = worker()
    second = login(other, name='another-admin')
    for mode, limit in [('download', 24), ('upload', 24), ('ping', 72)]:
        for _ in range(limit):
            assert measure(client, mode).status_code == 200
        denied = measure(second, mode)
        assert denied.status_code == 429 and int(denied.headers['Retry-After']) > 0
    other.time.time.return_value += 61
    for mode in ('download', 'upload', 'ping'):
        assert measure(second, mode).status_code == 200
    web.helper.assert_not_called()
    other.helper.assert_not_called()


def test_client_accepts_only_selected_profile_and_gateway(web):
    client = login(web)
    for bad in [{}, [], {'username': PROBE['username']}, {**PROBE, 'ip': '192.0.2.1'},
                {**PROBE, 'gateway': 'https://not-a-gateway.example.org'}, {**PROBE, 'gateway': []},
                {**PROBE, 'gateway': '.relay'}, {**PROBE, 'gateway': 'a' * 254},
                {**PROBE, 'username': 'x' * 33}, {**PROBE, 'expected_profile': 'short'},
                {**PROBE, 'expected_profile': 'P' * 129},
                {**PROBE, 'expected_profile': None}, {**PROBE, 'op': 'state'}]:
        assert client.post(CLIENT, base_url=BASE, headers=HEADERS, json=bad).status_code == 400
    web.helper.assert_not_called()
    for gateway in ['local', PROBE['gateway'], 'one.example.test']:
        response = probe(client, gateway=gateway)
        assert response.status_code == 200
        assert response.get_json() == report(SAMPLE)
        assert 'no-store' in response.headers['Cache-Control']
        web.helper.assert_called_with({'op': 'client_probe', **PROBE, 'gateway': gateway})


def test_client_global_limit_and_cooldown(web):
    client = login(web)
    for _ in range(6):
        assert probe(client).status_code == 200
    other = worker()
    second = login(other, name='another-admin')
    assert probe(second, gateway='local').status_code == 429
    other.helper.assert_not_called()
    other.time.time.return_value += 61
    assert probe(second, gateway='local').status_code == 200


def test_client_rejects_an_overlapping_probe_in_another_worker(web):
    other = worker()
    second = login(other, name='another-admin')

    def while_running(payload):
        assert probe(second, gateway='local').status_code == 429
        other.helper.assert_not_called()
        return report(SAMPLE)

    web.helper.side_effect = while_running
    assert probe(login(web)).status_code == 200
    assert probe(second).status_code == 200


@pytest.mark.parametrize('failure', [RuntimeError('sensitive'), OSError('sensitive'),
                                     subprocess.TimeoutExpired('sensitive', 5)])
def test_generic_probe_error_releases_lease_and_skips_history(web, failure):
    client = login(web)
    web.helper.side_effect = [failure, report(SAMPLE)]
    response = probe(client)
    assert response.status_code == 503
    assert b'sensitive' not in response.data
    assert client.get(HISTORY, base_url=BASE).get_json() == {'hours': []}
    assert probe(client).status_code == 200


def test_quota_storage_error_does_not_allow_unmetered_probes(web):
    client = login(web)
    web.DB_PATH.with_name('network-observations.sqlite3').mkdir()
    assert probe(client).status_code == 503
    assert measure(client, 'download').status_code == 503
    assert client.get(HISTORY, base_url=BASE).status_code == 503
    web.helper.assert_not_called()


def test_hourly_history_distinguishes_silence_from_loss_and_omits_identities(web):
    client = login(web)
    hour = web.time.time() // 3600 * 3600
    silent = {**SAMPLE, 'received': 0, 'loss_pct': None, 'latency_ms': None, 'jitter_ms': None, 'mtu_ok': None}
    failed = {**SAMPLE, 'received': 4, 'loss_pct': 20, 'mtu_ok': False}
    web.helper.side_effect = [
        report(silent, failed), report(SAMPLE, {**silent, 'received': None}),
        {'dns': True, 'dns_resolvers': [{'ok': True}, {'ok': False}], 'host': 'private.example.org'},
        {'dns': True, 'sessions_tls': 1, 'sessions_dtls': 3}, report(SAMPLE)]
    for _ in range(2):
        assert probe(client).status_code == 200
    for target in ('local', 'tunnel:relayfixture'):
        assert client.get('/api/diagnostics?target=' + target, base_url=BASE).status_code == 200
    web.time.time.return_value += 3600
    assert probe(client).status_code == 200
    response = client.get(HISTORY, base_url=BASE)
    rows = {r['hour']: r for r in response.get_json()['hours']}
    assert set(rows) == {hour, hour + 3600}
    assert rows[hour] == {'hour': hour, 'samples': 4, 'missing': 2, 'loss': 1, 'mtu': 1,
                          'checks': 2, 'dns': 1, 'tls': 1, 'dtls': 3}
    assert rows[hour + 3600]['samples'] == 1
    with closing(web.observation_db()) as con:
        stored = '\n'.join(con.iterdump())
    for value in [*PROBE.values(), 'private.example.org']:
        assert value not in response.get_data(as_text=True)
        assert value not in stored
    web.time.time.return_value += 23 * 3600
    fresh = client.get(HISTORY, base_url=BASE).get_json()
    assert fresh['hours'] == [rows[hour + 3600]]
