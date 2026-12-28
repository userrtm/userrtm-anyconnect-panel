"""Authenticated admin API only. No real credentials or network calls."""
import base64
import io
import json
from unittest.mock import Mock

import pytest

from test_restore_integration import installed
from test_migration80 import fresh, source
from test_telegram_api import BASE, HEADERS, SECRET, admin

ROOT = '/api/backups/migration/'
WIRE = b'UGMIGRAT\x01\x01' + b'opaque' * 24
PREVIEW = dict(ready=True, blockers=[], hub=True, token='a' * 64, users=3, nodes=1, files=19,
               bytes=12000, limits=2, usage_rows=1, tunnels=2, panel_version='1.8.80')


def form(**fields):
    result = dict(backup=(io.BytesIO(WIRE), 'move.ugbackup'), passphrase=SECRET)
    result.update(fields)
    return result


def test_download_no_cache_and_secret_never_leaves_stdin(admin, monkeypatch):
    panel, client = admin
    helper = Mock(return_value=dict(archive_b64=base64.b64encode(WIRE).decode(), name=SECRET))
    monkeypatch.setattr(panel, 'helper', helper)
    r = client.post(ROOT+'export', headers=HEADERS, base_url=BASE,
                    json={'passphrase': SECRET, 'op': 'migration_restore', 'confirm': True})
    assert r.status_code == 200 and r.mimetype == 'application/octet-stream' and r.data == WIRE
    assert r.cache_control.no_store and 'attachment; filename="userrtm-migration-' in r.headers['Content-Disposition']
    assert SECRET not in str(r.headers)
    helper.assert_called_once_with({'op': 'migration_export', 'passphrase': SECRET})


def test_preview_is_read_only_then_confirm_and_bind_exact_file(admin, monkeypatch):
    panel, client = admin
    helper = Mock(return_value=dict(PREVIEW, private_key=SECRET, raw=SECRET))
    monkeypatch.setattr(panel, 'helper', helper)
    preview = client.post(ROOT+'preview', data=form(confirm='true'), headers=HEADERS, base_url=BASE)
    assert preview.get_json() == PREVIEW and preview.cache_control.no_store
    payload = dict(archive_b64=base64.b64encode(WIRE).decode(), passphrase=SECRET)
    helper.assert_called_once_with(dict(payload, op='migration_preview'))
    helper.return_value = dict(started=True, restore_id='1'*16, secret=SECRET)
    action = client.post(ROOT+'restore', data=form(confirm='true', token=PREVIEW['token']), headers=HEADERS, base_url=BASE)
    helper.assert_called_with(dict(payload, op='migration_restore', confirm=True, token=PREVIEW['token']))
    assert action.get_json() == dict(started=True, restore_id='1'*16)


@pytest.mark.parametrize('bad', [
    {'passphrase': 'abcdefghijk'}, {'passphrase': SECRET+' '}, {'passphrase': 'x'*257},
    {'passphrase': 12}, {'passphrase': None}, {'passphrase': ''},
])
def test_export_requires_dedicated_strong_passphrase(admin, monkeypatch, bad):
    panel, client = admin
    worker = Mock()
    monkeypatch.setattr(panel, 'helper', worker)
    assert client.post(ROOT+'export', json=bad, headers=HEADERS, base_url=BASE).status_code == 400
    worker.assert_not_called()


@pytest.mark.parametrize('action', ['export', 'preview', 'restore'])
def test_private_admin_only(admin, monkeypatch, action):
    panel, client = admin
    worker = Mock()
    monkeypatch.setattr(panel, 'helper', worker)
    assert client.post(ROOT+action, base_url=BASE).status_code == 400
    assert client.get(ROOT+action, base_url=BASE).status_code == 405
    assert client.post(ROOT+action, base_url=BASE.replace('https:', 'http:'), headers=HEADERS).status_code == 403
    with client.session_transaction(base_url=BASE) as state:
        state.pop('admin')
    assert client.post(ROOT+action, base_url=BASE, headers=HEADERS).status_code == 401
    worker.assert_not_called()


def test_restore_no_legacy_or_unapproved_uploads(admin, monkeypatch):
    panel, client = admin
    worker = Mock()
    monkeypatch.setattr(panel, 'helper', worker)
    for data in (form(), form(token='a'*64, confirm='false'), form(token='xyz', confirm='true'),
                 form(backup=(io.BytesIO(WIRE), 'a.zip')), form(backup=(io.BytesIO(b'UGBACKUP'), 'old.ugbackup'))):
        assert client.post(ROOT+'restore', data=data, base_url=BASE, headers=HEADERS).status_code in (400,409)
    worker.assert_not_called()


@pytest.mark.parametrize('response', [dict(PREVIEW, blockers=[SECRET]), dict(PREVIEW, users=SECRET),
                                      dict(PREVIEW, token=SECRET), dict(PREVIEW, ready=False),
                                      dict(PREVIEW, panel_version=SECRET), {}])
def test_preview_filters_sensitive_and_unexpected_worker_results(admin, monkeypatch, response):
    panel, client = admin
    worker = Mock(return_value=response)
    monkeypatch.setattr(panel, 'helper', worker)
    r = client.post(ROOT+'preview', data=form(), headers=HEADERS, base_url=BASE)
    assert r.status_code == 400 and SECRET not in r.get_data(as_text=True)
    worker.side_effect = RuntimeError(SECRET)
    assert SECRET not in json.dumps(client.post(ROOT+'preview', data=form(), headers=HEADERS, base_url=BASE).get_json())


def test_http_download_preview_and_restore_through_installed_helper(admin, source, monkeypatch):
    """Exercise all three endpoints with the real encrypted archive, not a JSON fixture."""
    panel, client = admin
    h = source
    monkeypatch.setattr(panel, 'helper', h.locked_action)
    result = client.post(ROOT+'export', headers=HEADERS, base_url=BASE, json={'passphrase': SECRET})
    assert result.status_code == 200 and result.data.startswith(h.MIGRATION_MAGIC)
    assert h.gateway_private.encode() not in result.data

    def request(action, **kw):
        return client.post(ROOT+action, data=form(backup=(io.BytesIO(result.data), 'package.ugbackup'), **kw),
                           base_url=BASE, headers=HEADERS)

    preview = request('preview').get_json()
    assert preview['hub'] and not preview['ready'] and not preview['token']
    assert request('restore', confirm='true', token='0'*64).status_code == 409
    assert not h.jobs
    fresh(h)
    preview = request('preview').get_json()
    assert preview['ready'] and preview['users'] == preview['limits'] == preview['usage_rows'] == 1
    assert 'alice' not in str(preview)
    restore = request('restore', confirm='true', token=preview['token']).get_json()
    assert restore['started'] and len(h.jobs) == 1
    h.sys.argv = h.jobs[-1][-3:]
    h.main()
    restored = json.loads(h.RESTORE_STATUS.read_text())
    assert restored['id'] == restore['restore_id'] and restored['phase'] == 'restored'
    assert h.gateway_private in h.wg.read_text() and h.users_list().keys() == {'alice'}
