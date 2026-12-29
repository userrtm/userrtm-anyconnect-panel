"""Expired profile cleanup with real customer locks, local SQLite and isolated files."""
import fcntl
import hashlib
import io
import json
import sqlite3
import time
from contextlib import closing
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest

from test_customer_integrity import customer, installed, load_module
from test_node_isolation import fleet
from test_tunnel_policy import call, ref
from test_management81 import request

DAY = 86400
END = 1800001234


@pytest.fixture
def expired(customer):
    h = customer
    h.sys.stderr = io.StringIO()
    h.time = SimpleNamespace(**vars(time))
    h.now = END - 3600
    h.time.time = lambda: h.now
    h.traffic = load_module('retention_traffic', 'helper/panel-traffic')
    h.traffic.time = h.time
    h.traffic.live_sessions = Mock(return_value=[])
    h.runpy = SimpleNamespace(run_path=lambda _: vars(h.traffic))
    with closing(sqlite3.connect(h.PANEL_DATABASE)) as db, db:
        db.execute('CREATE TABLE setup_device_reports (username TEXT PRIMARY KEY, model TEXT NOT NULL, '
                   'platform TEXT NOT NULL, reported_at REAL NOT NULL, setup_hash TEXT)')
    call(h, 'add_user', username='trial', password='trial-private', expires_at=END)
    h.now = END
    assert h.expire_users() == ['trial']
    return h


def policy(h, days, previous=0):
    due = h.expiry_retention_view(h.load_meta()).get('due' + str(days), 0)
    return call(h, 'expiry_retention', days=days, expected_days=previous, due=due)


def state(h):
    return [p.read_bytes() for p in (h.META, h.PASSWD, h.USER_CONFIG_DIR / 'trial')]


def test_manual_by_default_never_prolongs_access_or_removes_old_profiles(expired):
    h = expired
    h.now += 400 * DAY
    before = state(h)
    assert h.expiry_retention_view(h.load_meta()) == {'days': 0, 'due3': 1, 'due7': 1}
    assert h.sweep_expired_profiles() == 0 and state(h) == before
    h.traffic.live_sessions.assert_not_called()
    assert not h.tunnel_allows(h.load_meta(), 'local', {'username': 'trial'})
    assert h.users_list()['trial'].rsplit(':', 1)[-1].startswith('!')


@pytest.mark.parametrize('days', [3, 7])
def test_exact_deadline_uses_original_expiry_only_on_timer(expired, days, capsys):
    h = expired
    policy(h, days)
    h.now += days * DAY - 1
    call(h, 'set_customer_note', **ref(h, 'trial'), note='last minute edit')
    assert h.sweep_expired_profiles() == 0
    assert h.expiry_retention_view(h.load_meta())['due' + str(days)] == 0
    h.now += 1
    assert h.expiry_retention_view(h.load_meta())['due' + str(days)] == 1
    h.fast_expiry_sweep()
    h.expire_users()
    assert 'trial' in h.load_meta()['users']
    h.sys.argv = ['helper', '--expire']
    h.main()
    assert json.loads(capsys.readouterr().out)['data']['recycled'] == 1
    assert set(h.load_meta()['users']) == set(h.users_list()) == {'alice'}
    assert not (h.USER_CONFIG_DIR / 'trial').exists()
    assert h.sweep_expired_profiles() == 0


def test_policy_is_compared_against_both_confirmed_setting_and_count(expired):
    h = expired
    h.now += 3 * DAY
    with pytest.raises(ValueError, match='retention_changed'):
        call(h, 'expiry_retention', days=3, expected_days=0, due=0)
    assert policy(h, 3) == {'days': 3, 'due3': 1, 'due7': 0}
    assert 'trial' in h.users_list()  # Saving the setting has no deletion side effect.
    with pytest.raises(ValueError, match='retention_changed'):
        call(h, 'expiry_retention', days=7, expected_days=0, due=0)
    assert policy(h, 7, previous=3)['days'] == 7
    assert h.sweep_expired_profiles() == 0
    h.now += 4 * DAY
    policy(h, 0, previous=7)
    assert not h.sweep_expired_profiles() and 'trial' in h.users_list()


@pytest.mark.parametrize('change', [
    {'days': True}, {'days': '3'}, {'days': 7.0}, {'days': 4}, {'days': None},
    {'expected_days': False}, {'due': False}, {'due': -1}, {'due': '0'}, {'username': 'trial'},
])
def test_reject_invalid_settings_before_write(expired, change):
    h = expired
    before = state(h)
    with pytest.raises(ValueError, match='retention_invalid'):
        call(h, 'expiry_retention', **{**dict(days=3, expected_days=0, due=0), **change})
    assert state(h) == before


@pytest.mark.parametrize('change', ['cancel', 'extend', 'unlimited', 'disabled', 'reuse', 'password', 'later_deadline'])
def test_change_between_initial_snapshot_and_locked_read_cancels_removal(expired, change):
    h = expired
    h.now += 8 * DAY
    policy(h, 3)
    load = h.load_meta

    def snapshot_then_edit():
        initial = load()
        h.load_meta = load
        if change == 'cancel':
            policy(h, 0, previous=3)
        elif change == 'extend':
            call(h, 'extend_expiry', **ref(h, 'trial'), renew_from=END, add_days=30)
        elif change == 'unlimited':
            call(h, 'set_expiry', **ref(h, 'trial'), expected_expiry=END, days=None)
        elif change == 'password':
            call(h, 'reset_password', **ref(h, 'trial'), password='replacement')
            assert load()['users']['trial']['setup_token'] != initial['users']['trial']['setup_token']
        elif change == 'reuse':
            # Reuse the name and the exact expiry timestamp. The account identity differs.
            call(h, 'delete_user', **ref(h, 'trial'))
            h.now = END - 60
            call(h, 'add_user', username='trial', password='new', expires_at=END)
            h.now = END + 8 * DAY
            assert h.expire_users() == ['trial']
            assert ref(h, 'trial')['expected_profile'] != initial['users']['trial']['profile_token']
        else:
            meta = load()
            if change == 'disabled':
                meta['users']['trial']['status'] = 'disabled'
            else:
                meta['users']['trial']['expires_at'] += DAY  # Still due, but deadline changed.
            h.save_meta(meta)
        return initial

    h.load_meta = snapshot_then_edit
    assert h.sweep_expired_profiles() == 0
    assert h.load_meta is load and 'trial' in h.users_list()
    h.traffic.live_sessions.assert_not_called()
    assert not request(h, 'overview')['trash']
    if change in ('extend', 'unlimited'):
        row = load()['users']['trial']
        assert row['status'] == 'active'
        assert row['expires_at'] == (h.now + 30 * DAY if change == 'extend' else None)


@pytest.mark.parametrize('credential', ['missing', 'unlocked', 'duplicate', 'mismatched'])
def test_uncertain_password_ownership_never_deletes(expired, credential):
    h = expired
    policy(h, 3)
    h.now += 3 * DAY
    line = h.users_list()['trial']
    replacement = {'missing': '', 'unlocked': line.replace('!', ''),
                   'duplicate': line + '\n' + line, 'mismatched': 'trial:*:!other-record'}[credential]
    h.PASSWD.write_text(h.PASSWD.read_text().replace(line, replacement))
    before = state(h)
    assert h.sweep_expired_profiles() == 0
    assert state(h) == before


@pytest.mark.parametrize('busy', ['lock', 'unavailable', 'active', 'bad_inventory'])
def test_cleanup_defers_until_it_can_verify_no_sessions(expired, busy):
    h = expired
    h.now += 7 * DAY
    policy(h, 7)
    before = state(h)
    with h.CUSTOMER_LOCK.open('a') as lock:
        if busy == 'lock':
            fcntl.flock(lock, fcntl.LOCK_EX)
        elif busy == 'unavailable':
            h.traffic.live_sessions.return_value = None
        elif busy == 'active':
            h.traffic.live_sessions.return_value = [
                dict(Username='trial', State='connected', ID=33, raw_connected_at=h.now - 10)]
        else:
            h.traffic.live_sessions.return_value = [{}]
        with patch.object(h, 'run', return_value=SimpleNamespace(returncode=0, stdout='active')):
            assert h.sweep_expired_profiles() == 0
        if busy == 'active':
            assert 'cleanup deferred' not in h.sys.stderr.getvalue()
    assert state(h) == before
    h.traffic.live_sessions.return_value = []
    assert h.sweep_expired_profiles() == 1


@pytest.mark.parametrize('failed_step', ['save_meta', 'reset_node_customer_usage', 'reset_local_customer_usage'])
def test_rollback_restores_customer_files_and_retry_succeeds(expired, failed_step):
    h = expired
    policy(h, 3)
    h.now += 3 * DAY
    before = state(h)
    with patch.object(h, failed_step, side_effect=OSError('disk full')):
        assert h.sweep_expired_profiles() == 0
    assert state(h) == before
    assert not request(h, 'overview')['trash']
    assert h.sweep_expired_profiles() == 1


def test_recycle_preserves_settings_only_and_restores_disabled_with_new_credentials(expired):
    h = expired
    policy(h, 3)
    call(h, 'set_customer_note', **ref(h, 'trial'), note='admin note')
    old = h.load_meta()['users']['trial']
    old_hint = hashlib.sha256(old['setup_token'].encode()).hexdigest()
    with closing(sqlite3.connect(h.PANEL_DATABASE)) as db, db:
        db.executemany("INSERT INTO setup_device_reports VALUES (?, 'phone', 'android', 1, ?)",
                       [('trial', old_hint), ('alice', old_hint)])
    h.now += 3 * DAY
    assert h.sweep_expired_profiles() == 1
    with closing(sqlite3.connect(h.PANEL_DATABASE)) as db:
        assert db.execute('SELECT username, setup_hash FROM setup_device_reports').fetchall() == [('alice', old_hint)]
    [saved] = h.load_meta()['management81']['trash']
    for secret in ('trial-private', old['setup_password'], old['profile_token'], old['setup_token']):
        assert secret not in json.dumps(saved)
    request(h, 'restore', id=saved['id'], password='replacement')
    new = h.load_meta()['users']['trial']
    assert new['status'] == 'disabled' and new['note'] == old['note'] and new['expires_at'] == END
    assert all(new[key] != old[key] for key in ('profile_token', 'setup_token', 'setup_password'))
    assert not h.sweep_expired_profiles() and 'trial' in h.users_list()
    assert not h.tunnel_allows(h.load_meta(), 'local', {'username': 'trial'})


def test_stale_node_defers_then_resynced_nodes_allow_cleanup(fleet, monkeypatch):
    from test_devices_customers import CustomerTests

    h, nodes = fleet
    h.sys.stderr = io.StringIO()
    commands = CustomerTests()
    commands.commands = []
    h.run = commands.fake_run
    traffic = load_module('retention_node_traffic', 'helper/panel-traffic')
    traffic.live_sessions = lambda **kwargs: []
    h.runpy = SimpleNamespace(run_path=lambda _: vars(traffic))
    clock = [END]
    monkeypatch.setattr(time, 'time', lambda: clock[0])
    meta = h.load_meta()
    meta['users']['alice'].update(profile_token='A' * 43, expires_at=END)
    h.save_meta(meta)
    assert h.expire_users() == ['alice']
    policy(h, 3)
    for node in nodes:
        node.agent.synchronize()
        node.agent.synchronize()
    clock[0] += 3 * DAY
    nodes[0].agent.synchronize()
    assert h.sweep_expired_profiles() == 0
    assert 'alice' in h.users_list()
    nodes[1].agent.synchronize()
    assert h.sweep_expired_profiles() == 1
    assert set(h.users_list()) == {'bob'}


def test_timer_bounds_removals_and_honors_manual_change_on_next_tick(expired):
    h = expired
    h.time.monotonic = lambda: 100  # Exercise the count cap independently of host load.
    h.now = END - 3600
    for i in range(10):
        call(h, 'add_user', username=f'old{i}', password='private', expires_at=END - 10 + i)
    h.now = END + 3 * DAY
    assert len(h.expire_users()) == 10
    assert policy(h, 3)['due3'] == 11
    assert h.sweep_expired_profiles() == 10
    assert set(h.users_list()) == {'alice', 'trial'}  # Oldest deadlines first.
    policy(h, 0, previous=3)
    assert h.sweep_expired_profiles() == 0
    assert 'trial' in h.users_list()


def test_backup_validates_policy_and_invalid_value_never_enables_cleanup(expired, tmp_path):
    h = expired
    policy(h, 7)
    _, backup = h.create_backup(tmp_path / 'retention.zip')
    bundle, manifest = h.validate_backup_archive(backup)
    with bundle:
        assert h.validate_backup_payload(bundle, manifest)['expiry_retention_days'] == 7
    invalid = dict(h.load_meta(), expiry_retention_days='3')
    h.save_meta(invalid)
    h.now += 30 * DAY
    assert h.expiry_retention_view(invalid)['days'] == 0
    with pytest.raises(ValueError, match='retention_invalid'):
        h.create_backup(tmp_path / 'bad.zip')
    with pytest.raises(ValueError, match='retention_invalid'):
        h.sweep_expired_profiles()
    assert 'trial' in h.users_list()
