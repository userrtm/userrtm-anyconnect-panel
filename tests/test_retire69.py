"""Restricted entry retirement through the Flask endpoint and real account locks."""
import fcntl
import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

import pytest

from test_gateway_guard35 import BASE, admin, post
from test_multi_tunnel51 import access, hosts
from test_tunnel_policy import (MAIN, ONE, TWO, assign, call, card, connect, customer,
                                hub, installed, policy, ref)


def retire_request(h, source=ONE):
    registration = call(h, 'tunnel_status', gateway=source)['registration']
    return dict(gateway=source, registration=registration, force=False,
                revision=policy(h)['revision'], retire=True)


def files(h):
    return h.META.read_bytes(), h.TUNNEL.read_bytes(), h.PASSWD.read_bytes()


def test_empty_last_private_gateway_stays_private_until_delivery_and_after_ack(hub, admin):
    h = hub
    h.NETWORK.write_text(json.dumps({'primary_host': ONE, 'backup_host': MAIN}))
    assign(h, ONE, default=ONE)
    key = call(h, 'tunnel_key', gateway=ONE)['key']
    before = files(h)
    body = retire_request(h)
    # Neither the old delete nor the old forced delete counts as an explicit retirement.
    for force in (False, True):
        response = post(admin, 'remove', gateway=ONE, registration=body['registration'], force=force)
        assert response.status_code == 409 and response.json['code'] == 'tunnel_in_use'
    assert files(h) == before
    reply = post(admin, 'remove', **body)
    assert reply.status_code == 200 and key not in reply.text
    status = reply.json['status']
    assert status['removing'] and status['desired']['target'] == ''
    assert status['registration'] != body['registration']
    assert policy(h)['default'] == '' and 'tunnel_policy' not in h.load_meta()
    assert [g['id'] for g in policy(h)['gateways']] == [TWO]
    assert h.PASSWD.read_bytes() == before[2]
    assert connect(h, 'alice', TWO) and connect(h, 'alice', MAIN)
    assert not connect(h, 'alice', ONE, vhost=MAIN)
    assert not connect(h, 'alice', MAIN, vhost=ONE)
    assert ONE not in hosts(h)
    assert post(admin, 'remove', **body).json['code'] == 'tunnel_changed'
    off = call(h, 'tunnel_sync', key=key)['desired']
    assert off == status['desired']
    assert not connect(h, 'alice', ONE)
    assert call(h, 'tunnel_sync', key=key, applied=off['id']) == {'desired': None}
    assert ONE not in h.load_tunnels()['gateways']
    assert call(h, 'tunnel_sync', key=key) is None
    assert not connect(h, 'alice', ONE)
    assert connect(h, 'alice', TWO)


def test_dynamic_grants_keep_remaining_access_and_unrelated_default(hub, admin):
    h = hub
    assign(h, ONE)
    assign(h, TWO, default=TWO)
    access(h, 'all')
    assert card(h, ONE)['count'] == 1
    original = h.load_meta()['users']
    assert post(admin, 'remove', **retire_request(h)).status_code == 200
    assert h.load_meta()['users'] == original
    assert policy(h)['default'] == TWO
    assert hosts(h) == [TWO]
    assert connect(h, 'alice', TWO) and not connect(h, 'alice', ONE)
    h.create_backup()
    before = files(h)
    refusal = post(admin, 'remove', **retire_request(h, TWO))
    assert refusal.status_code == 409 and refusal.json['code'] == 'tunnel_required'
    assert files(h) == before


def test_explicit_primary_secondary_expired_and_disabled_assignments_block_retirement(hub, admin):
    h = hub
    assign(h, ONE, 'alice')
    assign(h, TWO)
    for order in ([ONE], [TWO, ONE]):
        access(h, 'selected', order)
        for status in ('active', 'expired', 'disabled'):
            meta = h.load_meta()
            meta['users']['alice']['status'] = status
            h.save_meta(meta)
            before = files(h)
            response = post(admin, 'remove', **retire_request(h))
            assert response.status_code == 409 and response.json['code'] == 'tunnel_in_use'
            assert files(h) == before


def test_unreachable_source_can_retire_and_use_existing_confirmed_cleanup_after_timeout(hub, admin):
    h = hub
    assign(h, ONE)
    gates = h.load_tunnels()
    state = gates['gateways'][ONE]
    state.update(error='public_timeout', last_seen=0)
    h.save_tunnels(gates)
    body = retire_request(h)
    assert not card(h, ONE)['ready']
    assert post(admin, 'remove', **body).json['status']['removing']
    gates = h.load_tunnels()
    gates['gateways'][ONE]['progress']['requested_at'] -= 2 * h.TUNNEL_TIMEOUT
    h.save_tunnels(gates)
    status = call(h, 'tunnel_status', gateway=ONE)
    assert status['phase'] == 'unconfirmed' and status['can_force_remove']
    assert not connect(h, 'alice', ONE)
    old = post(admin, 'remove', gateway=ONE, force=True, registration=body['registration'])
    assert old.status_code == 409 and old.json['code'] == 'tunnel_changed'
    with patch.object(h, 'run') as command:
        result = post(admin, 'remove', gateway=ONE, force=True, registration=status['registration'])
    command.assert_called_once_with(['wg', 'set', 'userrtm-hub', 'peer', state['hub_key'], 'remove'], timeout=3)
    assert result.status_code == 200 and result.json['status']['domain'] is None
    assert not connect(h, 'alice', ONE)
    assert h.load_tunnels()['gateways'] == {TWO: gates['gateways'][TWO]}


def test_confirmation_identity_and_revision_are_mandatory(hub, admin):
    h = hub
    assign(h, ONE)
    body = retire_request(h)
    before = files(h)
    assert admin.post('/api/tunnel/remove', json=body, base_url=BASE).json['code'] == 'invalid_csrf'
    for key in ('registration', 'revision', 'gateway', 'force', 'retire'):
        missing = {k: v for k, v in body.items() if k != key}
        assert post(admin, 'remove', **missing).status_code == 400
    for change in (dict(force=True), dict(force=0), dict(retire=False), dict(retire=1),
                   dict(revision=''), dict(registration=''), dict(force_remove=True)):
        assert post(admin, 'remove', **{**body, **change}).status_code == 400
    for change in (dict(revision='a'*64), dict(registration='b'*64), dict(gateway=TWO)):
        assert post(admin, 'remove', **{**body, **change}).json['code'] == 'tunnel_changed'
    assert post(admin, 'remove', **retire_request(h, TWO)).json['code'] == 'tunnel_changed'
    with h.CONFIG_LOCK.open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        assert post(admin, 'remove', **body).json['code'] == 'tunnel_changed'
    assert files(h) == before
    assign(h, ONE, default=ONE)
    assert post(admin, 'remove', **body).json['code'] == 'tunnel_changed'
    gates = h.load_tunnels()
    gates['gateways'][ONE]['replacement'] = dict(expires_at=int(time.time()) + 500,
                                                public_ip='9.9.9.9', key_hash='a'*64)
    h.save_tunnels(gates)
    before = files(h)
    assert post(admin, 'remove', **retire_request(h)).json['code'] == 'tunnel_changed'
    assert files(h) == before


@pytest.mark.parametrize('operation', ['save_meta', 'save_tunnels'])
def test_write_failure_rolls_back_both_files(hub, operation):
    h = hub
    assign(h, ONE, default=ONE)
    body = retire_request(h)
    before = files(h)
    with patch.object(h, operation, side_effect=OSError('disk full')), pytest.raises(OSError):
        call(h, 'tunnel_remove', **body)
    assert files(h) == before
    assert not connect(h, 'alice', ONE)
    assert not list(h.META.parent.glob('.customer-change-*'))


def test_new_assignment_and_retirement_cannot_both_win(hub):
    h = hub
    assign(h, ONE)
    body = retire_request(h)
    move = dict(tunnel=ONE, revision=body['revision'], **ref(h, 'alice'))
    barrier = threading.Barrier(2)

    def submit(request):
        barrier.wait(timeout=5)
        try:
            call(h, request[0], **request[1])
        except ValueError as exc:
            assert str(exc) == 'tunnel_changed'
            return False
        return True

    with ThreadPoolExecutor(max_workers=2) as pool:
        removed, assigned = pool.map(submit, [('tunnel_remove', body), ('set_user_tunnel', move)])
    assert removed != assigned
    assert connect(h, 'alice', ONE) is assigned
    assert call(h, 'tunnel_status', gateway=ONE)['removing'] is removed
