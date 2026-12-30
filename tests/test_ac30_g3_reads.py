"""Authenticated local Flask and locked read paths with disposable real files."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from hashlib import sha256
import json
import os
from types import SimpleNamespace
import time
from unittest.mock import patch

import pytest

from admin_fixture import bind_admin_session
from test_gateway_guard35 import BASE, admin
from test_node_access74 import acl
from test_restore_integration import load_module
from test_server_access86 import prepared, plan, review
from test_tunnel_policy import ONE, TWO, call, customer, hub, installed


def favorite(row):
    return sha256(b'favorite.v1:' + row['profile_token'].encode()).hexdigest()


def refresh(client, tag):
    return client.get('/api/customers', headers={'If-None-Match': tag}, base_url=BASE)


def stretch(h, *, compact=False):
    meta = h.load_meta()
    for i in range(400):
        meta['users'][f'u{i}'] = dict(status='active', profile_token=f'P{i:042d}',
                                       setup_token=f'S{i:042d}', note='çüş "test"\n' * 8)
    if compact:
        h.META.write_text(json.dumps(meta, separators=(',', ':')))
    else:
        h.save_meta(meta)
    assert h.META.stat().st_size >= 65536
    return meta['users']['alice']


def test_first_refresh_is_shared_and_never_renders_directory(acl, admin):
    h, _, _ = acl
    initial = admin.get('/api/state', headers={'X-Panel-View': 'customers'}, base_url=BASE)
    assert initial.status_code == 200 and initial.cache_control.no_store
    tag = initial.headers['X-Customer-ETag']
    assert '_customer_tag' not in initial.json
    with patch.object(h, 'load_meta', side_effect=AssertionError('unexpected metadata read')), \
            patch.object(h, 'users_list', side_effect=AssertionError('unexpected ocpasswd scan')), \
            patch.object(h, 'snapshot', side_effect=AssertionError('unexpected snapshot')):
        reply = refresh(admin, tag)
        assert reply.status_code == 304 and not reply.data and reply.cache_control.no_store
    assert refresh(admin.application.test_client(), tag).status_code == 401


def test_validator_covers_changes_and_report_binding(acl, admin):
    h, east, _ = acl
    first = admin.get('/api/customers', base_url=BASE)
    tag = first.headers['ETag']

    def changed():
        nonlocal tag
        reply = refresh(admin, tag)
        assert reply.status_code == 200 and reply.headers['ETag'] != tag
        tag = reply.headers['ETag']
        assert refresh(admin, tag).status_code == 304
        return reply.json

    row = h.load_meta()['users']['alice']
    with closing(h.sqlite3.connect(h.PANEL_DATABASE)) as db:
        db.execute('INSERT INTO setup_device_reports VALUES(?,?,?,?,?)',
                   ('alice', 'Pixel 9', 'Android', time.time(), sha256(row['setup_token'].encode()).hexdigest()))
        db.commit()
        assert changed()['users'][0]['setup_device_model'] == 'Pixel 9'
        db.execute('UPDATE setup_device_reports SET reported_at=?', (time.time() - 31 * 86400,))
        db.commit()
        assert 'setup_device_model' not in changed()['users'][0]
    meta = h.load_meta()
    meta['users']['alice'].update(setup_token='Y' * 43, note='ş')
    h.save_meta(meta)
    assert changed()['users'][0]['note'] == 'ş'
    h.PASSWD.write_text('')
    assert changed()['users'][0]['password_missing']
    h.NETWORK.write_text(json.dumps({'subscription_base_url': 'https://other.example.test'}))
    assert changed()['users'][0]['setup_url'].startswith('https://other.example.test/')
    reg = h.load_nodes()
    reg['nodes'][east['id']]['name'] = 'renamed'
    h.save_nodes(reg)
    assert any(n['name'] == 'renamed' for n in changed()['node_directory'])
    gates = h.load_tunnels()
    gates['gateways'][ONE]['display'] = dict(alias='new', pinned=True, capacity=4)
    h.save_tunnels(gates)
    assert any(g['alias'] == 'new' for g in changed()['tunnel_policy']['gateways'])
    h.tunnel_hook_ready = lambda: False
    assert not changed()['tunnel_policy']['hook_ready']


def test_heartbeat_and_expiry_invalidate_without_file_edits(acl, admin):
    h, _, _ = acl
    now = int(time.time())
    h.time = SimpleNamespace(**{**vars(time), 'time': lambda: now})
    meta = h.load_meta()
    meta['users']['alice']['expires_at'] = now + 240
    h.save_meta(meta)
    orig = admin.get('/api/customers', base_url=BASE)
    now += 90
    after = refresh(admin, orig.headers['ETag'])
    assert after.status_code == 200 and not after.json['tunnel_editors'][ONE]['connected']
    assert refresh(admin, after.headers['ETag']).status_code == 304
    now += 150
    with patch.object(h, 'revoke_local_sessions', return_value=set()) as revoke:
        expired = refresh(admin, after.headers['ETag'])
        assert expired.status_code == 200 and expired.json['users'][0]['status'] == 'expired'
        revoke.assert_called_once()


@pytest.mark.parametrize('compact', [False, True])
def test_warm_access_reads_only_target_and_rechecks_liveness(acl, compact):
    h, east, _ = acl
    row = stretch(h, compact=compact)
    ref = favorite(row)
    first = call(h, 'node_access', favorite_id=ref)
    reg = h.load_nodes()
    reg['nodes'][east['id']]['last_seen'] = 1
    h.save_nodes(reg)
    with patch.object(h, 'node_revisions', side_effect=AssertionError('full snapshot')), \
            patch.object(h, 'load_meta', side_effect=AssertionError('full metadata')), \
            patch.object(h, 'node_presence', side_effect=AssertionError('slow node')):
        current = call(h, 'node_access', favorite_id=ref)
    assert current['revision'] == first['revision']
    assert [r['username'] for r in current['customers']] == ['alice']
    assert not next(n for n in current['nodes'] if n['id'] == east['id'])['ready']
    second = h.load_meta()['users']['u99']
    with patch.object(h, 'node_revisions', side_effect=AssertionError('full snapshot')):
        other = call(h, 'node_access', favorite_id=favorite(second))
        assert other['customers'][0]['username'] == 'u99'
    meta = h.load_meta()
    meta['users']['alice']['nodes'] = [east['id']]
    h.save_meta(meta)
    changed = call(h, 'node_access', favorite_id=ref)
    assert changed['revision'] != first['revision']
    assert changed['customers'][0]['nodes'] == [east['id']]
    assert changed['revision'] == call(h, 'node_access')['revision']
    meta['users']['u99']['profile_token'] = row['profile_token']
    h.save_meta(meta)
    with pytest.raises(ValueError, match='node_changed'):
        call(h, 'node_access', favorite_id=ref)


@pytest.mark.parametrize('compact', [False, True])
def test_offsets_never_authorize_revoked_expired_or_duplicated_tokens(acl, compact):
    h, _, _ = acl
    row = stretch(h, compact=compact)
    token = row['setup_token']
    now = int(time.time())
    h.time = SimpleNamespace(**{**vars(time), 'time': lambda: now})
    def read():
        return call(h, 'customer_status', token=token, landing=True)
    assert read()['pending_usage']
    with patch.object(h, 'load_meta', side_effect=AssertionError('full read')), \
            patch.object(h, 'users_list', side_effect=AssertionError('full dictionary')):
        assert read()['pending_usage']
    path, _ = h.lookup_hint(h.customer_generation(), 'setup_token', token)
    assert path.stat().st_mode & 0o777 == 0o600
    for private in [token, row['profile_token'], 'alice', 'accountOne']:
        assert private not in path.read_text()
    path.write_bytes(b'broken hint')
    assert read()['pending_usage']
    h.PASSWD.write_text(h.PASSWD.read_text() + 'alice:*:!locked\n')
    with pytest.raises(ValueError, match='inactive'):
        read()
    h.PASSWD.write_text('alice:*:$6$example$accountOne\n')
    meta = h.load_meta()
    meta['users']['alice']['expires_at'] = now + 5
    h.save_meta(meta)
    assert read()['expires_at'] == now + 5
    now += 5
    with pytest.raises(ValueError, match='expired'):
        read()
    meta['users']['alice'].pop('expires_at')
    h.save_meta(meta)
    assert read()['pending_usage']
    meta['users']['u2']['setup_token'] = token
    h.save_meta(meta)
    with pytest.raises(ValueError, match='not found'):
        read()
    meta['users']['u2'].pop('setup_token')
    meta['users']['alice']['setup_token'] = 'n' * 43
    h.save_meta(meta)
    with pytest.raises(ValueError, match='not found'):
        read()


def test_server_save_rechecks_all_revisions_after_preview(prepared):
    h = prepared
    row = stretch(h)
    first = call(h, 'node_access', favorite_id=favorite(row))
    request = plan(h, paths=[TWO])
    assert request['node_revision'] == first['revision']
    with patch.object(h, 'node_presence', side_effect=AssertionError('must use server_access_counts')):
        _, commit = review(h, request)
    meta = h.load_meta()
    meta['users']['alice']['tunnel'] = ONE
    h.save_meta(meta)
    before = h.META.read_bytes()
    with pytest.raises(ValueError, match='tunnel_changed|node_changed'):
        call(h, 'set_server_access', **commit)
    assert h.META.read_bytes() == before


def test_two_live_admin_sessions_share_no_responses(acl, monkeypatch):
    h, _, _ = acl
    original = stretch(h)
    monkeypatch.setenv('PANEL_SECRET_KEY', 'local')
    monkeypatch.setenv('PANEL_DB', str(h.PANEL_DATABASE))
    web = load_module('g3_concurrent', 'app.py')
    web.helper = h.locked_action
    clients = [web.app.test_client(), web.app.test_client()]
    for i, client in enumerate(clients):
        with client.session_transaction(base_url=BASE) as session:
            bind_admin_session(web, session, f'admin{i}')
    tags = [client.get('/api/customers', base_url=BASE).headers['ETag'] for client in clients]
    assert tags[0] != tags[1]
    assert refresh(clients[1], tags[0]).status_code == 200
    refs = [favorite(original), favorite(h.load_meta()['users']['u11'])]
    def read(i):
        assert refresh(clients[i], tags[i]).status_code == 304
        response = clients[i].get('/api/nodes/access', headers={'X-Customer-Ref': refs[i]}, base_url=BASE)
        assert response.status_code == 200 and response.cache_control.no_store
        return [r['username'] for r in response.json['customers']]
    with ThreadPoolExecutor(max_workers=2) as pool:
        for _ in range(3):
            assert list(pool.map(read, range(2))) == [['alice'], ['u11']]


def test_same_size_in_place_update_with_restored_mtime_invalidates_all_reads(acl, admin):
    h, _, _ = acl
    row = stretch(h)
    setup = row['setup_token']
    ref = favorite(row)
    assert call(h, 'customer_status', token=setup, landing=True)['pending_usage']
    assert call(h, 'node_access', favorite_id=ref)['customers'][0]['username'] == 'alice'
    first = admin.get('/api/customers', base_url=BASE)
    original = h.META.stat()
    contents = h.META.read_bytes()
    contents = contents.replace(setup.encode(), b'Z' * len(setup))
    contents = contents.replace(row['profile_token'].encode(), b'Q' * len(row['profile_token']))
    h.META.write_bytes(contents)
    os.utime(h.META, ns=(original.st_atime_ns, original.st_mtime_ns))
    assert h.META.stat().st_size == original.st_size
    with pytest.raises(ValueError, match='not found'):
        call(h, 'customer_status', token=setup, landing=True)
    with pytest.raises(ValueError, match='node_changed'):
        call(h, 'node_access', favorite_id=ref)
    assert refresh(admin, first.headers['ETag']).status_code == 200


def test_unwritable_index_is_optional(acl):
    h, _, _ = acl
    row = stretch(h)
    with patch.object(h, 'write_config_file', side_effect=OSError('no runtime storage')):
        for _ in range(2):
            assert call(h, 'customer_status', token=row['setup_token'], device_report=True) == {'username': 'alice'}
            assert call(h, 'node_access', favorite_id=favorite(row))['customers'][0]['username'] == 'alice'
