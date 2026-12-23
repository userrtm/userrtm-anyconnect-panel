"""Access checks at the deadline and verified revocations, without host services."""
import fcntl
import json
import time
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from test_restore_integration import load_module
from test_tunnel_policy import ONE, TWO, call, customer, installed


def row(name='alice', pid=71, host=ONE):
    return {'ID': pid, 'Username': name, 'vhost': host, 'State': 'connected',
            'raw_connected_at': int(time.time()) - 90}


class Control:
    """Simulate both occtl dialects, including commands acknowledged before exit."""
    def __init__(self, h, *rows):
        self.other = h.run
        self.rows = list(rows)
        self.actions = []
        self.modern = self.sticky = False
        h.run = self

    def __call__(self, args, *inputs, **kw):
        if args[0] != 'occtl':
            return self.other(args, *inputs, **kw)
        assert 0 < kw['timeout'] <= 0.8
        if args[1:] == ['--json', 'show', 'users']:
            return SimpleNamespace(returncode=0, stdout=json.dumps(self.rows))
        op, by, value = args[1:]
        self.actions.append((op, by, value))
        if (op, by) == ('terminate', 'user') and not self.modern:
            return SimpleNamespace(returncode=1, stdout='')
        assert (op, by) in [('terminate', 'user'), ('disconnect', 'id'), ('disconnect', 'user')]
        key = 'ID' if by == 'id' else 'Username'
        if not self.sticky:
            self.rows = [worker for worker in self.rows if str(worker[key]) != value]
        return SimpleNamespace(returncode=0, stdout='')


def expire(h):
    meta = h.load_meta()
    meta['users']['alice']['expires_at'] = int(time.time())
    h.save_meta(meta)


def test_native_login_follows_status_and_deadline_without_waiting_for_a_timer(customer, tmp_path):
    h = customer
    traffic = load_module('gate56', 'helper/panel-traffic')
    traffic.NODE_CONFIG = tmp_path / 'no-node'
    traffic.NODE_REGISTRY = h.NODES
    traffic.GRANTS = tmp_path / 'grants'
    traffic.runpy = SimpleNamespace(run_path=lambda _: vars(h))
    event = {'REASON': 'connect', 'USERNAME': 'alice', 'ID': '51'}
    assert traffic.check_admission(event)
    assert not list(traffic.GRANTS.iterdir())
    expire(h)
    assert not traffic.check_admission(event)
    assert h.load_meta()['users']['alice']['status'] == 'active'  # no sweep yet
    assert not h.users_list()['alice'].endswith('!test-alice')
    for record in ({'status': 'expired'}, {'status': 'disabled'}, {'expires_at': 'invalid'}):
        h.save_meta({'users': {'alice': record}})
        assert not traffic.check_admission(event)
    h.save_meta({'users': {'alice': {'status': 'active'}}})
    h.PASSWD.write_text('alice:*:!test-alice\n')
    assert not traffic.check_admission(event)
    call(h, 'delete_user', username='alice')
    assert not h.load_meta()['users'] and not h.load_meta()['pending_revocations']
    assert not traffic.check_admission(event)
    assert not list(traffic.GRANTS.iterdir())


def test_idle_fast_pass_skips_lock_and_pass_under_contention_defers(customer):
    h = customer
    h.run = Mock(side_effect=AssertionError('unexpected process'))
    h.enforce_shared_limits = Mock(side_effect=AssertionError('unexpected node reconciliation'))
    assert h.fast_expiry_sweep() == {'expired': []}
    assert not h.CUSTOMER_LOCK.exists()
    expire(h)
    with h.CUSTOMER_LOCK.open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        assert h.fast_expiry_sweep() == {'expired': []}
    assert h.load_meta()['users']['alice']['status'] == 'active'


def test_fast_expiry_retries_both_vhost_workers_without_affecting_other_customers(customer):
    h = customer
    control = Control(h, row(), row('alice', 72, TWO), row('bob', 73))
    control.sticky = True
    h.incompatible_tunnel_sessions = h.enforce_shared_limits = Mock(side_effect=AssertionError('expensive pass'))
    expire(h)
    assert h.fast_expiry_sweep() == {'expired': ['alice']}
    assert h.load_meta()['users']['alice']['status'] == 'expired'
    assert h.users_list()['alice'].endswith('!test-alice')
    assert control.actions == [('terminate', 'user', 'alice'), ('disconnect', 'id', '71'),
                               ('disconnect', 'id', '72')]
    attempts = list(control.actions)
    control.sticky = False
    assert h.fast_expiry_sweep() == {'expired': []}
    assert control.actions == attempts * 2
    assert [r['Username'] for r in control.rows] == ['bob']
    h.fast_expiry_sweep()
    assert control.actions == attempts * 2


def test_disable_modern_terminate_rechecks_before_fallback_and_retries(customer):
    h = customer
    control = Control(h, row(), row('alice', 72, TWO), row('bob', 73))
    control.modern = control.sticky = True
    assert call(h, 'disable_user', username='alice')['sessions_pending']
    control.sticky = False
    control.actions.clear()
    h.fast_expiry_sweep()
    assert control.actions == [('terminate', 'user', 'alice')]
    assert [r['Username'] for r in control.rows] == ['bob']
    assert not call(h, 'delete_user', username='alice')['sessions_pending']
    assert control.actions[-2:] == [('terminate', 'user', 'alice')] * 2  # detached cookie


@pytest.mark.parametrize('change', ['owner', 'time', 'host', 'duplicate'])
def test_numeric_fallback_requires_the_same_unambiguous_worker(customer, change):
    h = customer
    target = row()
    control = Control(h, target)
    def switch(args, **kw):
        if args[1:3] == ['terminate', 'user']:
            if change == 'owner':
                target['Username'] = 'bob'
            elif change == 'time':
                target['raw_connected_at'] += 2
            elif change == 'host':
                target['vhost'] = TWO
            else:
                control.rows.append(row('bob', 71))
        return control(args, **kw)
    h.run = switch
    result = call(h, 'delete_user', username='alice')
    assert result['sessions_pending'] is (change != 'owner')
    assert control.actions == [('terminate', 'user', 'alice')]


@pytest.mark.parametrize('report', ['null', '{}', '[{}]', '[{"State":"connected","Username":null}]', 'bad', None])
def test_bad_final_inventory_keeps_delete_pending(customer, report):
    h = customer
    h.sys.stderr = SimpleNamespace(write=lambda _: None)
    control = Control(h, row())
    def fail_read(args, **kw):
        if args[1:] == ['--json', 'show', 'users'] and not control.rows:
            if report is None:
                raise TimeoutError
            return SimpleNamespace(returncode=0, stdout=report)
        return control(args, **kw)
    h.run = fail_read
    assert call(h, 'delete_user', username='alice')['sessions_pending']
    assert h.load_meta()['pending_revocations'] == ['alice']
    h.run = control
    h.fast_expiry_sweep()
    assert h.load_meta()['pending_revocations'] == []


def test_orphan_reappears_after_empty_inventory_and_reuse_is_blocked(customer):
    h = customer
    control = Control(h, row('external', 73))
    call(h, 'delete_user', username='alice')
    assert h.load_meta()['pending_revocations'] == []
    control.sticky = True
    control.rows.append(row())
    with pytest.raises(ValueError, match='still being revoked'):
        call(h, 'add_user', username='alice', password='replacement')
    assert h.load_meta()['pending_revocations'] == ['alice']
    control.sticky = False
    h.fast_expiry_sweep()
    assert not h.load_meta()['pending_revocations']
    # Also recover forgotten worker names without a manual recreation attempt.
    control.rows.append(row('alice', 72))
    h.fast_expiry_sweep()
    assert [r['Username'] for r in control.rows] == ['external']
    assert control.actions[-1] == ('disconnect', 'id', '72')
    call(h, 'add_user', username='alice', password='replacement')


def test_account_recreated_during_off_lock_inspection_is_protected(customer):
    h = customer
    control = Control(h)
    call(h, 'delete_user', username='alice')
    original = h.lost_deletions
    def race(candidates):
        missing = original(candidates)
        assert missing == {'alice'}
        h.lost_deletions = original
        control.rows.clear()
        call(h, 'add_user', username='alice', password='replacement')
        control.actions.clear()
        control.rows.append(row('alice', 101))
        return missing
    h.lost_deletions = race
    control.rows.append(row())
    h.fast_expiry_sweep()
    assert not control.actions and control.rows[0]['ID'] == 101
    assert not h.load_meta()['pending_revocations']


def test_node_checks_local_expiry_and_retries_unconfirmed_commands(customer, tmp_path):
    h = customer
    agent = load_module('node56', 'scripts/node-agent.py')
    for field in ('CONFIG', 'SNAPSHOT', 'PASSWD', 'LIMITS', 'REVOCATIONS'):
        setattr(agent, field, tmp_path / field)
    agent.RUNTIME, agent.TRAFFIC = tmp_path, h.TRAFFIC
    agent.prepare_runtime()
    agent.write_json(agent.CONFIG, {'admission': True})
    account = 'alice:*:$6$example$accountOne'
    agent.PASSWD.write_text(account + '\n')
    accounts = {'alice': [account, int(time.time()), 1]}
    agent.write_json(agent.SNAPSHOT, {'deadline': agent.boot_seconds() + 60, 'accounts': accounts})
    agent.fetch = Mock(side_effect=AssertionError('expired account called panel'))
    assert not agent.request_admission({'event': 'connect', 'username': 'alice'})
    control = Control(h, row())
    control.sticky = True
    def run(*args, **kw):
        if args[0] == 'systemctl':
            return SimpleNamespace(returncode=0)
        return control(list(args), **kw)
    agent.command = run
    agent.apply_accounts(accounts)
    assert agent.PASSWD.read_text() == ''
    assert agent.read_json(agent.REVOCATIONS, []) == ['alice']
    # The next snapshot may restore this name before the old worker leaves.
    # A new login must not be caught in a retry aimed at the previous owner.
    accounts['alice'][1] = 0
    agent.write_json(agent.SNAPSHOT, {'deadline': agent.boot_seconds() + 60, 'accounts': accounts})
    assert not agent.request_admission({'event': 'connect', 'username': 'alice'})
    control.sticky = False
    agent.apply_accounts(accounts)
    assert not control.rows and not agent.REVOCATIONS.exists()
    agent.fetch = Mock(return_value={'allowed': True})
    assert agent.request_admission({'event': 'connect', 'username': 'alice'})
