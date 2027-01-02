"""Role changes through the real admin, agent and locked helper interfaces.

All registries, credentials and usage data live under pytest's temporary root.
No service, network host or existing customer installation is accessed.
"""
import base64
import hashlib
import json
import re
import socket
import time
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from test_gateway_guard35 import BASE, HEADERS, admin
from test_node_access74 import apply, enroll, sync
from test_restore_integration import load_module
from test_tunnel_policy import IP, MAIN, ONE, TWO, assign, call, customer, hub, installed

ISSUE = '/api/servers/conversion-code'
CONVERT = '/api/servers/convert'
EAST = 'east.example.test'
WG = base64.b64encode(b'g' * 32).decode()


def gateway_report(public_key):
    return dict(wireguard_key=public_key, forwarding_ready=True,
                checks={'wg_handshake': True, 'wg_handshake_at': int(time.time())})


def node_report():
    return dict(checks={'admission': True}, vpn_ready=True, version='1.8.107',
                telemetry={'sessions': 0}, certificate_expires=int(time.time()) + 86400)


def account(h, name, **options):
    call(h, 'add_user', username=name, password='synthetic', **options)
    # The stock fake ocpasswd writes the short string HASH, which an agent
    # correctly rejects. Exercise the real snapshot validator with a test line.
    h.PASSWD.write_text(h.PASSWD.read_text().replace(':HASH\n', ':$6$example$synthetic\n'))


def agent_post(lab, path, key, body):
    return lab.client.post(path, base_url=BASE, headers={'Authorization': 'Bearer ' + key}, json=body)


@pytest.fixture
def lab(hub, admin, monkeypatch):
    h = hub
    h.NETWORK.write_text(json.dumps({'primary_host': MAIN, 'subscription_base_url': BASE}))
    addresses = {ONE: '8.8.8.8', TWO: '1.1.1.1', EAST: '9.9.9.9'}
    def lookup(host, port, *args, **kwargs):
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, '', (addresses[host], port))]
    monkeypatch.setattr(h.socket, 'getaddrinfo', lookup)
    h.gateway_ip_matches = Mock(side_effect=lambda host, ip: addresses[host] == ip)
    h.public_endpoint_checks = Mock(return_value={'endpoint_dns': True, 'endpoint_tcp': True, 'endpoint_tls': True})
    account(h, 'bob')
    assign(h, ONE, 'alice')
    assign(h, TWO, 'bob')
    west = enroll(h, 'west', private=True, report=True)
    apply(h, 'add', [west['id']])
    sync(h, west)
    key = call(h, 'tunnel_key', gateway=ONE)['key']
    call(h, 'tunnel_sync', key=key, **gateway_report('A' * 43 + '='))
    h.read_tunnel_sessions = Mock(return_value=[])
    h.close_tunnel_sessions = Mock(side_effect=AssertionError('A conversion must never disconnect a worker'))
    return SimpleNamespace(h=h, admin=admin, client=admin.application.test_client(), west=west,
                           source='gateway', target='node', key=key, id=ONE, host=ONE)


def use_node(lab, private=True, *, assigned=True):
    h = lab.h
    east = enroll(h, 'east', private=private, report=True)
    if assigned:
        apply(h, 'add', [east['id']])
    sync(h, lab.west)
    sync(h, east)
    report = node_report()
    revision = call(h, 'sync_node', key=east['key'], **report)['revision']
    call(h, 'sync_node', key=east['key'], revision=revision, **report)
    lab.source, lab.target = 'node', 'gateway'
    lab.id, lab.host, lab.key = east['id'], EAST, east['key']


def code_body(lab):
    return dict(source=lab.source, id=lab.id, host=lab.host)


def issue(lab):
    response = lab.admin.post(ISSUE, base_url=BASE, headers=HEADERS, json=code_body(lab))
    assert response.status_code == 200, response.json
    info = response.json
    assert re.fullmatch(r'R1-[A-Za-z0-9_-]{43}', info['code'])
    assert info['expires_at'] > time.time()
    assert (info['host'], info['port'], info['source'], info['target']) == (lab.host, 443, lab.source, lab.target)
    assert 'no-store' in response.headers['Cache-Control']
    assert lab.key not in response.text
    lab.code = info['code']


def payload(lab, phase):
    body = dict(source=lab.source, target=lab.target, code=lab.code, phase=phase)
    if phase == 'switch' and lab.target == 'gateway':
        body['wireguard_key'] = WG
    return body


def step(lab, phase, expected):
    response = agent_post(lab, CONVERT, lab.key, payload(lab, phase))
    assert response.status_code == 200, response.json
    result = response.json
    assert (result['state'], result['host'], result['port']) == (expected, lab.host, 443)
    assert lab.key not in response.text and lab.code not in response.text
    assert lab.h.load_meta()['users']['alice']['profile_token'] not in response.text
    if phase != 'switch':
        assert 'key' not in result
    return result


def switch(lab):
    issue(lab)
    step(lab, 'prepare', 'prepared')
    result = step(lab, 'switch', 'switched')
    assert result['key'] and result['key'] != lab.key
    return result


def check_kept(lab, before, passwd):
    h = lab.h
    users = h.load_meta()['users']
    assert users['bob'] == before['bob']
    assert h.PASSWD.read_bytes() == passwd
    for key in ('profile_token', 'setup_token', 'max_same_clients', 'status'):
        assert users['alice'][key] == before['alice'][key]
    assert lab.west['id'] in users['alice']['nodes']
    assert 'alice' in sync(h, lab.west)
    h.close_tunnel_sessions.assert_not_called()
    return users['alice']


def test_conversion_code_is_admin_only_and_old_registration_must_match(lab):
    h = lab.h
    body = code_body(lab)
    guest = lab.admin.application.test_client()
    with guest.session_transaction(base_url=BASE) as session:
        session['csrf'] = HEADERS['X-CSRF-Token']
    assert guest.post(ISSUE, base_url=BASE, headers=HEADERS, json=body).status_code == 401
    assert lab.admin.post(ISSUE, base_url=BASE, json=body).status_code == 400
    assert lab.admin.post(ISSUE, base_url=BASE.replace('https:', 'http:'), headers=HEADERS, json=body).status_code != 200
    before = h.load_meta()['users']
    for changes in ({'source': 'unsupported'}, {'id': []}, {'host': TWO}, {'op': 'unexpected'}):
        response = lab.admin.post(ISSUE, base_url=BASE, headers=HEADERS, json={**body, **changes})
        assert response.status_code in (400, 409) and 'code' in response.json
        assert 'R1-' not in response.text
    issue(lab)
    body = payload(lab, 'prepare')
    assert lab.client.post(CONVERT, base_url=BASE, json=body).status_code == 401
    other = call(h, 'tunnel_key', gateway=TWO)['key']
    failed = agent_post(lab, CONVERT, other, body)
    assert failed.status_code in (400, 401, 403, 409) and other not in failed.text
    for changes in ({'source': 'node'}, {'target': 'gateway'}, {'phase': 'unknown'},
                    {'wireguard_key': WG}, {'op': 'unexpected'}, {'code': 'R1-' + '0' * 43}):
        failed = agent_post(lab, CONVERT, lab.key, {**body, **changes})
        assert failed.status_code in (400, 401, 403, 409)
        assert lab.key not in failed.text and lab.code not in failed.text
    assert h.load_meta()['users'] == before
    step(lab, 'prepare', 'prepared')
    step(lab, 'abort', 'aborted')
    step(lab, 'abort', 'aborted')


def test_drain_rechecked_before_switch_without_disconnecting_workers(lab):
    h = lab.h
    before = h.load_meta()['users']
    issue(lab)
    active = [dict(Username='alice', State='connected', ID=43, IP=IP[ONE], vhost=ONE)]
    h.read_tunnel_sessions.return_value = active
    step(lab, 'prepare', 'busy')
    h.read_tunnel_sessions.return_value = []
    step(lab, 'prepare', 'prepared')
    h.read_tunnel_sessions.return_value = active
    step(lab, 'switch', 'busy')
    assert h.load_meta()['users'] == before
    assert not any(n['host'] == ONE for n in h.load_nodes()['nodes'].values())
    h.close_tunnel_sessions.assert_not_called()


@pytest.mark.parametrize('source', ['gateway', 'node'])
def test_switched_abort_restores_old_role_and_invalidates_provisional_registration(lab, source):
    if source == 'node':
        use_node(lab)
    h = lab.h
    before, passwd = h.load_meta()['users'], h.PASSWD.read_bytes()
    result = switch(lab)
    step(lab, 'status', 'switched')
    premature = agent_post(lab, CONVERT, lab.key, payload(lab, 'commit'))
    assert premature.status_code == 409 or premature.json['state'] == 'switched'
    step(lab, 'abort', 'aborted')
    step(lab, 'abort', 'aborted')
    assert h.load_meta()['users'] == before and h.PASSWD.read_bytes() == passwd
    if source == 'gateway':
        assert agent_post(lab, '/api/nodes/sync', result['key'], node_report()).status_code == 401
        assert agent_post(lab, '/api/tunnel/sync', lab.key, gateway_report('A' * 43 + '=')).status_code == 200
    else:
        assert agent_post(lab, '/api/tunnel/sync', result['key'], gateway_report(WG)).status_code == 401
        assert agent_post(lab, '/api/nodes/sync', lab.key, node_report()).status_code == 200
    h.close_tunnel_sessions.assert_not_called()


def ready_node(lab):
    before = lab.h.load_meta()['users']
    result = switch(lab)
    node_key = result['key']
    step(lab, 'status', 'switched')
    report = node_report()
    pending = agent_post(lab, '/api/nodes/sync', node_key, report)
    assert pending.status_code == 200 and pending.json['admission'] is True
    assert pending.json['host'] == lab.host and pending.json['port'] == 443
    agent = load_module('role_node', 'scripts/node-agent.py')
    agent.validate_accounts(pending.json['accounts'], pending.json['revision'])
    assert 'alice' in pending.json['accounts'] and 'bob' not in pending.json['accounts']
    assert lab.h.load_meta()['users'] == before
    step(lab, 'status', 'switched')
    ack = agent_post(lab, '/api/nodes/sync', node_key, dict(report, revision=pending.json['revision']))
    assert ack.status_code == 200
    step(lab, 'status', 'ready')
    return node_key


def ready_gateway(lab):
    h = lab.h
    before = h.load_meta()['users']
    result = switch(lab)
    gateway = load_module('role_gateway', 'scripts/tunnel-agent.py')
    peer = gateway.hub_parameters(result['hub'])
    assert peer['tcp_port'] == 443 and peer['udp_port'] == 443 and peer['public_key']
    assert peer['address'] not in (IP[TWO], IP[MAIN])
    step(lab, 'status', 'switched')
    initial = agent_post(lab, '/api/tunnel/sync', result['key'], {'wireguard_key': WG})
    assert initial.status_code == 200 and gateway.hub_parameters(initial.json['hub']) == peer
    response = agent_post(lab, '/api/tunnel/sync', result['key'], gateway_report(WG))
    assert response.status_code == 200 and response.json['hub']['address'] == peer['address']
    assert h.load_meta()['users'] == before
    step(lab, 'status', 'switched')
    # Simulate the independent hub publishing this verified automatic gateway.
    registry = h.load_tunnels()
    item = registry['gateways'][lab.host]
    assert item['hub_address'] == peer['address'] and item['hub_key'] == WG
    item['applied'] = item['desired']
    item['progress']['completed_at'] = int(time.time())
    h.save_tunnels(registry)
    step(lab, 'status', 'ready')
    return result


def test_gateway_to_node_waits_for_ack_and_preserves_personal_links_and_other_grants(lab):
    h = lab.h
    before, passwd = h.load_meta()['users'], h.PASSWD.read_bytes()
    node_key = ready_node(lab)
    node_id = node_key.split('.')[0]
    step(lab, 'commit', 'committed')
    committed = h.load_meta()['users']
    step(lab, 'commit', 'committed')
    step(lab, 'abort', 'committed')
    assert h.load_meta()['users'] == committed
    row = check_kept(lab, before, passwd)
    assert node_id in row['nodes'] and not h.selected_tunnels(row)
    assert h.load_nodes()['nodes'][node_id]['host'] == ONE
    assert agent_post(lab, '/api/tunnel/sync', lab.key, gateway_report('A' * 43 + '=')).status_code == 401
    assert 'alice' in sync(h, {'key': node_key})
    assert h.tunnel_allows(h.load_meta(), node_id, {'username': 'alice'})
    assert not h.tunnel_allows(h.load_meta(), node_id, {'username': 'bob'})


@pytest.mark.parametrize('private', [True, False])
def test_node_to_gateway_waits_for_hub_publication_and_keeps_unrelated_grants(lab, private):
    use_node(lab, private=private)
    h = lab.h
    ticket = h.load_nodes()['nodes'][lab.id]['usage_ticket']
    sample = dict(usage_ticket=ticket, available=True, session_control=True,
                  users={'alice': {'upload': 43, 'download': 38, 'sessions': 0}},
                  sampled_at=int(time.time()), sample_time=int(time.monotonic() * 1000) + 1)
    assert agent_post(lab, '/api/nodes/usage', lab.key, sample).json['received']
    before, passwd = h.load_meta()['users'], h.PASSWD.read_bytes()
    result = ready_gateway(lab)
    peer = result['hub']
    step(lab, 'commit', 'committed')
    step(lab, 'commit', 'committed')
    row = check_kept(lab, before, passwd)
    assert lab.id not in row['nodes'] and set(h.selected_tunnels(row)) == {ONE, EAST}
    assert lab.id not in h.load_nodes()['nodes']
    retired = h.load_nodes()['retired_usage']['alice']
    assert (retired['upload'], retired['download']) == (43, 38)
    assert agent_post(lab, '/api/nodes/sync', lab.key, node_report()).status_code == 401
    assert agent_post(lab, '/api/tunnel/sync', result['key'], gateway_report(WG)).status_code == 200
    for name in ('alice', 'bob'):
        ingress = dict(username=name, ingress_ip=peer['address'], vhost=EAST)
        assert h.tunnel_allows(h.load_meta(), 'local', ingress) == (name == 'alice')


@pytest.mark.parametrize('source', ['gateway', 'node'])
def test_dynamic_grants_keep_other_sources_and_include_converted_host(lab, source):
    h = lab.h
    if source == 'node':
        use_node(lab)
    account(h, 'allnodes', node_all=True)
    account(h, 'alltunnels', tunnel_all=True)
    sync(h, lab.west)
    if source == 'gateway':
        new_id = ready_node(lab).split('.')[0]
    else:
        sync(h, {'key': lab.key})
        ready_gateway(lab)
    step(lab, 'commit', 'committed')
    rows = h.load_meta()['users']
    assert rows['allnodes'].get('node_all') and rows['alltunnels'].get('tunnel_all')
    if source == 'gateway':
        assert new_id in rows['alltunnels']['nodes']
        assert 'nodes' not in rows['allnodes']
    else:
        assert EAST in h.selected_tunnels(rows['allnodes'])
        assert 'tunnels' not in rows['alltunnels']


@pytest.mark.parametrize('intervening_default', [False, True])
def test_default_gateway_round_trip_preserves_a_newer_default(lab, intervening_default):
    h = lab.h
    assign(h, ONE, 'alice', default=ONE)
    key = ready_node(lab)
    step(lab, 'commit', 'committed')
    assert not call(h, 'tunnel_policy')['default']
    node_id = key.split('.')[0]
    assert h.load_nodes()['nodes'][node_id]['conversion_default']
    if intervening_default:
        assign(h, TWO, 'bob', default=TWO)
    sync(h, {'key': key})
    lab.source, lab.target, lab.id, lab.key = 'node', 'gateway', node_id, key
    ready_gateway(lab)
    step(lab, 'commit', 'committed')
    assert call(h, 'tunnel_policy')['default'] == (TWO if intervening_default else ONE)
    assert h.selected_tunnels(h.load_meta()['users']['alice']) == [ONE]


def test_abort_after_customer_write_failure_restores_registrations_and_members(lab, monkeypatch):
    h = lab.h
    before, passwd = h.load_meta()['users'], h.PASSWD.read_bytes()
    node_key = ready_node(lab)
    save = h.save_meta
    attempted = []

    def interrupted(meta, *args, **kwargs):
        if not attempted and meta['users'] != before:
            attempted.append(True)
            raise OSError('synthetic disk error')
        return save(meta, *args, **kwargs)

    monkeypatch.setattr(h, 'save_meta', interrupted)
    response = agent_post(lab, CONVERT, lab.key, payload(lab, 'commit'))
    assert attempted and response.status_code != 200
    step(lab, 'abort', 'aborted')
    assert h.load_meta()['users'] == before and h.PASSWD.read_bytes() == passwd
    assert ONE in h.load_tunnels()['gateways'] and node_key.split('.')[0] not in h.load_nodes()['nodes']
    assert agent_post(lab, '/api/tunnel/sync', lab.key, gateway_report('A' * 43 + '=')).status_code == 200
    h.close_tunnel_sessions.assert_not_called()


@pytest.mark.parametrize('slot', ['active', 'standby'])
def test_shared_server_route_moves_to_the_new_identity(lab, slot):
    use_node(lab, private=False, assigned=False)
    h = lab.h
    other = 'standby' if slot == 'active' else 'active'
    call(h, 'route_nodes', **{slot: lab.id, other: 'local'})
    before = h.load_meta()['users']
    ready_gateway(lab)
    step(lab, 'commit', 'committed')
    routing = h.load_nodes()
    assert routing[slot] == h.tunnel_choice(lab.host)
    assert routing[other] == 'local'
    assert h.load_meta()['users'] == before


def test_last_dynamic_tunnel_becomes_explicit_node_never_general_access(lab):
    h = lab.h
    # Model a standalone ingress and a customer with a dynamic tunnel grant.
    meta = h.load_meta()
    meta['users']['bob'].pop('tunnel')
    meta['tunnel_policy']['managed'] = [ONE]
    h.save_meta(meta)
    registry = h.load_tunnels()
    del registry['gateways'][TWO]
    h.save_tunnels(registry)
    account(h, 'dynamic', tunnel_all=True)
    sync(h, lab.west)
    node_id = ready_node(lab).split('.')[0]
    step(lab, 'commit', 'committed')
    user = h.load_meta()['users']['dynamic']
    assert user['nodes'] == [node_id] and not user.get('node_all')
    assert not user.get('tunnel_all') and not user.get('tunnel')
    assert not h.general_access(user)


def admission(h, user, *, gateway=None, key=None, event='connect', worker='12'):
    request = dict(event=event, worker=worker, grant='2' * 32, username=user)
    if gateway:
        host = h.load_tunnels()['gateways'][gateway]
        request.update(ingress_ip=host['hub_address'], vhost=host['applied']['domain'])
        return call(h, 'session_admission', admission=request)['allowed']
    registry = h.load_nodes()
    node = registry['nodes'][key.split('.')[0]]
    epoch = node.get('usage_epoch', registry.get('usage_epoch', ''))
    generation = registry.get('usage_resets', {}).get(user, '')
    credential = h.users_list()[user]
    request['proof'] = hashlib.sha256(f'{epoch}\0{generation}\0{credential}'.encode()).hexdigest()
    return call(h, 'node_admission', key=key, admission=request)['allowed']


@pytest.mark.parametrize('source', ['gateway', 'node'])
def test_admission_blocks_both_sides_only_until_commit(lab, source):
    h = lab.h
    account(h, 'access', node_all=True, tunnel_all=True)
    sync(h, lab.west)
    if source == 'node':
        use_node(lab)
        node_key = lab.key
        assert admission(h, 'access', key=node_key)
        assert admission(h, 'access', key=node_key, event='disconnect')
        ready_gateway(lab)
    else:
        assert admission(h, 'access', gateway=ONE)
        assert admission(h, 'access', gateway=ONE, event='disconnect')
        node_key = ready_node(lab)
    # Both wildcard grants would normally allow these two endpoints.
    assert not admission(h, 'access', gateway=lab.host, worker='14')
    assert not admission(h, 'access', key=node_key, worker='15')
    assert admission(h, 'bob', gateway=TWO)
    step(lab, 'commit', 'committed')
    assert admission(h, 'access', **({'key': node_key} if source == 'gateway' else {'gateway': EAST}), worker='16')
    assert admission(h, 'bob', gateway=TWO, event='disconnect')


@pytest.mark.parametrize('source', ['gateway', 'node'])
def test_unknown_inventory_never_permits_switch(lab, source):
    if source == 'node':
        use_node(lab)
    issue(lab)
    step(lab, 'prepare', 'prepared')
    if source == 'node':
        lab.h.node_usage_path(lab.id).unlink()
    else:
        lab.h.read_tunnel_sessions.side_effect = ValueError('tunnel_sessions')
    step(lab, 'switch', 'busy')
    assert 'conversion' not in lab.h.load_nodes()
    step(lab, 'abort', 'aborted')


def test_reissue_expiry_and_stale_host_are_fail_closed(lab, monkeypatch):
    h = lab.h
    issue(lab)
    stale = payload(lab, 'prepare')
    issue(lab)
    assert agent_post(lab, CONVERT, lab.key, stale).status_code == 401
    step(lab, 'prepare', 'prepared')
    later = time.time() + h.CONVERSION_TTL + 1
    with monkeypatch.context() as mp:
        mp.setattr(h, 'time', SimpleNamespace(time=lambda: later))
        expired = agent_post(lab, CONVERT, lab.key, payload(lab, 'switch'))
        assert expired.status_code == 409 and expired.json['code'] == 'conversion_changed'
    registry = h.load_tunnels()
    registry['gateways'][ONE]['applied']['domain'] = 'moved.example.test'
    h.save_tunnels(registry)
    changed = agent_post(lab, CONVERT, lab.key, payload(lab, 'switch'))
    assert changed.status_code == 409 and changed.json['code'] == 'conversion_changed'
    assert 'conversion' not in h.load_nodes()


def test_expired_in_flight_ticket_can_still_abort_but_cannot_commit(lab, monkeypatch):
    h = lab.h
    ready_node(lab)
    later = time.time() + h.CONVERSION_TTL + 1
    monkeypatch.setattr(h, 'time', SimpleNamespace(time=lambda: later))
    response = agent_post(lab, CONVERT, lab.key, payload(lab, 'commit'))
    assert response.status_code == 409 and response.json['code'] == 'conversion_changed'
    step(lab, 'abort', 'aborted')
    assert ONE in h.load_tunnels()['gateways']


def test_credentials_changed_during_rollout_require_a_fresh_agent_ack(lab):
    h = lab.h
    node_key = ready_node(lab)
    public = h.public_endpoint_checks
    public.return_value = {'endpoint_dns': True, 'endpoint_tcp': True, 'endpoint_tls': False}
    step(lab, 'commit', 'switched')
    public.return_value['endpoint_tls'] = True
    # Change an assigned account while the independent worker is starting.
    call(h, 'disable_user', username='alice')
    step(lab, 'commit', 'switched')
    snapshot = agent_post(lab, '/api/nodes/sync', node_key, node_report()).json
    assert 'alice' not in snapshot['accounts']
    step(lab, 'status', 'switched')
    ack = agent_post(lab, '/api/nodes/sync', node_key, dict(node_report(), revision=snapshot['revision']))
    assert ack.status_code == 200 and ack.json['accounts'] is None
    step(lab, 'status', 'ready')
    step(lab, 'commit', 'committed')
    assert h.load_meta()['users']['alice']['status'] == 'disabled'
    assert not admission(h, 'alice', key=node_key)


def test_restored_panel_with_retired_usage_gets_a_distinct_node_epoch(lab):
    h = lab.h
    registry = h.load_nodes()
    epoch = 'a' * 32
    registry['usage_epoch'] = epoch
    registry['admission']['epoch'] = epoch
    registry['retired_usage'] = {'alice': {'upload': 23, 'download': 46}}
    h.save_nodes(registry)
    node_key = ready_node(lab)
    report = agent_post(lab, '/api/nodes/sync', node_key, node_report()).json
    assert re.fullmatch('[0-9a-f]{32}', report['usage_epoch']) and report['usage_epoch'] != epoch
    usage = dict(usage_ticket=report['usage_ticket'], available=True, users={}, session_control=True,
                 sampled_at=int(time.time()), sample_time=int(time.monotonic() * 1000))
    assert agent_post(lab, '/api/nodes/usage', node_key, usage).json['received']
    ack = agent_post(lab, '/api/nodes/sync', node_key, dict(node_report(), revision=report['revision']))
    assert ack.json['usage_epoch'] == report['usage_epoch']
    step(lab, 'commit', 'committed')
    assert h.load_nodes()['retired_usage'] == registry['retired_usage']
    assert admission(h, 'alice', key=node_key)


def test_recent_accepted_source_login_not_yet_visible_in_occtl_blocks_switch(lab):
    h = lab.h
    issue(lab)
    step(lab, 'prepare', 'prepared')
    assert admission(h, 'alice', gateway=ONE)
    assert h.read_tunnel_sessions() == []
    step(lab, 'switch', 'busy')
    assert admission(h, 'alice', gateway=ONE, event='disconnect')
    step(lab, 'switch', 'switched')
    step(lab, 'abort', 'aborted')


@pytest.mark.parametrize('source', ['gateway', 'node'])
def test_registration_edit_cannot_be_lost_during_switch(lab, source):
    h = lab.h
    if source == 'node':
        use_node(lab)
        ready_gateway(lab)
        change = dict(op='node_settings', id=lab.id, name='Changed', pinned=False, maintenance=True)
    else:
        ready_node(lab)
        active = call(h, 'tunnel_status', gateway=ONE)['desired']['id']
        change = dict(op='tunnel_domain', gateway=ONE, expected=active, domain='moved.example.test')
    with pytest.raises(ValueError, match='conversion_busy'):
        call(h, **change)
    step(lab, 'abort', 'aborted')


def test_shared_node_with_explicit_grants_cannot_strand_general_customers(lab):
    h = lab.h
    use_node(lab, private=False)
    account(h, 'general')
    sync(h, {'key': lab.key})
    before = h.load_meta()['users']
    response = lab.admin.post(ISSUE, base_url=BASE, headers=HEADERS, json=code_body(lab))
    if response.status_code == 200:
        lab.code = response.json['code']
        for phase in ('prepare', 'switch'):
            response = agent_post(lab, CONVERT, lab.key, payload(lab, phase))
            if response.status_code != 200:
                break
    assert response.status_code == 409 and response.json['code'] == 'conversion_unavailable'
    assert 'conversion' not in h.load_nodes()
    assert h.load_meta()['users'] == before


def test_pending_move_to_source_is_not_silently_discarded(lab):
    h = lab.h
    issue(lab)
    step(lab, 'prepare', 'prepared')
    meta = h.load_meta()
    h.queue_server_move(meta['users']['bob'], {'tunnel': ONE}, int(time.time()),
                        h.load_nodes(), h.load_tunnels()['gateways'], sources=['local'])
    h.save_meta(meta)
    response = agent_post(lab, CONVERT, lab.key, payload(lab, 'switch'))
    assert response.status_code == 409 and response.json['code'] == 'conversion_busy'
    assert 'conversion' not in h.load_nodes() and h.load_meta()['users'] == meta['users']


def test_unhealthy_wireguard_and_nonstandard_port_cannot_issue_codes(lab):
    h = lab.h
    key = lab.key
    report = gateway_report('A' * 43 + '=')
    report['checks']['wg_handshake'] = False
    call(h, 'tunnel_sync', key=key, **report)
    gateway = lab.admin.post(ISSUE, base_url=BASE, headers=HEADERS, json=code_body(lab))
    assert gateway.status_code == 409 and gateway.json['code'] == 'conversion_unavailable'
    extra = enroll(h, 'extra', port=9443, report=True)
    body = dict(source='node', id=extra['id'], host='extra.example.test')
    node = lab.admin.post(ISSUE, base_url=BASE, headers=HEADERS, json=body)
    assert node.status_code == 409 and node.json['code'] == 'conversion_unavailable'
    assert 'R1-' not in gateway.text + node.text


@pytest.mark.parametrize('source', ['gateway', 'node'])
def test_private_grants_cannot_be_broadened_while_a_conversion_is_pending(lab, source):
    h = lab.h
    if source == 'node':
        use_node(lab)
        ready_gateway(lab)
        node_id = lab.id
    else:
        node_id = ready_node(lab).split('.')[0]
    with pytest.raises(ValueError, match='conversion_busy'):
        apply(h, 'private', [node_id], users=[], private=False)
    assert h.load_nodes()['nodes'][node_id]['private']
    step(lab, 'abort', 'aborted')
