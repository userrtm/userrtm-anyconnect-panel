"""Private failover uses the current grant and synchronized destination, never the global pair."""
import time
from hashlib import sha256
from xml.etree import ElementTree as ET
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from test_ios_routing63 import FIRST, SECOND, THIRD, NOW, fetch, routes
from test_profile_balance77 import nodes, EAST, WEST, NORTH, setting
from test_server_access90 import (BASE, access, admin, call, commit_access, customer, details, enroll, hub, installed,
                                   ONE, TWO, post, prepared, review, sync)


def authorized_pair(h):
    east, west = [enroll(h, name, private=True, report=True) for name in ('east', 'west')]
    commit_access(h, selected=[east['id']])
    sync(h, east)
    sync(h, west)
    return east, west


def online_tunnel(h, key):
    registry = h.load_tunnels()
    registry['gateways'][key].update(diagnostic_at=int(time.time()), diagnostic_checks={'wg_handshake': True})
    h.save_tunnels(registry)


def arm(h, **opts):
    return review(h, dict(access(h, **opts), mode='backup'))


def test_add_node_preserves_workers_and_requires_acknowledgement_before_failover(prepared, admin):
    h = prepared
    east, west = authorized_pair(h)
    before = h.load_meta()['users']
    ids = [east['id'], west['id']]
    req = dict(access(h, selected=ids), mode='backup')
    with patch.object(h, 'server_access_counts', side_effect=AssertionError('must not enumerate or end sessions')):
        preview = post(admin, req).json
        assert h.load_meta()['users'] == before
        change, = preview['changes']
        assert change['expanded'] and change['backup'] and change['before_nodes'] == ids[:1]
        assert change['after_nodes'] == ids and not preview['pending'] and not preview['disconnect_count']
        apply = dict(req, preview=False, preview_token=preview['preview_token'])
        assert post(admin, dict(apply, mode='access')).status_code == 409
        assert post(admin, dict(apply, nodes=ids[::-1])).status_code == 409
        assert post(admin, dict(apply, timing='now')).status_code == 400
        assert post(admin, dict(apply, nodes=ids[1:])).status_code == 400
        assert post(admin, apply).json['applied'] == 1
        assert post(admin, apply).status_code == 409
    users = h.load_meta()['users']
    assert users['alice'].pop('backup_primary')['order'] == ['node', 'node']
    assert users == {**before, 'alice': dict(before['alice'], nodes=ids)}
    h.close_tunnel_sessions.assert_not_called()
    order = ['east.example.test', 'west.example.test']
    assert details(h)['tunnel_domains'] == order
    registry = h.load_nodes()
    registry['nodes'][east['id']]['last_seen'] -= 120
    h.save_nodes(registry)
    assert details(h)['tunnel_domains'] == order
    assert 'alice' in sync(h, west)
    assert details(h)['tunnel_domains'] == order[::-1]


@pytest.mark.parametrize('defect', ['new_account', 'gone', 'replacing', 'new_assignment', 'old_code'])
def test_recheck_approval_and_never_grant_a_stale_target(prepared, defect):
    h = prepared
    east, west = authorized_pair(h)
    _, confirm = arm(h, selected=[east['id'], west['id']])
    if defect in ('new_account', 'new_assignment'):
        meta = h.load_meta()
        if defect == 'new_account':
            meta['users']['alice']['profile_token'] = 'Z' * 43
        else:
            meta['users']['alice']['tunnel'] = ONE
        h.save_meta(meta)
    elif defect == 'old_code':
        h.time = SimpleNamespace(time=lambda: int(time.time()) + 121)
    else:
        registry = h.load_nodes()
        node = registry['nodes'][west['id']]
        if defect == 'gone':
            node['last_seen'] -= 90
        else:
            node['change'] = {'action': 'replace', 'expires_at': int(time.time()) + 60}
        h.save_nodes(registry)
    before = h.META.read_bytes()
    with pytest.raises(ValueError):
        call(h, 'set_server_access', **confirm)
    assert before == h.META.read_bytes()


def test_mixed_backup_preserves_primary_through_edits_and_tracks_new_account(prepared):
    h = prepared
    east, west = authorized_pair(h)
    key = east['id']
    online_tunnel(h, ONE)
    _, confirm = arm(h, selected=[key], tunnels=[ONE])
    assert call(h, 'set_server_access', **confirm)['applied'] == 1
    assert details(h)['tunnel_domains'] == ['east.example.test', ONE]
    assert 'alice' in sync(h, east)
    # The preference survives a real JSON round trip and an unrelated access expansion.
    h.save_meta(h.load_meta())
    commit_access(h, selected=[key, west['id']], tunnels=[ONE])
    sync(h, east)
    registry = h.load_nodes()
    assert details(h)['tunnel_domains'] == ['east.example.test', ONE, 'west.example.test']
    registry['nodes'][key]['last_seen'] -= 120
    h.save_nodes(registry)
    assert details(h)['tunnel_domains'] == [ONE, 'east.example.test', 'west.example.test']
    gates = h.load_tunnels()
    gates['gateways'][ONE]['diagnostic_checks'] = {}
    h.save_tunnels(gates)
    assert details(h)['tunnel_domain'] == 'east.example.test'
    registry['nodes'][key]['last_seen'] += 120
    h.save_nodes(registry)
    meta = h.load_meta()
    row = meta['users']['alice']
    row['profile_token'] = 'Q' * 43
    h.save_meta(meta)
    assert details(h)['tunnel_domain'] == ONE
    h.apply_server_grant(row, {'nodes': [west['id']]})
    assert 'backup_primary' not in row


def test_tunnel_to_node_both_ios_and_xml_preserve_saved_selection(prepared, admin):
    h = prepared
    east = enroll(h, 'east', private=True, report=True)
    commit_access(h, tunnels=[ONE])
    sync(h, east)
    _, confirm = arm(h, selected=[east['id']], tunnels=[ONE])
    assert call(h, 'set_server_access', **confirm)['applied'] == 1
    assert 'alice' in sync(h, east)
    assert details(h)['tunnel_domain'] == ONE
    registry = h.load_tunnels()
    registry['gateways'][ONE]['last_seen'] -= 120
    h.save_tunnels(registry)
    row = h.load_meta()['users']['alice']
    before = {path: path.read_bytes() for path in (h.META, h.NODES, h.TUNNEL)}
    for operation, token in [('customer_profile', row['profile_token']), ('customer_setup', row['setup_token'])]:
        for ios in (False, True):
            result = call(h, operation, token=token, prefer_stable_ios=ios)
            assert result['tunnel_domains'] == ['east.example.test', ONE]
            assert result['tunnel'] == ONE and TWO not in str(result)
    path = '/customer-profile/' + row['profile_token'] + '.xml'
    for suffix in ('', '?ios=1', '?client=openconnect'):
        response = admin.get(path + suffix, base_url=BASE)
        assert response.status_code == 200 and 'no-store' in response.headers['Cache-Control']
        entries = ET.fromstring(response.data).findall('.//{*}HostEntry')
        assert [e.findtext('{*}HostAddress') for e in entries] == ['east.example.test', ONE]
        if suffix != '?client=openconnect':
            assert entries[0].findtext('{*}BackupServerList/{*}HostAddress') == ONE
    manual = sha256(ONE.encode()).hexdigest()[:16]
    choice = admin.get(path + '?pick=' + manual, base_url=BASE)
    assert ET.fromstring(choice.data).findtext('.//{*}HostEntry/{*}HostAddress') == ONE
    assert admin.get(path + '?pick=' + sha256(TWO.encode()).hexdigest()[:16], base_url=BASE).status_code == 404
    assert all(path.read_bytes() == data for path, data in before.items())


@pytest.mark.parametrize('bad', ['never', 'future', 'momentary', 'no_ack', 'certificate', 'dns', 'update',
                                  'moving', 'missing', 'detached', 'offline', 'usage', 'unknown', 'full', 'no_admission'])
def test_no_unsafe_promotion_or_unlisted_candidate(nodes, bad):
    h = nodes
    setting(h, False)
    registry = h.load_nodes()
    a, b = [registry['nodes'][key] for key in (EAST, WEST)]
    registry.update(active=NORTH, standby=WEST, auto_failover={'pair': [NORTH, WEST]})
    a['last_seen'] -= 120
    if bad == 'never':
        a['last_seen'] = 0
    elif bad == 'future':
        a['last_seen'] = NOW + 1
    elif bad == 'momentary':
        a['last_seen'] = NOW - 66
    elif bad == 'no_ack':
        b['revision'] = ''
    elif bad == 'certificate':
        b['certificate_expires'] = NOW
    elif bad == 'dns':
        b['checks'] = {'dns': False}
    elif bad == 'update':
        b['engine_job'] = {'phase': 'running', 'deadline': NOW + 10}
    elif bad == 'moving':
        b['change'] = {'action': 'replace'}
    elif bad == 'missing':
        del registry['nodes'][WEST]
    elif bad == 'detached':
        b['admission'] = False
    elif bad == 'offline':
        b['last_seen'] -= 70
    elif bad == 'usage':
        b['usage_pending'] = True
    elif bad == 'unknown':
        b['checks'] = {'listener_probe': True}
    elif bad == 'full':
        b['checks'] = dict(session_limit=2, pool_slots=5, pool_id='c' * 16, pool_checked=True, client_limit=2)
        h.observe_node_capacity81(b, NOW, 2, 2)
        assert h.node_capacity81(b, NOW)['free'] == 0
    else:
        del registry['admission']
    h.save_nodes(registry)
    before = h.NODES.read_bytes()
    reply = fetch(h)
    assert reply['tunnel_domain'] == 'east.example.test' and 'north' not in str(reply)
    assert h.NODES.read_bytes() == before


def test_confirm_failure_and_recovery_before_reordering(nodes):
    h = nodes
    setting(h, False)
    reg = h.load_nodes()
    a, b = [reg['nodes'][key] for key in (EAST, WEST)]
    for offset, working, address in [(15, False, 'east'), (30, True, 'east'), (45, False, 'east'),
                                      (60, False, 'east'), (75, False, 'west'), (90, True, 'west'),
                                      (105, True, 'west'), (120, True, 'east')]:
        now = NOW + offset
        h.time = SimpleNamespace(time=lambda: now)
        h.observe_personal_path(a, a['last_seen'], now, working)
        a.update(last_seen=now, vpn_ready=working)
        b['last_seen'] = now
        h.save_nodes(reg)
        assert fetch(h)['tunnel_domain'].startswith(address + '.')


def test_tunnel_order_and_general_route_remain_separate(routes):
    h = routes
    reg = h.load_tunnels()
    reg['gateways'][FIRST]['last_seen'] -= 120
    reg['gateways'][SECOND]['diagnostic_checks']['wg_handshake'] = False
    h.save_tunnels(reg)
    assert fetch(h, ios=False)['tunnel_domains'] == [THIRD, FIRST, SECOND]
    assert h.load_meta()['users']['alice']['tunnels'] == [FIRST, SECOND, THIRD]


def test_primary_down_during_add_and_lighter_backup_does_not_override_priority(prepared):
    h = prepared
    east, west = authorized_pair(h)
    ids = [east['id'], west['id']]
    setting(h, True)
    registry = h.load_nodes()
    registry['nodes'][east['id']]['last_seen'] -= 150
    h.save_nodes(registry)
    _, confirm = arm(h, selected=ids)
    assert call(h, 'set_server_access', **confirm)['applied'] == 1
    assert details(h)['tunnel_domain'] == 'east.example.test'  # no acknowledgement yet
    sync(h, west)
    assert details(h)['tunnel_domain'] == 'west.example.test'
    sync(h, east)
    assert details(h)['tunnel_domain'] == 'west.example.test'  # recovery still in progress
    reg = h.load_nodes()
    reg['nodes'][east['id']]['path_since'] -= 31
    h.save_nodes(reg)
    sync(h, east)
    reg = h.load_nodes()
    reg['nodes'][ids[0]]['profile_load']['sessions'] = 250
    reg['nodes'][ids[1]]['profile_load']['sessions'] = 0
    h.save_nodes(reg)
    assert h.load_nodes()['profile_balance'] is True
    assert details(h)['tunnel_domain'] == 'east.example.test'
    meta = h.load_meta()
    row = meta['users']['alice']
    assert h.backup_order(row) == ['node', 'node']
    del row['backup_primary']
    h.save_meta(meta)
    assert details(h)['tunnel_domain'] == 'west.example.test'  # manual balancing still works


def test_repeated_interruptions_unknown_samples_and_delayed_good_report(nodes):
    h = nodes
    peer = {'last_seen': NOW}
    def beat(offset, working, down):
        stamp = NOW + offset
        h.observe_personal_path(peer, peer['last_seen'], stamp, working)
        peer['last_seen'] = stamp
        assert h.personal_path_down(peer, stamp) is down
    beat(15, False, False)
    beat(30, None, False)
    beat(60, True, False)
    beat(165, True, True)
    beat(180, False, True)
    beat(195, True, True)
    beat(210, False, True)
    beat(225, True, True)
    beat(240, False, True)
    beat(255, True, True)
    beat(330, True, True)  # monitoring gap interrupts the recovery interval
    beat(360, True, False)


def test_tunnel_pair_requires_healthy_handshake_and_preserves_backup_after_reload(prepared):
    h = prepared
    commit_access(h, tunnels=[ONE])
    with pytest.raises(ValueError, match='tunnel_unavailable'):
        arm(h, tunnels=[ONE, TWO])
    online_tunnel(h, TWO)
    _, confirm = arm(h, tunnels=[ONE, TWO])
    assert call(h, 'set_server_access', **confirm)['applied'] == 1
    assert h.backup_order(h.load_meta()['users']['alice']) == ['tunnel', 'tunnel']
    assert details(h)['tunnel_domains'] == [ONE, TWO]
    reg = h.load_tunnels()
    reg['gateways'][ONE]['last_seen'] -= 120
    h.save_tunnels(reg)
    assert details(h)['tunnel_domains'] == [TWO, ONE]
    reg['gateways'][TWO]['diagnostic_at'] -= 75
    h.save_tunnels(reg)
    assert details(h)['tunnel_domains'] == [ONE, TWO]


@pytest.mark.parametrize('used,available', [(1, True), (2, False), (3, False)])
def test_legacy_capacity_without_pool_does_not_promote_a_full_node(nodes, used, available):
    h = nodes
    setting(h, False)
    reg = h.load_nodes()
    reg['nodes'][EAST]['last_seen'] = NOW - 120
    peer = reg['nodes'][WEST]
    peer.update(version='1.8.95', checks=dict(udp=True, session_limit=2))
    h.observe_node_capacity81(peer, NOW, 2, used)
    assert 'free' not in h.node_capacity81(peer, NOW)
    h.save_nodes(reg)
    assert h.node_choices(reg, h.load_meta(), {}, NOW)[WEST]['backup_ready'] is available
    assert fetch(h)['tunnel_domain'] == ('west.example.test:8443' if available else 'east.example.test')


@pytest.mark.parametrize('used,available', [(1, True), (2, False), (3, False)])
def test_partial_pool_with_known_client_ceiling(nodes, used, available):
    h = nodes
    setting(h, False)
    reg = h.load_nodes()
    reg['nodes'][EAST]['last_seen'] = NOW - 120
    peer = reg['nodes'][WEST]
    peer.update(version='1.8.96', telemetry={'sessions': used},
                checks=dict(listener_probe=True, tcp=True, udp=True, client_limit=2, pool_checked=True))
    assert h.node_capacity81(peer, NOW) is None
    h.save_nodes(reg)
    assert h.node_choices(reg, h.load_meta(), {}, NOW)[WEST]['backup_ready'] is available
    assert fetch(h)['tunnel_domain'] == ('west.example.test:8443' if available else 'east.example.test')
