"""One private setup token, isolated traffic data and no real network."""
import json
import sqlite3
import time
from contextlib import closing
from unittest.mock import Mock

import pytest

from test_restore_integration import load_module
from test_tunnel_policy import MAIN, call, customer, hub, installed

BASE = 'https://subscriptions.example.test'
TOKEN = 'K' * 43
URL = '/setup/' + TOKEN


@pytest.fixture
def personal(hub, monkeypatch):
    now = int(time.time())
    hub.NETWORK.write_text(json.dumps({'primary_host': MAIN, 'subscription_base_url': BASE}))
    token = call(hub, 'add_user', username='sam', password='fixture', max_same_clients=2)['setup_token']
    meta = hub.load_meta()
    meta['users']['sam']['created_at'] = now - 600
    hub.save_meta(meta)
    monkeypatch.setattr(hub, 'last_activity_for', lambda name, record: now - 5)
    monkeypatch.setattr(hub, 'read_tunnel_sessions', lambda **kw: [])
    return hub, now, token


def test_private_status_uses_current_account_and_filters_worker_and_ip_data(personal, monkeypatch):
    h, now, token = personal
    traffic = load_module('private_traffic', 'helper/panel-traffic')
    with closing(sqlite3.connect(h.META.with_name('traffic.db'))) as db, db:
        traffic.ensure_tables(db)
        db.execute('INSERT INTO client_history(username, connected_at, disconnected_at) VALUES (?,?,?)',
                   ('sam', now-300, now-150))
        for user, model, seen in [('sam', 'Prior phone', now-150), ('alice', 'Other phone', now-60),
                                  ('sam', 'Old account', now-700), ('sam', '192.0.2.13', now-101)]:
            db.execute('INSERT INTO device_history VALUES (?,?,?,?,?,?)', (user, model, '', 'secret', seen-1, seen))
    row = {'Username': 'sam', 'State': 'connected', 'ID': 73829, 'Remote IP': '192.0.2.15',
           'Device Type': 'SM-S931', 'Device Platform': 'Android', 'RX': '30', 'TX': '10'}
    rows = [{**row, 'raw_connected_at': now-45},
            {**row, 'raw_connected_at': now-700, 'Device Type': 'Old account'},
            {**row, 'Connected at': time.strftime('%Y-%m-%d %H:%M', time.localtime(now-800))},
            {**row, 'Username': 'alice', 'Device Type': 'Other phone'}]
    monkeypatch.setattr(h, 'read_tunnel_sessions', lambda **kw: rows)
    monkeypatch.setattr(h, 'setup_cipher', lambda *args: pytest.fail('must not decrypt any password'))
    before = h.META.read_bytes()
    data = call(h, 'customer_status', token=token, username='alice')
    assert before == h.META.read_bytes()
    assert data == dict(usage={'bytes': 40, 'partial': False}, sessions=1, complete=True, limit=2,
                        expires_at=None, activity=now-5, connected=now-45, disconnected=now-150,
                        devices=[dict(label='SM-S931', live=True),
                                 dict(label='Prior phone', seen=now-150, live=False)])


def test_partial_local_or_remote_inventory_is_not_offline(personal, monkeypatch):
    h, now, token = personal

    def poll():
        return call(h, 'customer_status', token=token)

    assert poll()['sessions'] == 0
    local = Mock(side_effect=ValueError('tunnel_sessions'))
    monkeypatch.setattr(h, 'read_tunnel_sessions', local)
    assert poll()['sessions'] is None
    node_id = 'a' * 24
    node = {'last_seen': now, 'usage_scoped': True}
    h.NODES.write_text(json.dumps({**h.load_nodes(), 'nodes': {node_id: node}}))
    path = h.node_usage_path(node_id)
    path.parent.mkdir(exist_ok=True)
    row = dict(upload=3, download=1, sessions=1, connected_at=now-10,
               devices=[dict(model='Pixel 7', agent='private')])
    report = dict(available=True, recording=True, received_at=now, users={'sam': row})
    path.write_text(json.dumps(report))
    state = poll()
    assert not state['complete'] and state['sessions'] == 1
    assert state['devices'] == [dict(label='Pixel 7', live=True)]
    local.side_effect, local.return_value = None, []
    assert poll()['complete']
    path.write_text(json.dumps({**report, 'received_at': now-600}))
    stale = poll()
    assert stale['sessions'] is None and not stale['complete'] and not stale['devices']
    assert stale['usage']['partial']


@pytest.mark.parametrize('check_only', [False, True])
def test_status_is_unavailable_after_token_rotation_or_expiry(personal, check_only):
    h, now, token = personal
    meta = h.load_meta()
    record = meta['users']['sam']
    for invalid in [None, '', record['profile_token']]:
        with pytest.raises(ValueError, match='not found'):
            call(h, 'customer_status', token=invalid, check_only=check_only)
    record['expires_at'] = now - 1
    h.save_meta(meta)
    with pytest.raises(ValueError, match='inactive or expired'):
        call(h, 'customer_status', token=token, check_only=check_only)
    record.update(setup_token=TOKEN, expires_at=None)
    h.save_meta(meta)
    with pytest.raises(ValueError, match='not found'):
        call(h, 'customer_status', token=token, check_only=check_only)
    assert call(h, 'customer_status', token=TOKEN)['sessions'] == 0
    h.NETWORK.unlink()
    with pytest.raises(ValueError, match='not found'):
        call(h, 'customer_status', token=TOKEN, check_only=check_only)


def test_client_validity_check_never_loads_traffic_or_credentials(personal, monkeypatch):
    h, _, token = personal
    for name in ('setup_account_info', 'setup_cipher', 'issue_web_login_code'):
        monkeypatch.setattr(h, name, Mock(side_effect=AssertionError(name)))
    before = h.META.read_bytes()
    result = call(h, 'customer_status', token=token, check_only=True)
    assert not {'password', 'username', 'web_login_code', 'usage', 'devices', 'sessions'}.intersection(result)
    assert h.META.read_bytes() == before


@pytest.fixture
def private_web(monkeypatch, tmp_path):
    monkeypatch.setenv('PANEL_SECRET_KEY', 'offline')
    monkeypatch.setenv('PANEL_DB', str(tmp_path / 'panel.db'))
    web = load_module('personal_card_web', 'app.py')
    now = int(time.time())
    data = dict(username='demo', password='fixture', profile_token='Q'*43, expires_at=now+789000,
                network={'subscription_base_url': BASE}, endpoints=[dict(host='vpn.example.test', port=443)],
                usage={'bytes': 81600000000, 'partial': False}, connected=now-300, limit=2, sessions=1,
                complete=True, devices=[dict(label='SM-S931', live=True, agent='private'),
                                        dict(label='iPhone 16', live=False, seen=now-7240)], activity=now-3)
    web.helper = Mock(return_value=data)
    return web, web.app.test_client(), data


def test_client_validity_head_is_private_and_never_issues_credentials(private_web):
    web, client, data = private_web
    assert client.head('/setup?status=1').status_code == 404
    assert client.head('/setup/bad?status=1').status_code == 404
    web.helper.assert_not_called()
    for error, status in [(None, 200), (web.CustomerProfileNotFound(), 404), (RuntimeError('sensitive'), 503)]:
        web.helper.reset_mock()
        web.helper.side_effect = error
        reply = client.head(URL + '?status=1&username=bob', base_url=BASE)
        web.helper.assert_called_once_with({'op': 'customer_status', 'token': TOKEN, 'check_only': True})
        assert reply.status_code == status and reply.data == b''
        assert reply.headers['Cache-Control'] == 'no-store, private'
        assert reply.headers['Referrer-Policy'] == 'no-referrer'
        assert all(secret not in str(reply.headers) for secret in (data['password'], data['profile_token'], 'sensitive'))


def test_poll_is_credential_free_and_separate_from_setup(private_web):
    web, client, data = private_web
    data.update(web_login_code='single-use', web_login_refresh_seconds=75)
    data['devices'].extend([dict(label=label, live=True) for label in ('<img>', '192.0.2.7', 'H' * 43)])
    assert client.get('/setup?status=1').status_code == 404
    assert client.get('/setup/bad?status=1').status_code == 404
    web.helper.assert_not_called()
    reply = client.get(URL+'?status=1&username=bob')
    web.helper.assert_called_once_with({'op': 'customer_status', 'token': TOKEN})
    assert reply.status_code == 200 and reply.is_json
    assert set(reply.json) == {'remaining', 'used', 'sessions', 'complete', 'devices', 'limit',
                               'connected', 'disconnected', 'activity', 'expires'}
    assert reply.headers['Cache-Control'] == 'no-store, private' and reply.headers['Referrer-Policy'] == 'no-referrer'
    assert [row['label'] for row in reply.json['devices']] == ['SM-S931', 'iPhone 16']
    for secret in ['demo', 'fixture', 'single-use', 'private', '192.0.2.7', 'vpn.example.test']:
        assert secret not in reply.get_data(as_text=True)
    response = client.get(URL+'?client=cisco')
    assert b'id="setup-combined"' not in response.data
    assert b'prefill_password=single-use' in response.data
    assert b'subscription-state' not in client.get('/setup').data
    for error, code in [(web.CustomerProfileNotFound(), 404), (RuntimeError('sensitive'), 503)]:
        web.helper.side_effect = error
        reply = client.get(URL+'?status=1')
        assert reply.status_code == code and reply.json == {} and 'no-store' in reply.headers['Cache-Control']
