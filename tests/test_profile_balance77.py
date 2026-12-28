"""Fresh, authorized profile ranking with isolated helper state and no live connections."""
from unittest.mock import Mock

import pytest

from test_diagnostics37 import BASE, HEADERS, login, web
from test_ios_routing63 import FIRST, SECOND, THIRD, OTHER, NOW, fetch, routes, installed


def setting(h, enabled):
    return h.locked_action({'op': 'profile_balance', 'enabled': enabled})


def summarize(h, loads=(8, 2, 6), *, complete=True):
    gates = h.load_tunnels()['gateways']
    peers = {gates[host]['hub_address']: n for host, n in zip((FIRST, SECOND, THIRD), loads)}
    snap = h.HealthMetrics(queue=0, limit=100, sessions=sum(loads), other=0, service=True, _peers=peers)
    if complete:
        snap.inventory = [dict(State='connected', IP=peer, Username='alice', ID=str(i + 1))
                          for peer, count in peers.items() for i in range(count)]
    h.health_metrics = lambda: snap
    h.health_host_usage = lambda _: (5, 6, None)
    h.health_collect_loss = Mock()
    h.record_vpn_health([])


def test_tunnel_profiles_use_existing_counts_only_and_never_grant_an_extra_entry(routes):
    h = routes
    with h.health_database() as (db, _):
        db.execute('UPDATE samples SET error=NULL')
    before = h.META.read_bytes(), h.TUNNEL.read_bytes()
    summarize(h)
    assert fetch(h)['tunnel_domains'][0] == FIRST
    assert setting(h, True)['enabled'] is True
    assert fetch(h)['tunnel_domains'][0] == FIRST  # A fresh timer result is required.
    summarize(h)
    stable = [p.read_bytes() for p in (h.META, h.TUNNEL, h.HEALTH_DB, h.NODES)]
    for setup in (True, False):
        for ios in (True, False):
            details = fetch(h, setup=setup, ios=ios)
            assert details['tunnel_domains'] == [SECOND, FIRST, THIRD]
            assert details['tunnel_domain'] == SECOND and details['tunnel'] == FIRST
            assert OTHER not in str(details) and 'profile_sessions' not in str(details)
    assert stable == [p.read_bytes() for p in (h.META, h.TUNNEL, h.HEALTH_DB, h.NODES)]
    summarize(h, complete=False)
    assert fetch(h)['tunnel_domains'][0] == FIRST
    summarize(h, (8, 2, 1))
    assert fetch(h)['tunnel_domains'][0] == THIRD
    assert setting(h, False)['enabled'] is False
    assert fetch(h)['tunnel_domains'][0] == FIRST
    assert (h.META.read_bytes(), h.TUNNEL.read_bytes()) == before


@pytest.mark.parametrize('defect', ['stale', 'future', 'missing', 'unhealthy', 'duplicate', 'peer', 'pending', 'no_wg'])
def test_ignore_stale_failed_or_replaced_peer(routes, defect):
    h = routes
    with h.health_database() as (db, _):
        db.execute('UPDATE samples SET error=NULL')
    setting(h, True)
    summarize(h)
    assert fetch(h)['tunnel_domains'][0] == SECOND
    if defect == 'missing':
        h.HEALTH_DB.unlink()
    elif defect in ('stale', 'future', 'unhealthy'):
        with h.health_database() as (db, state):
            if defect == 'unhealthy':
                db.execute('UPDATE samples SET error="public_timeout" WHERE domain=?', (SECOND,))
            else:
                state['last_sample'] = NOW - 66 if defect == 'stale' else NOW + 1
    else:
        registry = h.load_tunnels()
        gates = registry['gateways']
        if defect == 'peer':
            gates[SECOND]['hub_key'] = 'another'
        elif defect == 'duplicate':
            gates[OTHER]['desired']['domain'] = SECOND
        elif defect == 'pending':
            gates[SECOND]['replacement'] = {'expires_at': NOW + 60}
        else:
            gates[SECOND]['diagnostic_checks']['wg_handshake'] = False
        h.save_tunnels(registry)
    result = fetch(h)
    assert result['tunnel_domain'] == (FIRST if defect in ('stale', 'future', 'missing') else THIRD)
    if defect == 'missing':
        assert not h.HEALTH_DB.exists()


def test_stable_ties_distribute_new_imports_without_changing_assignments(routes):
    h = routes
    with h.health_database() as (db, _):
        db.execute('UPDATE samples SET error=NULL')
    setting(h, True)
    summarize(h, (0, 0, 0))
    meta = h.load_meta()
    row = meta['users']['alice']
    counts = dict.fromkeys((FIRST, SECOND, THIRD), 0)
    for i in range(100):
        row['profile_token'] = f'{i:043d}'
        first = h.profile_details(meta, row)['tunnel_domain']
        assert first == h.profile_details(meta, row)['tunnel_domain']
        counts[first] += 1
    assert min(counts.values()) >= 20
    del row['tunnels']
    assert [endpoint['host'] for endpoint in h.profile_details(meta, row)['endpoints']] == [FIRST]


EAST, WEST, NORTH = ('1' * 24, '2' * 24, '3' * 24)


@pytest.fixture
def nodes(routes):
    h = routes
    h.PASSWD.write_text('alice:*:fixturepassword\n')
    meta = h.load_meta()
    row = meta['users']['alice']
    for key in ('tunnel', 'tunnels'):
        del row[key]
    row['nodes'] = [EAST, WEST]
    h.save_meta(meta)
    reg = h.load_nodes()
    reg['admission'] = {'epoch': '', 'slots': {}}
    for key, name, port in ((EAST, 'east', 443), (WEST, 'west', 8443), (NORTH, 'north', 443)):
        reg['nodes'][key] = dict(name=name, host=name + '.example.test', port=port, last_seen=NOW,
                                  vpn_ready=True, admission=True, private=True, certificate_expires=NOW + 3600,
                                  usage_ticket=key[0] * 32)
    for key, rev in h.node_revisions(reg['nodes'], meta).items():
        reg['nodes'][key]['revision'] = rev
    h.save_nodes(reg)
    setting(h, True)
    reg = h.load_nodes()
    for key, sessions in [(EAST, 6), (WEST, 1), (NORTH, 0)]:
        report = dict(usage_ticket=key[0] * 32, available=True, sample_time=42, sampled_at=NOW,
                      session_control=True, users={'alice': dict(sessions=sessions)})
        assert h.receive_node_usage(reg, key, report, NOW)['received']
    return h


@pytest.mark.parametrize('defect', ['vpn', 'stale', 'unknown', 'old_grant', 'unsynced', 'updating', 'moving', 'dns'])
def test_only_synchronized_available_authorized_nodes(nodes, defect):
    h = nodes
    reg = h.load_nodes()
    for setup in (False, True):
        reply = fetch(h, setup=setup)
        assert reply['tunnel_domains'] == ['west.example.test:8443', 'east.example.test']
        assert 'north' not in str(reply) and 'profile_load' not in str(reply)
    west = reg['nodes'][WEST]
    if defect == 'old_grant':
        west['profile_load']['revision'] = ''
    elif defect == 'stale':
        west['profile_load']['at'] -= 66
    elif defect == 'vpn':
        west['vpn_ready'] = False
    elif defect == 'unknown':
        west['profile_load']['sessions'] = None
    elif defect == 'unsynced':
        west['revision'] = ''
    elif defect == 'moving':
        west['change'] = {'action': 'address'}
    elif defect == 'updating':
        west['engine_job'] = {'phase': 'running', 'deadline': NOW + 10}
    else:
        west['checks'] = {'dns': False}
    h.save_nodes(reg)
    assert fetch(h)['tunnel_domain'] == 'east.example.test'


def test_general_route_and_manual_choice_are_preserved(nodes, web):
    h = nodes
    h.save_tunnels(dict(h.load_tunnels(), legacy=''))
    h.NETWORK.write_text('{"primary_host":"main.example.test", "subscription_base_url":"https://sub.example.test"}')
    assert h.profile_details()['endpoints'][0]['host'] == 'main.example.test'
    details = fetch(h, setup=False)
    chosen = web.endpoint_key(details['endpoints'][1])
    assert web.profile_servers(details, retry=chosen)[0]['host'] == 'east.example.test'
    assert setting(h, False) == {'enabled': False, 'ok': True}
    assert fetch(h)['tunnel_domain'] == 'east.example.test'
    assert all('profile_load' not in item for item in h.load_nodes()['nodes'].values())


def test_balance_requires_strict_admin_request_and_separate_setting(web, routes):
    path = '/api/nodes/profile-balance'
    admin = login(web)
    body = {'enabled': True}
    assert login(web, name=None).post(path, headers=HEADERS, base_url=BASE, json=body).status_code == 401
    assert admin.post(path, base_url=BASE, json=body).status_code == 400
    assert admin.post(path, base_url='http://panel.example.test', headers=HEADERS, json=body).status_code == 403
    for extra in ({'enabled': 'true'}, {'enabled': 1}, {'enabled': None}, {'active': 'local', **body}):
        with pytest.raises(ValueError, match='node_invalid'):
            routes.locked_action({'op': 'profile_balance', **extra})
        assert admin.post(path, base_url=BASE, headers=HEADERS, json=extra).status_code == 400
    web.helper.assert_not_called()
    assert admin.post(path, base_url=BASE, headers=HEADERS, json=body).status_code == 200
    web.helper.assert_called_once_with({'op': 'profile_balance', 'enabled': True})
