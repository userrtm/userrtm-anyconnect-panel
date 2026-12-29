"""Drain a specific gateway using isolated profiles, the HTTPS API and real helper locks."""
import json
from types import SimpleNamespace

import pytest

from test_gateway_guard35 import BASE, admin
from test_multi_tunnel51 import THREE, access, enroll_third, fleet, hosts, payload, post, user
from test_restore_integration import load_module
from test_retire69 import retire_request
from test_tunnel_policy import (IP, MAIN, ONE, TWO, assign, call, card, connect, customer, hub,
                                installed, policy, publish)


def request_for(h, *, names=('alice',), destination=TWO, general=False, preview=False):
    mode, keys = ('transfer', [ONE, destination]) if destination else ('detach', [ONE])
    return dict(payload(h, mode, keys, names, preview), general_if_last=general)


def snapshot(h):
    return h.META.read_bytes(), h.PASSWD.read_bytes(), h.TUNNEL.read_bytes()


def test_five_gateways_move_and_detach_twenty_then_retire_two_with_shared_access(hub, admin, monkeypatch):
    h = hub
    four, five = 'four.example.test', 'five.example.test'
    enroll_third(h, monkeypatch)
    for domain, address, prefix in ((four, '8.8.4.4', 'E'), (five, '1.0.0.1', 'F')):
        entry = call(h, 'tunnel_enroll', domain=domain, automatic=True, public_ip=address)
        reply = call(h, 'tunnel_sync', key=entry['key'], wireguard_key=prefix * 43 + '=', forwarding_ready=True)
        monkeypatch.setitem(IP, domain, reply['hub']['address'])
        publish(h, domain)
    for domain in (ONE, TWO, THREE, four, five):
        assign(h, domain)
    access(h, 'all', names=['alice'])
    moving = [f'move{i}' for i in range(10)]
    leaving = [f'leave{i}' for i in range(10)]
    for names, tunnels in ((moving, [ONE, four]), (leaving, [five, TWO])):
        for name in names:
            call(h, 'add_user', username=name, password='fixture', tunnels=tunnels)
    original = h.load_meta()['users']
    passwords = h.PASSWD.read_bytes()
    registry = h.load_tunnels()
    for domain in (ONE, TWO):
        registry['gateways'][domain].update(error='public_timeout', last_seen=0)
    h.save_tunnels(registry)
    for domain, mode, names, routes in ((ONE, 'transfer', moving, [ONE, THREE]), (TWO, 'detach', leaving, [TWO])):
        assert not card(h, domain)['ready'] and card(h, domain)['count'] == 11
        assert post(admin, retire_request(h, domain), '/api/tunnel/remove').json['code'] == 'tunnel_in_use'
        body = dict(payload(h, mode, routes, names), general_if_last=False)
        preview = post(admin, dict(body, preview=True))
        assert {row['username'] for row in preview.json['changes']} == set(names)
        assert post(admin, dict(body, preview_token=preview.json['preview_token'])).status_code == 200
    assert [card(h, key)['count'] for key in (ONE, TWO)] == [1, 1]
    for domain in (ONE, TWO):
        key = call(h, 'tunnel_key', gateway=domain)['key']
        result = post(admin, retire_request(h, domain), '/api/tunnel/remove')
        assert result.status_code == 200 and result.json['status']['removing']
        desired = call(h, 'tunnel_sync', key=key)['desired']
        assert desired['target'] == '' and domain not in hosts(h, 'alice')
        assert call(h, 'tunnel_sync', key=key, applied=desired['id']) == {'desired': None}
        assert call(h, 'tunnel_sync', key=key) is None
    assert set(h.load_tunnels()['gateways']) == {THREE, four, five}
    assert {g['id']: g['count'] for g in policy(h)['gateways']} == {THREE: 11, four: 11, five: 11}
    after = h.load_meta()['users']
    assert original.keys() == after.keys() and passwords == h.PASSWD.read_bytes()
    assert after['alice'] == original['alice'] and set(hosts(h, 'alice')) == {THREE, four, five}
    for name in moving + leaving:
        assert hosts(h, name) == ([THREE, four] if name in moving else [five])
        for field in ('profile_token', 'setup_token'):
            assert original[name][field] == after[name][field]


def test_transfer_drains_offline_source_and_preserves_unrelated_grants(fleet, admin, monkeypatch):
    h = fleet
    enroll_third(h, monkeypatch)
    assign(h, THREE)
    access(h, 'selected', [THREE, ONE])
    access(h, 'selected', [ONE, THREE, TWO], names=['bob'])
    access(h, 'selected', [TWO, ONE], names=['carol'])
    call(h, 'add_user', username='untouched', password='fixture', tunnel=ONE)
    registry = h.load_tunnels()
    registry['gateways'][ONE]['last_seen'] = 0
    h.save_tunnels(registry)
    assert not card(h, ONE)['ready']
    before = snapshot(h)
    records = h.load_meta()['users']
    request = request_for(h, names=['alice', 'bob', 'carol'], preview=True)
    preview = post(admin, request)
    assert preview.status_code == 200 and preview.json['disconnect_count'] == 0
    expected = {'alice': [THREE, TWO], 'bob': [TWO, THREE], 'carol': [TWO]}
    assert {row['username']: row['after'] for row in preview.json['changes']} == expected
    assert snapshot(h) == before
    result = post(admin, dict(request, preview=False, preview_token=preview.json['preview_token']))
    assert result.status_code == 200 and result.json['default'] == ''
    assert snapshot(h)[1:] == before[1:]
    assert h.load_meta()['users']['untouched'] == records['untouched']
    assert card(h, ONE)['count'] == 1 and card(h, TWO)['count'] == 3
    for name, routes in expected.items():
        assert hosts(h, name) == routes and not connect(h, name, ONE)
        assert connect(h, name, TWO) and not connect(h, name, MAIN)
        for field in ('profile_token', 'setup_token'):
            assert h.load_meta()['users'][name][field] == records[name][field]
            assert records[name][field] not in preview.text + result.text
    assert post(admin, dict(request, preview=False, preview_token=preview.json['preview_token'])).json['code'] == 'tunnel_changed'


def test_mixed_detach_requires_explicit_fallback_only_for_last_grant(fleet, admin):
    h = fleet
    assign(h, ONE, 'alice', default=ONE)
    access(h, 'selected', [ONE, TWO], names=['bob'])
    access(h, 'all', names=['carol'])
    request = request_for(h, names=['bob', 'carol', 'alice'], destination=None)
    before = snapshot(h)
    for preview in (True, False):
        assert post(admin, dict(request, preview=preview)).json['code'] == 'tunnel_required'
        assert snapshot(h) == before
    request['general_if_last'] = True
    preview = post(admin, dict(request, preview=True)).json
    assert [row['after'] for row in preview['changes']] == [[TWO], [TWO], []]
    assert [row['before_all'] for row in preview['changes']] == [False, True, False]
    assert not any(row['after_all'] for row in preview['changes'])
    assert snapshot(h) == before
    assert post(admin, dict(request, preview_token=preview['preview_token'])).status_code == 200
    assert card(h, ONE)['count'] == 0 and policy(h)['default'] == ONE
    assert connect(h, 'alice', MAIN) and not connect(h, 'alice', ONE)
    assert 'alice' in h.users_list() and snapshot(h)[1:] == before[1:]
    for name in ('bob', 'carol'):
        assert not user(h, name)['tunnel_all'] and hosts(h, name) == [TWO]
        assert not connect(h, name, MAIN)


def test_dynamic_transfer_requires_managed_remaining_grants(fleet, admin, monkeypatch):
    h = fleet
    access(h, 'all')
    enroll_third(h, monkeypatch)
    before = snapshot(h)
    for destination in (TWO, THREE, None):
        response = post(admin, request_for(h, destination=destination))
        assert response.json['code'] == 'tunnel_manage_first'
    assert snapshot(h) == before
    assign(h, THREE)
    request = request_for(h)
    preview = post(admin, dict(request, preview=True)).json
    change, = preview['changes']
    assert change['before_all'] and not change['after_all']
    assert set(change['after']) == {TWO, THREE}
    assert post(admin, dict(request, preview_token=preview['preview_token'])).status_code == 200
    assert not user(h)['tunnel_all'] and set(hosts(h)) == {TWO, THREE}


def test_health_membership_and_account_identity_are_rechecked_before_writes(fleet, admin):
    h = fleet
    access(h, 'selected', [ONE, TWO], names=['bob'])
    request = request_for(h, names=['alice', 'bob'])
    assert post(admin, dict(request, preview=True)).status_code == 200
    registry = h.load_tunnels()
    registry['gateways'][TWO]['last_seen'] = 0
    h.save_tunnels(registry)
    before = snapshot(h)
    assert request['revision'] == policy(h)['revision']
    # Even bob's already-authorized secondary must be ready as a transfer target.
    for names in (['bob'], ['alice', 'bob']):
        assert post(admin, request_for(h, names=names)).json['code'] == 'tunnel_unavailable'
    bad = request_for(h, names=['alice', 'bob'], destination=None, general=True)
    bad['members'][1]['expected_profile'] = 'Z' * 43
    assert post(admin, bad).json['code'] == 'tunnel_changed'
    outsider = request_for(h, names=['bob', 'carol'], destination=None)
    assert post(admin, outsider).json['code'] == 'tunnel_changed'
    assert snapshot(h) == before


def test_never_treat_an_unmanaged_source_as_an_explicit_assignment(fleet, admin, monkeypatch):
    h = fleet
    access(h, 'all')
    enroll_third(h, monkeypatch)
    before = snapshot(h)
    assert post(admin, dict(request_for(h), tunnels=[THREE, TWO])).json['code'] == 'tunnel_changed'
    assert snapshot(h) == before


def test_source_request_shape_is_checked_in_web_and_helper(fleet, admin):
    h = fleet
    before = snapshot(h)
    plain = payload(h, 'transfer', [ONE, TWO])
    assert admin.post('/api/tunnel-access', json=request_for(h), base_url=BASE).json['code'] == 'invalid_csrf'
    transfer = request_for(h)
    detach = request_for(h, destination=None)
    for invalid in (plain, dict(plain, mode='detach', tunnels=[ONE]),
                    dict(transfer, tunnels=[ONE]), dict(transfer, tunnels=[ONE, ONE]),
                    dict(transfer, general_if_last=0), dict(transfer, general_if_last=True),
                    dict(transfer, mode='selected'), dict(transfer, mode='detach'),
                    dict(detach, general_if_last='false'), dict(detach, general_if_last=None)):
        assert post(admin, invalid).json['code'] == 'tunnel_invalid'
        with pytest.raises(ValueError, match='tunnel_invalid'):
            call(h, 'set_tunnel_access', **invalid)
    assert snapshot(h) == before


def test_missing_source_registration_and_disabled_account_can_still_be_moved(fleet, admin):
    h = fleet
    call(h, 'disable_user', username='alice')
    registry = h.load_tunnels()
    del registry['gateways'][ONE]
    h.save_tunnels(registry)
    before = snapshot(h)
    assert not card(h, ONE)['eligible']
    request = request_for(h)
    preview = post(admin, dict(request, preview=True)).json
    assert post(admin, dict(request, preview_token=preview['preview_token'])).status_code == 200
    assert card(h, ONE)['count'] == 0 and card(h, TWO)['count'] == 2
    assert snapshot(h)[1:] == before[1:]
    assert h.load_meta()['users']['alice']['status'] == 'disabled'
    assert not connect(h, 'alice', TWO)


def test_unreadable_session_inventory_blocks_the_whole_drain(fleet, admin):
    h = fleet
    assign(h, ONE, 'alice', 'bob')
    request = request_for(h, names=['alice', 'bob'])
    assert post(admin, dict(request, preview=True)).status_code == 200
    before = snapshot(h)
    h.run = lambda *a, **k: SimpleNamespace(returncode=1, stdout='')
    assert post(admin, request).json['code'] == 'tunnel_sessions'
    assert snapshot(h) == before


def test_source_transfer_leaves_both_source_and_destination_alive(fleet, admin):
    h = fleet
    access(h, 'selected', [ONE, TWO])
    rows = [{'ID': n, 'Username': name, 'State': 'connected', 'IP': IP[via], 'vhost': via}
            for n, (name, via) in enumerate([('alice', ONE), ('alice', TWO), ('bob', TWO)], 41)]

    def control(args, timeout):
        if args == ['occtl', '--json', 'show', 'users']:
            return SimpleNamespace(returncode=0, stdout=json.dumps(rows))
        pytest.fail('Transferring must never disconnect a worker')

    h.run = control
    request = request_for(h)
    preview = post(admin, dict(request, preview=True)).json
    assert preview['disconnect_count'] == 0 and not preview['changes']
    assert preview['pending'][0]['after'] == [TWO] and preview['pending'][0]['sessions'] == 2
    assert len(rows) == 3
    result = post(admin, dict(request, preview_token=preview['preview_token']))
    assert result.status_code == 200 and result.json['queued'] == 1
    assert [r['ID'] for r in rows] == [41, 42, 43]
    assert h.load_meta()['users']['alice']['tunnels'] == [ONE, TWO]


def test_new_modes_audit_only_counts_after_confirmation(fleet, admin):
    web = load_module('source_access_audit', 'app.py')
    with web.app.test_request_context():
        for destination in (TWO, None):
            payload = dict(request_for(fleet, destination=destination), op='set_tunnel_access')
            web.record_event(dict(payload, preview=True))
            web.record_event(payload)
        rows = web.recent_events()
    assert len(rows) == 2 and rows[0]['detail'] != rows[1]['detail']
    assert all('1 müşteri' in row['detail'] and 'alice' not in row['detail'] for row in rows)
