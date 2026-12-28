"""Management tools use isolated account files, SQLite, Flask and local Node fixtures."""
import json
import shutil
import subprocess
import time
from unittest.mock import Mock, patch

import pytest

from test_tunnel_policy import ONE, assign, customer, hub, installed, call, ref
from test_telegram_api import BASE, HEADERS, admin
from test_limit44 import lab, fleet, session


def request(h, action, **data):
    return call(h, 'management81', action=action, **data)


def selection(h, *names):
    users = h.load_meta()['users']
    return [dict(username=name, profile_token=users[name]['profile_token']) for name in names]


def prepare(h, **data):
    preview = request(h, 'preview', **data)
    return dict(data, ticket=preview['ticket'])


def apply(h, **data):
    return request(h, 'apply', **prepare(h, **data))


@pytest.fixture
def accounts(customer):
    h = customer
    h.snapshot(h.load_meta())
    call(h, 'add_user', username='bob', password='initial', days=20)
    return h


def test_preview_is_read_only_cannot_be_forged_and_undo_is_conditional(accounts):
    h = accounts
    old = h.load_meta()['users']['bob']['expires_at']
    args = dict(kind='extend', value=10, members=selection(h, 'bob', 'alice'))
    previous = h.META.read_bytes()
    preview = request(h, 'preview', **args)
    assert h.META.read_bytes() == previous
    assert [r['result'] for r in preview['rows']] == ['ready', 'unlimited']
    assert preview['rows'][0]['after']['expires_at'] == old + 864000
    confirmation = dict(args, ticket=preview['ticket'])
    for alteration in ({'value': 11}, {'members': args['members'][1:]}, {'ticket': '0' * 64}):
        with pytest.raises(ValueError, match='management_changed'):
            request(h, 'apply', **{**confirmation, **alteration})
        assert h.META.read_bytes() == previous
    with patch.object(h.time, 'time', return_value=time.time() + 301), pytest.raises(ValueError, match='management_changed'):
        request(h, 'apply', **confirmation)
    job = request(h, 'apply', **confirmation)
    assert [r['result'] for r in job['rows']] == ['applied', 'unlimited']
    assert h.load_meta()['users']['bob']['expires_at'] == old + 864000
    with pytest.raises(ValueError, match='management_changed'):
        request(h, 'apply', **confirmation)
    assert request(h, 'overview')['history'][0]['undoable']
    undone = apply(h, kind='undo', id=job['id'])
    assert not undone['undoable']
    assert h.load_meta()['users']['bob']['expires_at'] == old
    assert not any(job['undoable'] for job in request(h, 'overview')['history'])


def test_later_edit_and_name_reuse_cannot_replay_or_relink(accounts):
    h = accounts
    data = dict(kind='group', value='VIP', members=selection(h, 'bob', 'alice'))
    job = apply(h, **data)
    pending = prepare(h, kind='pause', members=data['members'])
    call(h, 'delete_user', **ref(h, 'bob'))
    recycle = request(h, 'overview')['trash'][0]
    call(h, 'add_user', username='bob', password='next')
    assert request(h, 'overview')['trash'] == []
    with pytest.raises(ValueError, match='management_changed'):
        request(h, 'restore', id=recycle['id'], password='unsafe')
    with pytest.raises(ValueError, match='management_changed'):
        request(h, 'apply', **pending)
    undo = apply(h, kind='undo', id=job['id'])
    assert [row['result'] for row in undo['rows']] == ['changed', 'applied']
    assert undo['rows'][0]['before'] is None
    assert not h.load_meta()['users']['bob'].get('group')
    assert request(h, 'preview', **data)['rows'][0]['result'] == 'changed'
    current = selection(h, 'bob')
    first = apply(h, kind='group', value='New', members=current)
    apply(h, kind='dealer', value='North', members=current)
    assert request(h, 'preview', kind='undo', id=first['id'])['rows'][0]['result'] == 'changed'


def test_pause_resume_and_undo_preserve_credentials_and_other_accounts(accounts):
    h = accounts
    h.PASSWD.write_bytes(h.PASSWD.read_bytes() + b'# unrelated\nBob:*:untouched\r\n')
    before = h.PASSWD.read_bytes()
    names = selection(h, 'bob', 'alice')
    h.revoke_local_sessions = Mock(return_value={'alice'})
    paused = apply(h, kind='pause', members=names)
    h.revoke_local_sessions.assert_called_once_with({'bob', 'alice'}, invalidate={'bob', 'alice'})
    assert paused['sessions_pending']
    assert h.users_list()['bob'].endswith(':!HASH')
    assert h.users_list()['alice'].endswith(':!test-alice')
    assert all(r['result'] == 'unchanged' for r in request(h, 'preview', kind='pause', members=names)['rows'])
    resumed = apply(h, kind='resume', members=names)
    assert not resumed['sessions_pending']
    assert before == h.PASSWD.read_bytes()
    apply(h, kind='undo', id=resumed['id'])
    assert h.users_list()['bob'].endswith(':!HASH')
    assert h.users_list()['alice'].endswith(':!test-alice')
    h.PASSWD.write_bytes(h.PASSWD.read_bytes().partition(b"# unrelated")[0])
    h.create_backup()


def test_expired_accounts_and_exact_extension_from_preview(accounts, monkeypatch):
    h = accounts
    current = int(time.time())
    meta = h.load_meta()
    meta['users']['bob']['expires_at'] = current - 1
    h.save_meta(meta)
    h.expire_users()
    names = selection(h, 'bob')
    assert request(h, 'preview', kind='resume', members=names)['rows'][0]['result'] == 'expired'
    args = dict(kind='extend', value=30, members=names)
    preview = request(h, 'preview', **args)
    monkeypatch.setattr(time, 'time', lambda: current + 40)
    request(h, 'apply', ticket=preview['ticket'], **args)
    record = h.load_meta()['users']['bob']
    assert record['expires_at'] == preview['rows'][0]['after']['expires_at']
    assert record['status'] == 'active' and h.users_list()['bob'].endswith(':HASH')
    assert request(h, 'preview', kind='extend', value=3650, members=names)['rows'][0]['result'] == 'out_of_range'


def test_limit_selection_skips_disruptive_change_and_rechecks_at_apply(lab):
    h = lab.h
    names = selection(h, 'alice')
    args = dict(kind='limit', value=3, members=names)
    assert request(h, 'preview', **args)['rows'][0]['result'] == 'limit_busy'
    args['value'] = 4
    pending = prepare(h, **args)
    lab.rows.append(session(88, 'Late'))
    with pytest.raises(ValueError, match='management_changed'):
        request(h, 'apply', **pending)
    assert not lab.calls and h.load_meta()['users']['alice']['max_same_clients'] == 10
    lab.rows.pop()
    result = request(h, 'apply', **pending)
    assert result['rows'][0]['after']['max_same_clients'] == 4 and not lab.calls
    assert (h.USER_CONFIG_DIR / 'alice').read_text() == 'max-same-clients = 4\n'
    apply(h, kind='undo', id=result['id'])
    assert (h.USER_CONFIG_DIR / 'alice').read_text() == 'max-same-clients = 10\n'
    lab.clock[0] += 60
    assert request(h, 'preview', **args)['rows'][0]['result'] == 'unavailable'


@pytest.mark.parametrize('kind', ['pause', 'limit', 'group'])
def test_disk_failure_rolls_back_files_history_and_side_effects(accounts, kind):
    h = accounts
    files = [h.PASSWD, h.META, h.USER_CONFIG_DIR / 'bob', h.USER_CONFIG_DIR / 'alice']
    before = [p.read_bytes() for p in files]
    h.revoke_local_sessions = Mock()
    args = {'limit': {'value': 8}, 'group': {'value': 'North'}, 'pause': {}}[kind]
    if kind == 'limit':
        h.limit_sources = lambda registry: ({}, {}, {}, [], [])
    req = prepare(h, kind=kind, members=selection(h, 'alice', 'bob'), **args)
    with patch.object(h, 'save_meta', side_effect=OSError('disk full')), pytest.raises(RuntimeError, match='management_failed'):
        request(h, 'apply', **req)
    assert before == [p.read_bytes() for p in files]
    h.revoke_local_sessions.assert_not_called()


def test_trash_restores_settings_with_fresh_credentials_and_explicit_reactivation(hub):
    h = hub
    assign(h, ONE, 'alice')
    apply(h, kind='dealer', value='Север', members=selection(h, 'alice'))
    call(h, 'set_customer_note', note='private note', **ref(h, 'alice'))
    call(h, 'reset_password', password='private password', **ref(h, 'alice'))
    old = h.load_meta()['users']['alice']
    call(h, 'delete_user', **ref(h, 'alice'))
    trash = request(h, 'overview')['trash'][0]
    assert trash['username'] == 'alice' and not trash['blocked']
    saved = h.load_meta()['management81']
    for private in [old['profile_token'], old['setup_token'], old['setup_password'], 'private password']:
        assert private not in json.dumps(saved)
    h.create_backup()
    with patch.object(h, 'revoke_local_sessions', return_value={'alice'}), pytest.raises(ValueError, match='management_pending'):
        request(h, 'restore', id=trash['id'], password='replacement')
    with patch.object(h, 'creation_tunnel', side_effect=ValueError), pytest.raises(ValueError, match='management_changed'):
        request(h, 'restore', id=trash['id'], password='replacement')
    with patch.object(h, 'reset_local_customer_usage', side_effect=OSError), pytest.raises(RuntimeError, match='management_failed'):
        request(h, 'restore', id=trash['id'], password='replacement')
    assert request(h, 'overview')['trash'] == [trash] and 'alice' not in h.users_list()
    request(h, 'restore', id=trash['id'], password='replacement')
    new = h.load_meta()['users']['alice']
    for k in ('tunnel', 'dealer', 'max_same_clients', 'note'):
        assert new[k] == old[k]
    for k in ('profile_token', 'setup_token', 'setup_password'):
        assert new[k] != old[k]
    assert new['status'] == 'disabled' and h.users_list()['alice'].endswith(':!HASH')
    assert not request(h, 'overview')['trash']
    assert not request(h, 'overview')['history'][0]['undoable']
    call(h, 'enable_user', **ref(h, 'alice'))
    assert call(h, 'customer_setup', token=new['setup_token'])['password'] == 'replacement'
    with pytest.raises(ValueError):
        call(h, 'customer_setup', token=old['setup_token'])
    h.create_backup()


def test_trash_keeps_general_access_when_default_is_now_private(hub):
    h = hub
    call(h, 'add_user', username='bob', password='initial', days=20)
    assert h.general_access(h.load_meta()['users']['bob'])
    call(h, 'delete_user', **ref(h, 'bob'))
    assign(h, ONE, 'alice', default=ONE)
    item = request(h, 'overview')['trash'][0]
    request(h, 'restore', id=item['id'], password='replacement')
    restored = h.load_meta()['users']['bob']
    assert restored['status'] == 'disabled' and h.general_access(restored)
    call(h, 'enable_user', **ref(h, 'bob'))
    assert h.general_access(h.load_meta()['users']['bob'])
    assert h.load_meta()['users']['alice']['tunnel'] == ONE


def test_purge_and_legacy_delete(accounts):
    h = accounts
    call(h, 'delete_user', **ref(h, 'alice'))
    item = request(h, 'overview')['trash'][0]
    request(h, 'purge', id=item['id'])
    with pytest.raises(ValueError, match='management_changed'):
        request(h, 'restore', id=item['id'], password='test')
    call(h, 'delete_user', username='bob')
    assert not request(h, 'overview')['trash']


@pytest.mark.parametrize('payload', [
    {'value': True}, {'value': 0}, {'value': 11}, {'kind': 'invalid'}, {'id': '0' * 32},
    {'kind': 'dealer', 'value': 'hidden\0'}, {'kind': 'group', 'value': 'x' * 49},
    {'kind': 'extend', 'value': False}, {'kind': 'pause', 'value': None},
    {'members': []}, {'members': [{'username': '../tmp', 'profile_token': 'x' * 43}]},
    {'members': [{'username': 'a', 'profile_token': 'x' * 43}] * 2},
    {'members': [{'username': str(i), 'profile_token': 'x' * 43} for i in range(101)]},
])
def test_bad_calls_rejected_on_both_boundaries(accounts, admin, monkeypatch, payload):
    h = accounts
    app, client = admin
    helper = Mock(side_effect=h.locked_action)
    monkeypatch.setattr(app, 'helper', helper)
    data = {**dict(kind='limit', value=5, members=selection(h, 'bob')), **payload}
    with pytest.raises(ValueError, match='management_invalid'):
        request(h, 'preview', **data)
    result = client.post('/api/management81', base_url=BASE, headers=HEADERS, json=dict(action='preview', **data))
    assert result.status_code == 400
    helper.assert_not_called()


def test_admin_route_full_cycle_and_non_disclosure(accounts, admin, monkeypatch):
    h = accounts
    app, client = admin
    monkeypatch.setattr(app, 'helper', h.locked_action)
    def post(data, headers=HEADERS, base=BASE):
        return client.post('/api/management81', base_url=base, headers=headers, json=data)
    args = dict(kind='group', value='  Täze  ', members=selection(h, 'bob'))
    preview = dict(action='preview', **args)
    assert post(preview, {}).status_code == 400
    assert post(preview, base=BASE.replace('https:', 'http:')).status_code == 403
    response = post(preview)
    assert response.status_code == 200 and response.cache_control.no_store
    confirm = dict(action='apply', ticket=response.json['ticket'], **args)
    assert post(confirm).json['rows'][0]['after']['group'] == 'Täze'
    assert post(confirm).status_code == 409
    overview = post(dict(action='overview'))
    assert overview.json['history'][0]['undoable']
    assert args['members'][0]['profile_token'] not in overview.text
    for private in ('stamp', 'setup_token', 'profile_token', 'setup_password', 'ticket'):
        assert private not in overview.text
    assert next(u for u in h.snapshot(h.load_meta()) if u['username'] == 'bob')['group'] == 'Täze'
    apply(h, kind='group', value='', members=args['members'])
    assert not h.load_meta()['users']['bob']['group']


def test_one_inventory_per_batch_and_bounded_history(accounts):
    h = accounts
    meta = h.load_meta()
    names = ['client' + str(i) for i in range(100)]
    with h.PASSWD.open('a') as accounts:
        for i, name in enumerate(names):
            meta['users'][name] = dict(profile_token=f'{i:043d}', max_same_clients=5)
            accounts.write(name + ':*:dummy\n')
    h.save_meta(meta)
    members = selection(h, *names)
    h.limit_sources = Mock(return_value=({}, {}, {}, [], []))
    saved = apply(h, kind='limit', value=2, members=members)
    assert len(saved['rows']) == 100
    assert h.limit_sources.call_count == 2  # once each for preview and confirmation
    for i in range(21):
        apply(h, kind='group', value='B' + str(i), members=members[:2])
    assert len(request(h, 'overview')['history']) == 20
    h.create_backup()


def test_malformed_backup_rejected_before_restore(accounts):
    h = accounts
    call(h, 'delete_user', **ref(h, 'alice'))
    meta = h.load_meta()
    record = meta['management81']['trash'][0]['record']
    record['setup_password'] = 'never permitted here'
    h.save_meta(meta)
    with pytest.raises(ValueError):
        h.create_backup()


@pytest.mark.skipif(not shutil.which('ocpasswd'), reason='requires ocpasswd installed in isolated test host')
def test_real_ocpasswd_batch_and_recovery(customer):
    h = customer
    fake = h.run
    def run(args, input_text=None, timeout=30):
        if args[0] == 'ocpasswd':
            return subprocess.run(args, input=input_text, text=True, capture_output=True, timeout=timeout)
        return fake(args, input_text, timeout)
    h.run = run
    for name in ('real1', 'real2'):
        call(h, 'add_user', username=name, password='fake-only', days=10)
    original = h.PASSWD.read_bytes()
    members = selection(h, 'real1', 'real2')
    apply(h, kind='pause', members=members)
    assert all(h.users_list()[name].rsplit(':', 1)[-1].startswith('!') for name in ('real1', 'real2'))
    apply(h, kind='resume', members=members)
    assert h.PASSWD.read_bytes() == original
    call(h, 'delete_user', **ref(h, 'real1'))
    request(h, 'restore', id=request(h, 'overview')['trash'][0]['id'], password='replacement')
    assert h.users_list()['real1'].rsplit(':', 1)[-1].startswith('!')


def test_external_name_reuse_and_stale_history(accounts):
    h = accounts
    call(h, 'delete_user', **ref(h, 'bob'))
    old = request(h, 'overview')['trash'][0]
    with h.PASSWD.open('a') as f:
        f.write('bob:*:newowner\n')
    assert request(h, 'overview')['trash'][0]['blocked']
    with pytest.raises(ValueError, match='management_conflict'):
        request(h, 'restore', id=old['id'], password='should-not-be-set')
    h.snapshot(h.load_meta())
    assert not request(h, 'overview')['trash']
    assert h.users_list()['bob'].endswith(':newowner')


def test_pause_can_be_undone_until_expiry(accounts, monkeypatch):
    h = accounts
    members = selection(h, 'bob')
    original = h.PASSWD.read_bytes()
    paused = apply(h, kind='pause', members=members)
    assert request(h, 'overview')['history'][0]['undoable']
    apply(h, kind='undo', id=paused['id'])
    assert h.PASSWD.read_bytes() == original
    paused = apply(h, kind='pause', members=members)
    deadline = h.load_meta()['users']['bob']['expires_at']
    monkeypatch.setattr(time, 'time', lambda: deadline)
    assert not request(h, 'overview')['history'][0]['undoable']
    assert request(h, 'preview', kind='undo', id=paused['id'])['rows'][0]['result'] == 'expired'
    assert h.users_list()['bob'].endswith(':!HASH')


def test_synthetic_bulk_performance(installed):
    """For the full local benchmark run MANAGEMENT81_100K=1 pytest -s -k synthetic_bulk_performance."""
    import os
    h = installed
    size = 100000 if os.getenv('MANAGEMENT81_100K') == '1' else 1000
    start = int(time.time())
    def row(i):
        return dict(status='active', profile_token=f'P{i:042d}', setup_token=f'S{i:042d}',
                    max_same_clients=2, expires_at=start + 86400 * 30, created_at=start)
    users = {f'test{i:06d}': row(i) for i in range(size)}
    names = list(users)[::size // 100]
    refs = [dict(username=name, profile_token=users[name]['profile_token']) for name in names]
    h.PASSWD.write_text(''.join(f'{name}:*:fake-credential\n' for name in users))
    h.save_meta({'users': users})
    del users
    args = dict(kind='group', value='Sample', members=refs)
    started = time.perf_counter()
    pending = prepare(h, **args)
    confirmed = time.perf_counter()
    job = request(h, 'apply', **pending)
    finished = time.perf_counter()
    assert len(job['rows']) == 100 and all(r['result'] == 'applied' for r in job['rows'])
    current = h.load_meta()['users']
    assert len(current) == size
    assert {name for name, data in current.items() if data.get('group') == 'Sample'} == set(names)
    assert all(r['status'] == 'active' and r['expires_at'] == start + 86400 * 30 for r in current.values())
    print(json.dumps({'synthetic_accounts': size, 'group_assignments': len(job['rows']),
                      'preview_ms': round((confirmed - started) * 1000, 1),
                      'apply_ms': round((finished - confirmed) * 1000, 1)}))
