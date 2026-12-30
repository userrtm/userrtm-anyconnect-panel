"""Fresh capacity evidence must agree across auto-failover, private backups and profile ranking."""
import pytest

from test_node_management74 import FIRST, SECOND, monitor, provision
from test_profile_balance77 import EAST, WEST, NOW, fetch, installed, nodes, routes, setting


def report(kind, limit):
    if kind == 'legacy':
        return '1.8.95', dict(udp=True, session_limit=limit)
    checks = dict(listener_probe=True, tcp=True, udp=True, pool_checked=True, client_limit=limit)
    if kind == 'partial':
        return '1.8.96', checks
    slots = 5 if kind == 'small_pool' else 253
    return '1.8.97', dict(checks, pool_slots=slots, pool_id='c'*16, session_limit=min(limit, slots))


@pytest.mark.parametrize('kind', ['legacy', 'partial', 'pool', 'small_pool'])
def test_full_standby_resets_votes_then_requires_three_new_heartbeats(monitor, kind):
    h = monitor
    h.load_tunnels = lambda: {'gateways': {}, 'legacy': ''}
    reg = provision(h)
    standby = reg['nodes'][SECOND]
    token = 'n'*43
    h.save_node_token(standby, token)
    h.set_node_failover(reg, dict(op='node_failover', enabled=True), h.now)
    before = h.META.read_bytes()
    version, checks = report(kind, 10)
    ceiling = 5 if kind == 'small_pool' else 10
    start = h.now

    def heartbeat(offset, count):
        h.now = start + offset
        h.locked_action(dict(op='sync_node', key=SECOND+'.'+token, version=version, checks=checks,
                             telemetry={'sessions': count}, certificate_expires=start+3600,
                             vpn_ready=True, revision=standby['revision']))
        return h.load_nodes()

    for offset in (75, 90):
        assert heartbeat(offset, ceiling-1)['active'] == FIRST
    for offset in (105, 120, 135, 150):
        reg = heartbeat(offset, ceiling + int(offset == 150))
        assert reg['active'] == FIRST and reg['standby'] == SECOND
        assert reg['auto_failover'] == {'pair': [FIRST, SECOND]}
        assert h.personal_node_state(reg['nodes'][SECOND], h.now) is None
    for offset in (165, 180):
        assert heartbeat(offset, ceiling-1)['active'] == FIRST
    reg = heartbeat(195, ceiling-1)
    assert reg['active'] == SECOND and reg['standby'] == FIRST and 'auto_failover' not in reg
    assert h.META.read_bytes() == before


def test_capacity_is_only_an_automatic_destination_veto(monitor):
    h = monitor
    h.load_tunnels = lambda: {'gateways': {}, 'legacy': ''}
    reg = provision(h)
    a, b = [reg['nodes'][key] for key in (FIRST, SECOND)]
    a.update(checks={'session_limit': 10}, telemetry={'sessions': 10})
    assert h.failover_eligible(reg, h.now)  # full primary, legacy standby without measurements
    b.update(checks={'session_limit': 10}, telemetry={'sessions': 10})
    with pytest.raises(ValueError, match='node_failover_required'):
        h.set_node_failover(reg, dict(op='node_failover', enabled=True), h.now)
    assert 'auto_failover' not in reg and h.failover_pair(reg) == [FIRST, SECOND]
    assert not h.node_at_capacity(b, h.now+66)
    assert not h.node_at_capacity(b, h.now-1)


@pytest.mark.parametrize('kind', ['legacy', 'partial', 'pool', 'small_pool'])
@pytest.mark.parametrize('first_full', [True, False])
def test_load_balancing_excludes_full_nodes_in_both_saved_orders(nodes, kind, first_full):
    h = nodes
    reg = h.load_nodes()
    east, west = [reg['nodes'][key] for key in (EAST, WEST)]
    full, available = (east, west) if first_full else (west, east)
    for node, source, limit, used in ((full, kind, 10, 5 if kind == 'small_pool' else 10),
                                      (available, 'pool', 100, 20)):
        version, checks = report(source, limit)
        node.update(version=version, checks=checks, telemetry={'sessions': used})
        h.observe_node_capacity81(node, NOW, checks.get('session_limit'), used)
        node['profile_load']['sessions'] = used
    h.save_nodes(reg)
    before = h.NODES.read_bytes(), h.META.read_bytes()
    for setup in (True, False):
        assert fetch(h, setup=setup)['endpoints'][0]['host'] == available['host']
    assert before == (h.NODES.read_bytes(), h.META.read_bytes())
    # If all eligible peers are full, retain the saved order.
    h.observe_node_capacity81(available, NOW, 100, 100)
    available['profile_load']['sessions'] = 100
    h.save_nodes(reg)
    assert fetch(h)['endpoints'][0]['host'] == east['host']
    setting(h, False)
    assert fetch(h)['endpoints'][0]['host'] == east['host']


def test_full_primary_does_not_override_explicit_priorities_or_a_disabled_balancer(nodes):
    h = nodes
    reg = h.load_nodes()
    east = reg['nodes'][EAST]
    east.update(checks={'udp': True, 'session_limit': 10})
    east['profile_load']['sessions'] = 10
    reg['nodes'][WEST]['profile_load']['sessions'] = 20
    h.save_nodes(reg)
    # A fresh acknowledged count can prove the ceiling even if telemetry is missing.
    assert fetch(h)['endpoints'][0]['host'] == 'west.example.test'
    meta = h.load_meta()
    user = meta['users']['alice']
    user['backup_primary'] = h.backup_preference(user, ['node', 'node'])
    h.save_meta(meta)
    assert fetch(h)['endpoints'][0]['host'] == east['host']
    del user['backup_primary']
    h.save_meta(meta)
    setting(h, False)
    assert fetch(h)['endpoints'][0]['host'] == east['host']
