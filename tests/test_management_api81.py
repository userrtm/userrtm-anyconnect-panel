"""Authenticated admin tools. Only synthetic requests and isolated fixture data."""
import json
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from test_telegram_api import BASE, HEADERS, admin

URL = '/api/management81'
REF = dict(username='test_new', profile_token='r'*43)
PREVIEW = dict(action='preview', kind='extend', value=7, members=[REF])


@pytest.mark.parametrize('bad', [
    {}, [], {'action': 'overview', 'op': 'state'}, {'action': 'restore', 'id': 'e'*32, 'password': 'p\nx'},
    {'action': 'purge', 'id': 'short'}, dict(PREVIEW, kind='unknown'), dict(PREVIEW, value=True),
    dict(PREVIEW, members=[REF, REF]), dict(PREVIEW, members=[REF]*101),
    dict(PREVIEW, members=[dict(REF, profile_token='invalid')]), dict(PREVIEW, members=[dict(REF, op='nodes')]),
    dict(PREVIEW, action='apply'), dict(PREVIEW, kind='group', value='a'*49),
    dict(PREVIEW, kind='limit', value=11), dict(PREVIEW, kind='pause'), dict(PREVIEW, kind='undo'),
    dict(PREVIEW, kind='dealer', value='x\ud800'), dict(PREVIEW, value='x'*49152),
])
def test_bad_admin_body_never_reaches_privileged_code(admin, monkeypatch, bad):
    panel, client = admin
    runner = Mock()
    monkeypatch.setattr(panel, 'helper', runner)
    response = client.post(URL, json=bad, headers=HEADERS, base_url=BASE)
    assert response.status_code == 400
    assert response.json['code'] == 'management_invalid'
    runner.assert_not_called()


def test_no_generic_dispatch_and_no_secret_in_error(admin, monkeypatch):
    panel, client = admin
    runner = Mock(side_effect=RuntimeError('sensitive credential'))
    monkeypatch.setattr(panel, 'helper', runner)
    raw = '{"action":"overview","action":"overview"}'
    assert client.post(URL, data=raw, content_type='application/json', headers=HEADERS, base_url=BASE).status_code == 400
    assert client.post(URL, json=PREVIEW, base_url=BASE).status_code == 400
    assert client.post(URL+'?op=nodes', json=PREVIEW, headers=HEADERS, base_url=BASE).status_code == 400
    assert client.post(URL, json=PREVIEW, headers=HEADERS, base_url='http://panel.example.test').status_code != 200
    runner.assert_not_called()
    response = client.post(URL, json=PREVIEW, headers=HEADERS, base_url=BASE)
    assert response.status_code == 503 and b'sensitive' not in response.data
    runner.side_effect = ValueError('management_changed')
    response = client.post(URL, json=PREVIEW, headers=HEADERS, base_url=BASE)
    assert response.status_code == 409 and response.json['code'] == 'management_changed'


@pytest.mark.parametrize('body', [
    PREVIEW, dict(action='overview'), dict(PREVIEW, kind='dealer', value='Balkan'),
    dict(PREVIEW, kind='limit', value=1, action='apply', ticket='0'*64),
    dict(action='restore', id='f'*32, password='only in stdin'),
    dict(action='apply', kind='undo', id='0'*32, ticket='a'*64),
    dict(action='purge', id='a'*32), dict(action='preview', kind='resume', members=[REF]),
])
def test_credentials_stay_in_stdin(admin, body, monkeypatch):
    panel, client = admin
    runner = Mock(return_value=SimpleNamespace(stdout='{"ok":true,"data":{"rows":[]}}', returncode=0))
    monkeypatch.setattr(panel.subprocess, 'run', runner)
    record = Mock()
    monkeypatch.setattr(panel, 'record_event', record)
    response = client.post(URL, json=body, headers=HEADERS, base_url=BASE)
    assert response.status_code == 200 and response.cache_control.no_store
    assert json.loads(runner.call_args.kwargs['input']) == dict(body, op='management81')
    assert runner.call_args.args[0] == ['sudo', '-n', panel.HELPER]
    record.assert_not_called()


def test_snapshot_refresh_includes_late_reports_without_relinking_names(admin, monkeypatch):
    """Chunked SQLite reads must preserve identity checks across page boundaries."""
    from hashlib import sha256
    import os
    import time
    p, client = admin
    total = 100000 if os.getenv('MANAGEMENT81_100K') == '1' else 1801
    users = [{'username': f'test{i:06d}', 'profile_token': f'P{i:042d}',
              'setup_token': f'S{i:042d}', 'status':'active', 'group':'Test'} for i in range(total)]
    con = p.db()
    try:
        for i in (0, 900, total-1):
            token = users[i]['setup_token'] if i else 'obsolete'
            con.execute('INSERT INTO setup_device_reports VALUES(?,?,?,?,?)', (
                users[i]['username'], 'SM-S948B', 'Android', time.time(), sha256(token.encode()).hexdigest()))
        con.commit()
    finally:
        con.close()
    monkeypatch.setattr(p, 'helper', lambda body: {'users':users})
    start = time.perf_counter()
    response = client.get('/api/customers', base_url=BASE)
    elapsed = time.perf_counter() - start
    assert response.status_code == 200 and response.cache_control.no_store
    rows = response.get_json()['users']
    assert len(rows) == total and rows[-1]['group'] == 'Test'
    assert 'setup_device_model' not in rows[0]
    assert rows[-1]['setup_device_model'] == rows[900]['setup_device_model'] == 'SM-S948B'
    assert all('setup_token' not in r for r in rows)
    print(json.dumps(dict(synthetic_accounts=total,flask_sqlite_json_ms=round(elapsed*1000,1),
                          bytes=len(response.data))))


def test_conditional_refresh_includes_assignment_and_identity_changes(admin, monkeypatch):
    p, client = admin
    row = dict(username='account', profile_token='r'*43, group='general')
    policy = {'revision':'first'}
    monkeypatch.setattr(p, 'helper', lambda body: {'users':[row.copy()], 'tunnel_policy':policy})
    def fetch(tag=''):
        return client.get('/api/customers', headers={'If-None-Match':tag}, base_url=BASE)
    first = fetch()
    tag = first.headers['ETag']
    assert first.status_code == 200 and tag
    same = fetch(tag)
    assert same.status_code == 304 and not same.data and same.cache_control.no_store
    for target, key, value in ((row,'group','vip'),(row,'profile_token','new'*15),(policy,'revision','next')):
        target[key] = value
        changed = fetch(tag)
        assert changed.status_code == 200 and changed.headers['ETag'] != tag
        tag = changed.headers['ETag']
    assert p.app.test_client().get('/api/customers', headers={'If-None-Match':tag}, base_url=BASE).status_code == 401
