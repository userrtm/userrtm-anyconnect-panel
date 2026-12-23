"""Automatic gateway dashboard counters using an isolated registry and occtl fixtures."""
import json
import subprocess
import time
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from test_tunnel_policy import ONE, TWO, IP, assert_only, assign, call, card, customer, hub, installed, move


def metrics(h):
    rows = call(h, 'tunnel_metrics')['gateways']
    fields = {'id', 'online', 'sessions', 'wireguard', 'rx', 'tx', 'sample_at', 'connected', 'phase',
              'unlinked_sessions', 'today_bytes', 'month_bytes', 'tls'}
    assert all(set(row) == fields for row in rows)
    return {row['id']: row for row in rows}


def registered(h, *names):
    meta = h.load_meta()
    meta['users'].update({name: {} for name in names})
    h.save_meta(meta)


def inventory(h, rows):
    h.run = Mock(return_value=SimpleNamespace(returncode=0, stdout=json.dumps(rows)))


def session(name, ip=None, host=None, **extra):
    return {'Username': name, 'State': 'connected', 'IP': ip, 'vhost': host, **extra}


def test_one_inventory_counts_distinct_customers_and_workers_per_peer(hub):
    h = hub
    assert 'tunnel_metrics' in h.CUSTOMER_OPERATIONS
    registered(h, 'bob', 'carol')
    inventory(h, [
        session('alice', IP[ONE], ONE), session('alice', '::ffff:' + IP[ONE], TWO),
        session('bob', host=ONE.upper() + '.'), session('carol', IP[TWO] + ':443', ONE),
        session('bob', host=ONE, **{'Remote IP': IP[TWO]}),
        session('direct', '192.0.2.9', ONE), session('spoof', '[2001:db8::4]:443', TWO),
        session('detached', IP[TWO], TWO, State='disconnected'),
        session('other', '10.78.0.77', TWO), session(None, IP[ONE], ONE),
    ])
    before = h.META.read_bytes(), h.TUNNEL.read_bytes()
    state = metrics(h)
    assert (state[ONE]['online'], state[ONE]['sessions']) == (2, 3)
    assert (state[TWO]['online'], state[TWO]['sessions']) == (2, 2)
    assert h.run.call_count == 1
    assert h.run.call_args.args[0] == ['occtl', '--json', 'show', 'users']
    assert h.run.call_args.kwargs['timeout'] < 2
    assert before == (h.META.read_bytes(), h.TUNNEL.read_bytes())
    for row in state.values():
        assert row['phase'] == 'complete' and row['connected']
        assert row['rx'] is row['tx'] is row['sample_at'] is row['wireguard'] is None
    assert 'alice' not in json.dumps(state)


def test_authenticated_reports_only_expose_peer_counters_and_fresh_handshake(hub, monkeypatch):
    h = hub
    now = int(time.time())
    monkeypatch.setattr(h.time, 'time', lambda: now)
    key = call(h, 'tunnel_key', gateway=ONE)['key']
    call(h, 'tunnel_sync', key=key, wireguard_key=h.load_tunnels()['gateways'][ONE]['hub_key'],
         forwarding_ready=True, checks={'wg_handshake': True, 'wg_handshake_at': now - 174,
                                       'wg_rx': 0, 'wg_tx': 10240, 'udp_rx': 5, 'tcp_tx': 999,
                                       'secret': 'private'})
    inventory(h, [])
    state = metrics(h)
    assert state[ONE] == {'id': ONE, 'connected': True, 'phase': 'complete', 'online': 0,
                          'sessions': 0, 'wireguard': True, 'sample_at': now, 'rx': 0, 'tx': 10240,
                          'unlinked_sessions': 0, 'today_bytes': None, 'month_bytes': None, 'tls': None}
    assert state[TWO]['wireguard'] is None and state[TWO]['rx'] is None
    assert key not in json.dumps(state)
    assert card(h, ONE)['ready']
    now += 7
    assert metrics(h)[ONE]['wireguard'] is False
    assert not card(h, ONE)['ready']
    now += h.NODE_HEARTBEAT_MAX_AGE
    state = metrics(h)[ONE]
    assert not state['connected'] and state['wireguard'] is None
    assert state['sample_at'] is state['tx'] is state['rx'] is None
    # A heartbeat from an older gateway without diagnostics cannot freshen stale counters.
    call(h, 'tunnel_sync', key=key, wireguard_key=h.load_tunnels()['gateways'][ONE]['hub_key'],
         forwarding_ready=True)
    state = metrics(h)[ONE]
    assert state['connected'] and state['sample_at'] is state['tx'] is state['rx'] is None


def test_known_wireguard_failure_blocks_new_assignments_not_existing_profiles(hub):
    h = hub
    assign(h, ONE, 'alice')
    assign(h, TWO)
    call(h, 'add_user', username='bob', password='fixture', tunnel=TWO)
    key = call(h, 'tunnel_key', gateway=ONE)['key']
    peer = h.load_tunnels()['gateways'][ONE]['hub_key']
    call(h, 'tunnel_sync', key=key, wireguard_key=peer, forwarding_ready=True,
         checks={'wg_handshake': False, 'wg_handshake_at': 0})
    assert not card(h, ONE)['ready']
    before = h.META.read_bytes(), h.PASSWD.read_bytes()
    with pytest.raises(ValueError, match='tunnel_unavailable'):
        assign(h, ONE, 'alice', 'bob')
    with pytest.raises(ValueError, match='tunnel_unavailable'):
        move(h, 'bob', ONE)
    with pytest.raises(ValueError, match='tunnel_unavailable'):
        call(h, 'add_user', username='new', password='fixture', tunnel=ONE)
    assert before == (h.META.read_bytes(), h.PASSWD.read_bytes())
    assert_only(h, 'alice', ONE)
    assert_only(h, 'bob', TWO)
    call(h, 'tunnel_sync', key=key, wireguard_key=peer, forwarding_ready=True,
         checks={'wg_handshake': True, 'wg_handshake_at': int(time.time())})
    assert card(h, ONE)['ready']
    move(h, 'bob', ONE)
    assert_only(h, 'bob', ONE)


@pytest.mark.parametrize('bad', [
    SimpleNamespace(returncode=1, stdout='[]'), SimpleNamespace(returncode=0, stdout='invalid'),
    SimpleNamespace(returncode=0, stdout='{}'), SimpleNamespace(returncode=0, stdout='[false]'),
    subprocess.TimeoutExpired('occtl', 0.8), FileNotFoundError(),
])
def test_failed_inventory_is_unknown_independently_of_gateway_heartbeat(hub, bad):
    h = hub
    h.run = Mock(side_effect=[bad])
    rows = metrics(h)
    assert len(rows) == 2 and h.run.call_count == 1
    assert all(r['online'] is r['sessions'] is None and r['connected'] for r in rows.values())


def test_rename_reuses_registration_but_never_pending_host(hub):
    h = hub
    registry = h.load_tunnels()
    gateway = registry['gateways'][ONE]
    current, pending = 'published.example.test', 'pending.example.test'
    gateway['applied'] = dict(gateway['applied'], domain=current)
    gateway['desired'] = dict(gateway['desired'], domain=pending)
    h.save_tunnels(registry)
    registered(h, 'first', 'second', 'third', 'fourth')
    inventory(h, [session('first', host=ONE), session('second', host=current),
                  session('third', host=pending), session('fourth', IP[ONE], 'older.example.test')])
    state = metrics(h)
    assert current not in state and pending not in state
    assert (state[ONE]['online'], state[ONE]['sessions']) == (3, 3)
    assert state[ONE]['phase'] != 'complete'


def test_reused_peer_ignores_workers_predating_enrollment_and_unknown_peer_is_not_zero(hub):
    h = hub
    reg = h.load_tunnels()
    start = reg['gateways'][ONE]['registered_at']
    reg['gateways'][TWO].pop('registered_at')  # Upgrade from a previous server version.
    h.save_tunnels(reg)
    previous = time.strftime('%Y-%m-%d %H:%M', time.localtime(start - 120))
    current = time.strftime('%Y-%m-%d %H:%M', time.localtime(start))
    registered(h, 'old', 'current', 'existing')
    inventory(h, [session('old', IP[ONE], **{'Connected at': previous}),
                  session('current', IP[ONE], **{'Connected at': current}),
                  session('existing', IP[TWO], **{'Connected at': previous})])
    state = metrics(h)
    assert state[ONE]['online'] == state[TWO]['online'] == 1
    reg['gateways'][TWO]['hub_address'] = IP[ONE]
    h.save_tunnels(reg)
    h.run.reset_mock()
    assert all(row['online'] is row['sessions'] is None for row in metrics(h).values())
    h.run.assert_not_called()


def test_no_occtl_for_empty_manual_or_unpublished_gateways(hub):
    h = hub
    reg = h.load_tunnels()
    reg['gateways'][ONE].pop('hub_address')
    reg['gateways'][TWO].pop('applied')
    h.save_tunnels(reg)
    h.run = Mock()
    state = metrics(h)
    assert set(state) == {TWO}
    assert state[TWO]['sessions'] is state[TWO]['online'] is None
    reg['gateways'][TWO]['removing'] = True
    h.save_tunnels(reg)
    assert metrics(h) == {}
    h.TUNNEL.unlink()
    assert metrics(h) == {}
    h.run.assert_not_called()


def test_invalid_measurements_and_future_heartbeat_are_not_reported_as_healthy(hub):
    h = hub
    reg = h.load_tunnels()
    now = int(time.time())
    reg['gateways'][ONE].update(diagnostic_at=now, diagnostic_checks={
        'wg_rx': True, 'wg_tx': -1, 'wg_handshake_at': now + 3600, 'wg_handshake': True})
    reg['gateways'][TWO].update(last_seen=now + 3600, diagnostic_at=now,
                                 diagnostic_checks={'wg_rx': 12, 'wg_handshake': True})
    h.save_tunnels(reg)
    inventory(h, [])
    state = metrics(h)
    assert state[ONE]['connected'] and not state[TWO]['connected']
    assert all(r['wireguard'] is r['rx'] is r['tx'] is None for r in state.values())
