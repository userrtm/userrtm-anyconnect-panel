"""Owner consent, frozen routes and the expiry timer, on a private synthetic host."""
import fcntl
import json
import os
import sys
import time
from types import SimpleNamespace

import pytest

from test_restore_integration import installed, seed

PROFILE = 'P' * 43
OTHER = 'Q' * 43
NODE = 'a' * 24


@pytest.fixture
def plan(installed):
    h = installed
    h.os.geteuid = os.geteuid
    h.sys.stderr = sys.stderr
    seed(h, 'sam')
    h.NETWORK.write_text(json.dumps({'primary_host': 'main.example.test', 'primary_port': 443}))
    h.PASSWD.write_text('sam:*:$6$example$accountOne\nbob:*:$6$example$accountTwo\n')
    meta = h.load_meta()
    meta['users']['sam'].update(profile_token=PROFILE, created_at=100, nodes=['local'])
    meta['users']['bob'] = dict(profile_token=OTHER, nodes=['local'], status='active')
    h.save_meta(meta)
    h.time = SimpleNamespace(**vars(time))
    h.now = int(time.time())
    h.time.time = lambda: h.now
    h.started = []
    h.start_local_activation = lambda job: h.started.append(job['id']) or 'waiting'

    def operation(action='list', *, name='sam', **extra):
        req = dict(op='device_' + action, username=name,
                   expected_profile=PROFILE if name == 'sam' else OTHER)
        return h.locked_action({**req, **extra})['activation']

    h.request = operation
    h.approve = lambda: operation('schedule', targets=operation()['targets'])
    return h


def unchanged(h):
    return tuple(p.read_bytes() for p in (h.PASSWD, h.CONFIG, h.META, h.NETWORK, h.USER_CONFIG_DIR / 'sam'))


def test_only_one_plan_repeat_confirmation_cancel_and_expiry(plan):
    h = plan
    before = unchanged(h)
    first, other = h.request(), h.request(name='bob')
    active = h.approve()
    path = h._activation_file()
    job = h._activation_read()
    assert active['until'] == h.now + 86400 and path.stat().st_mode & 0o777 == 0o600
    assert PROFILE not in path.read_text() and 'accountOne' not in path.read_text()
    assert not h.request(name='bob')['eligible']
    assert not h.request(name='bob')['scheduled']
    for action, args in [('schedule', dict(targets=first['targets'])),
                         ('schedule', dict(targets=active['targets'])),
                         ('schedule', dict(name='bob', targets=other['targets'])),
                         ('unschedule', dict(name='bob', targets=active['targets'])),
                         ('unschedule', dict(targets=first['targets'])),
                         ('schedule', dict(targets=first['targets'], expected_profile=OTHER))]:
        with pytest.raises(ValueError):
            h.request(action, **args)
        assert h._activation_read() == job
    assert h.request('unschedule', targets=active['targets'])['eligible']
    assert not path.exists() and not h.active_local_activation(job['id'])
    assert h.run_local_activation(job['id']) == 'cancelled'
    next_plan = h.approve()
    assert next_plan['targets'] != active['targets']
    with pytest.raises(ValueError):
        h.request('unschedule', targets=active['targets'])
    current = h._activation_read()
    h.now += 86399
    h.service_local_activation()
    assert h.started == [current['id']]
    h.now += 1
    h.service_local_activation()
    assert h.started == [current['id']] and not h.active_local_activation(current['id'])
    assert not h.request()['scheduled'] and h.request()['eligible']
    assert h.approve()['until'] == h.now + 86400
    assert not any((h.META.parent / 'device-login').glob('enroll-*'))
    assert unchanged(h) == before


@pytest.mark.parametrize('change', [
    'profile', 'password', 'created', 'disabled', 'expired', 'deleted', 'move', 'tunnel',
    'port', 'hostname', 'local-port', 'tunnel-key', 'agent', 'node-endpoint', 'new-public-node',
])
def test_changed_identity_or_grant_cancels_without_automatic_retarget(plan, change):
    h = plan
    meta = h.load_meta()
    row = meta['users']['sam']
    tunnel = 'via.example.test'
    if change == 'tunnel-key':
        row['tunnel'] = tunnel
        h.save_tunnels({'gateways': {tunnel: {'key_hash': 'old'}}})
    if change == 'new-public-node':
        del row['nodes']
    if change in ('agent', 'node-endpoint'):
        row['nodes'].append(NODE)
        node = dict(name='East', host='east.example.test', port=443, admission=True,
                    last_seen=h.now, certificate_expires=h.now + 3600, vpn_ready=True,
                    version='1.8.99', revision='current', checks={'device_gateway': 'off'},
                    token_digest='a' * 64)
        h.save_nodes(dict(nodes={NODE: node}, admission={'epoch': '', 'slots': {}}))
    h.save_meta(meta)
    h.approve()
    job = h._activation_read()
    assert h.active_local_activation(job['id'])
    if change == 'profile':
        row['profile_token'] = 'R' * 43
    elif change == 'password':
        h.PASSWD.write_text(h.PASSWD.read_text().replace('accountOne', 'replacement'))
    elif change == 'created':
        row['created_at'] += 1
    elif change == 'disabled':
        row['status'] = 'disabled'
    elif change == 'expired':
        row['expires_at'] = h.now
    elif change == 'deleted':
        del meta['users']['sam']
    elif change == 'move':
        row['pending_move'] = {'id': 'moving'}
    elif change == 'tunnel':
        row['tunnel'] = tunnel
    elif change in ('port', 'hostname'):
        h.NETWORK.write_text(json.dumps({'primary_host': 'main.example.test' if change == 'port' else 'new.example.test',
                                        'primary_port': 9443 if change == 'port' else 443}))
    elif change == 'local-port':
        h.CONFIG.write_text('tcp-port = 9443\n')
    elif change == 'tunnel-key':
        h.save_tunnels({'gateways': {tunnel: {'key_hash': 'new'}}})
    elif change in ('agent', 'node-endpoint'):
        node.update({'token_digest': 'b' * 64} if change == 'agent' else {'host': 'west.example.test'})
        h.save_nodes(dict(nodes={NODE: node}, admission={'epoch': '', 'slots': {}}))
    else:
        h.save_nodes(dict(nodes={NODE: dict(name='East', host='east.example.test', port=443)}))
    h.save_meta(meta)
    before = unchanged(h)
    h.service_local_activation()
    assert not h._activation_file().exists() and not h.started
    assert h.run_local_activation(job['id']) == 'cancelled'
    assert unchanged(h) == before


@pytest.mark.parametrize('fault', ['bad-json', 'deep', 'duplicate', 'extra', 'wrong-type', 'empty',
                                   'repeat', 'outside', 'failed-outside', 'permissions', 'symlink'])
def test_bad_queue_cannot_start_service_or_break_ordinary_work(plan, fault):
    h = plan
    h.approve()
    path = h._activation_file()
    job = h._activation_read()
    before = unchanged(h)
    if fault == 'bad-json':
        path.write_text('{')
    elif fault == 'deep':
        path.write_text('[' * 1600 + ']' * 1600)
    elif fault == 'duplicate':
        path.write_text('{"pending":[],' + path.read_text()[1:])
    elif fault == 'permissions':
        path.chmod(0o644)
    elif fault == 'symlink':
        path.unlink()
        path.symlink_to(h.PASSWD)
    else:
        changes = {'extra': {'force': True}, 'wrong-type': {'owner': []}, 'empty': {'pending': []},
                   'repeat': {'pending': ['local'] * 2}, 'outside': {'pending': ['local', NODE]},
                   'failed-outside': {'failed': [NODE]}}
        path.write_text(json.dumps(dict(job, **changes[fault])))
    h.service_local_activation()
    assert not h.started and h.run_local_activation(job['id']) in ('failed', 'cancelled')
    assert h._activation_for_node(NODE, h.load_nodes(), h.load_meta()['users'], {}, 'r', 0, {}, False) == {}
    data = h.locked_action(dict(op='device_list', username='sam', expected_profile=PROFILE))
    assert not data['until'] and not data['devices']
    assert unchanged(h) == before


def test_timer_waits_for_lock_and_failure_is_one_shot_until_new_consent(plan):
    h = plan
    before = unchanged(h)
    active = h.approve()
    h.start_local_activation = lambda job: h.started.append(job['id']) or 'failed'
    with h.CUSTOMER_LOCK.open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        h.service_local_activation()
    assert not h.started
    for _ in range(3):
        h.service_local_activation()
    assert len(h.started) == 1 and h.request()['failed']
    h.request('unschedule', targets=active['targets'])
    h.approve()
    h.service_local_activation()
    assert len(set(h.started)) == 2 and unchanged(h) == before


def test_late_failure_cannot_poison_replacement_request(plan):
    h = plan
    active = h.approve()

    def overlap(job):
        h.request('unschedule', targets=active['targets'])
        h.approve()
        assert job['id'] != h._activation_read()['id']
        return 'failed'

    h.start_local_activation = overlap
    h.service_local_activation()
    assert h.request()['scheduled'] and not h.request()['failed']
