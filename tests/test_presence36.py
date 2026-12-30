"""Authenticated server drill-down with actual registration, node report and account lifetimes."""
import json
import subprocess
import time
from unittest.mock import Mock

import pytest

from admin_fixture import bind_admin_session
from test_gateway_metrics import inventory, session
from test_restore_integration import load_module
from test_tunnel_policy import IP, MAIN, ONE, TWO, assign, call, customer, hub, installed, policy, publish


def sample(h):
    result = call(h, 'server_presence')
    assert result['revision'] == policy(h)['revision']
    assert isinstance(result['server_time'], int)
    rows = {r['id']: r for r in result['servers']}
    assert len(rows) == len(result['servers'])
    return result['coverage_complete'], rows


def register_node(h, label='west'):
    node = call(h, 'add_node', host=label + '.example.test', name=label.title())
    reply = call(h, 'sync_node', key=node['key'])
    assert call(h, 'node_usage', key=node['key'], usage={
        'available': True, 'sample_time': 100, 'sampled_at': int(time.time()),
        'usage_ticket': reply['usage_ticket'], 'users': {
            'alice': {'sessions': 2, 'upload': 123, 'last_device': {'model': 'secret-model'}},
            'nobody': {'sessions': 3},
        },
    }) == {'received': True}
    return node['id']


def test_one_query_for_all_tunnels_and_direct_vpn_uses_observed_peer_not_assignment(hub):
    h = hub
    call(h, 'add_user', username='bob', password='temporary')
    call(h, 'add_user', username='carol', password='temporary')
    assign(h, ONE, 'alice', 'bob')
    renamed = 'new.example.test'
    call(h, 'tunnel_domain', gateway=TWO, expected=call(h, 'tunnel_status', gateway=TWO)['desired']['id'], domain=renamed)
    publish(h, TWO)
    inventory(h, [
        session('alice', IP[ONE], ONE), session('alice', '::ffff:' + IP[ONE], TWO),
        session('bob', host=renamed), session('carol', IP[MAIN], TWO),
        session('not_in_panel', IP[ONE]), session('bob', IP[ONE], State='disconnected'),
    ])
    before = {p: p.read_bytes() for p in (h.PASSWD, h.TUNNEL, h.META)}
    complete, rows = sample(h)
    assert complete and set(rows) == {ONE, TWO, 'local'}
    assert rows[ONE]['users'] == {'alice': 2}
    assert rows[TWO] == {'kind': 'tunnel', 'id': TWO, 'host': renamed, 'available': True, 'users': {'bob': 1}}
    assert rows['local'] == {'kind': 'local', 'id': 'local', 'host': MAIN, 'available': True, 'users': {'carol': 1}}
    assert h.run.call_count == 1
    assert h.run.call_args.args[0] == ['occtl', '--json', 'show', 'users']
    assert h.run.call_args.kwargs['timeout'] < 2
    assert all(p.read_bytes() == value for p, value in before.items())


def test_node_counts_stay_separate_without_leaking_keys_or_historical_records(hub):
    h = hub
    first, second = register_node(h), register_node(h, 'east')
    inventory(h, [session('alice', IP[ONE])])
    complete, rows = sample(h)
    assert complete and rows[ONE]['users'] == {'alice': 1}
    for key in (first, second):
        assert rows[key]['kind'] == 'node' and rows[key]['users'] == {'alice': 2}
    assert rows['local']['available'] and not rows['local']['users']
    assert rows[TWO]['available'] and not rows[TWO]['users']
    payload = json.dumps(rows)
    assert not any(secret in payload for secret in ['nobody', 'secret-model', 'upload', 'token', 'usage_ticket'])
    h.run = Mock(side_effect=subprocess.TimeoutExpired('occtl', 0.8))
    complete, rows = sample(h)
    assert not complete and rows[second]['available'] and rows[first]['users'] == {'alice': 2}
    assert all(not rows[key]['available'] and rows[key]['users'] == {} for key in (ONE, TWO, 'local'))


@pytest.mark.parametrize('bad', [
    'offline', 'usage_pending', 'stale_report', 'future_report', 'stale_sample', 'unscoped_restore',
    'unavailable', 'missing', 'invalid', 'bad_user', 'bad_count',
])
def test_bad_node_inventory_never_displays_stale_names_or_a_false_zero(hub, bad):
    h = hub
    key = register_node(h)
    registry = h.load_nodes()
    usage = h.read_node_usage(key)
    if bad == 'offline':
        registry['nodes'][key]['last_seen'] = 1
    if bad == 'usage_pending':
        registry['nodes'][key]['usage_pending'] = True
    if bad == 'stale_report':
        usage['received_at'] = 1
    if bad == 'future_report':
        usage['received_at'] += 500
    if bad == 'stale_sample':
        usage['sampled_at'] = 1
    if bad == 'unscoped_restore':
        registry['usage_epoch'] = 'reset'
        registry['nodes'][key].pop('usage_scoped')
    if bad == 'unavailable':
        usage['available'] = False
    if bad == 'invalid':
        usage = []
    if bad == 'bad_user':
        usage['users']['alice'] = 'bad row'
    if bad == 'bad_count':
        usage['users']['alice']['sessions'] = True
    h.save_nodes(registry)
    h.node_usage_path(key).write_text(json.dumps(usage))
    if bad == 'missing':
        h.node_usage_path(key).unlink()
    inventory(h, [session('alice', IP[TWO])])
    complete, rows = sample(h)
    assert not complete and not rows[key]['available'] and not rows[key]['users']
    assert rows[TWO]['available'] and rows[TWO]['users'] == {'alice': 1}


def test_reused_name_never_inherits_a_previous_worker_or_remote_inventory(hub):
    h = hub
    key = register_node(h)
    revision = policy(h)['revision']
    call(h, 'delete_user', username='alice')
    call(h, 'add_user', username='alice', password='replacement')
    assert revision != policy(h)['revision']
    inventory(h, [session('alice', IP[ONE], raw_connected_at=int(time.time()) - 90)])
    complete, rows = sample(h)
    assert not complete and not rows[key]['available']
    assert all(not row['users'] for row in rows.values())


def test_unknown_source_and_reused_gateway_never_count_as_direct_or_another_tunnel(hub):
    h = hub
    registry = h.load_tunnels()
    old = registry['gateways'][ONE]['registered_at'] - 300
    inventory(h, [session('alice', IP[ONE], raw_connected_at=old), session('alice', '10.78.0.55', TWO),
                  session('alice', host='other.example.test'), session('alice', 'invalid-peer', TWO)])
    complete, rows = sample(h)
    assert not complete and rows['unknown']['users'] == {'alice': 4}
    assert all(not rows[key]['users'] for key in (ONE, TWO, 'local'))
    registry['gateways'][TWO].pop('applied')
    h.save_tunnels(registry)
    inventory(h, [])
    complete, rows = sample(h)
    assert not complete and not rows[TWO]['available']
    assert rows[ONE]['available'] and not rows[ONE]['users']


def test_standalone_main_server_with_no_gateways(hub):
    h = hub
    h.TUNNEL.unlink()
    inventory(h, [session('alice', IP[MAIN])])
    complete, rows = sample(h)
    assert complete and set(rows) == {'local'} and rows['local']['users'] == {'alice': 1}
    h.run.assert_called_once()


def test_server_presence_is_https_admin_only_and_never_redirects_or_caches_secrets(hub, monkeypatch):
    h = hub
    monkeypatch.setenv('PANEL_SECRET_KEY', 'admin-test')
    monkeypatch.setenv('PANEL_DB', str(h.PANEL_DATABASE))
    web = load_module('server_presence_web', 'app.py')
    web.helper = h.locked_action
    web.app.config['SESSION_COOKIE_SECURE'] = False
    client = web.app.test_client()
    path = '/api/server-presence'
    base = 'https://panel.example.test'
    inventory(h, [session('alice', IP[ONE])])
    assert client.get(path, base_url=base).status_code == 401
    with client.session_transaction(base_url=base) as session_data:
        bind_admin_session(web, session_data, 'test')
    assert client.get(path, base_url='http://panel.example.test').status_code == 403
    h.run.assert_not_called()
    response = client.get(path, base_url=base)
    assert response.status_code == 200 and 'no-store' in response.cache_control and 'private' in response.cache_control
    assert response.json['servers'][0]['users'] == {'alice': 1}
    gateway = h.load_tunnels()['gateways'][ONE]
    secrets = [gateway['key'], gateway['key_hash'], gateway['hub_key'], h.load_meta()['users']['alice']['profile_token']]
    assert all(value not in response.text for value in [*secrets, IP[ONE], 'session_keys', 'password'])
    web.helper = Mock(side_effect=RuntimeError('sensitive backend details'))
    failure = client.get(path, base_url=base)
    assert failure.status_code == 503 and 'sensitive' not in failure.text
