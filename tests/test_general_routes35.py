"""Management choices must match the shared VPN profile without changing customer routes."""
import json

import pytest

from test_tunnel_policy import MAIN, ONE, TWO, assert_only, assign, call, customer, hub, installed, publish


def test_restricting_selected_gateway_preserves_disk_and_uses_settings(hub):
    h = hub
    call(h, 'route_nodes', active=h.tunnel_choice(ONE), standby=h.tunnel_choice(TWO))
    assign(h, ONE, 'alice')
    prior = [p.read_bytes() for p in (h.NODES, h.META, h.TUNNEL)]
    for _ in range(2):
        view = call(h, 'nodes')
        assert set(view['tunnels']) == {h.tunnel_choice(TWO)}
        assert view['active'] == '' and view['standby'] == h.tunnel_choice(TWO)
        assert call(h, 'profile')['endpoints'][0]['host'] == MAIN
        assert_only(h, 'alice', ONE)
    assert [p.read_bytes() for p in (h.NODES, h.META, h.TUNNEL)] == prior
    assert call(h, 'route_nodes', active=h.tunnel_choice(TWO), standby='')['active'] == h.tunnel_choice(TWO)
    assert call(h, 'profile')['endpoints'][0]['host'] == TWO
    assert_only(h, 'alice', ONE)


@pytest.mark.parametrize('slot', ['active', 'standby'])
def test_private_original_id_and_public_domain_cannot_be_submitted_after_rename(hub, slot):
    h = hub
    call(h, 'route_nodes', active=h.tunnel_choice(TWO), standby=h.tunnel_choice(ONE))
    assign(h, ONE, 'alice')
    new = 'renamed.example.test'
    call(h, 'tunnel_domain', gateway=ONE, expected=call(h, 'tunnel_status', gateway=ONE)['applied']['id'], domain=new)
    publish(h, ONE)
    previous = h.NODES.read_bytes()
    view = call(h, 'nodes')
    assert set(view['tunnels']) == {h.tunnel_choice(TWO)}
    assert view['active'] == h.tunnel_choice(TWO) and view['standby'] == ''
    for host in (ONE, new):
        request = {'active': '', 'standby': '', slot: h.tunnel_choice(host)}
        with pytest.raises(ValueError, match='tunnel_private'):
            call(h, 'route_nodes', **request)
    assert h.NODES.read_bytes() == previous
    assert_only(h, 'alice', new)


@pytest.mark.parametrize('standby', ['local', 'tunnel:' + TWO, ''])
def test_general_address_falls_back_to_public_standby_then_to_published_relay(hub, standby):
    h = hub
    h.NETWORK.write_text(json.dumps({'primary_host': ONE, 'primary_port': 443}))
    call(h, 'route_nodes', active=h.tunnel_choice(ONE), standby=standby)
    assign(h, ONE, 'alice')
    old = h.NODES.read_bytes()
    view = call(h, 'nodes')
    assert view['active'] == (standby or h.tunnel_choice(TWO))
    assert view['standby'] == ''
    assert call(h, 'profile')['endpoints'][0]['host'] == (MAIN if standby == 'local' else TWO)
    assert h.NODES.read_bytes() == old


def test_legacy_and_duplicate_addresses_cannot_bypass_private_selection(hub):
    h = hub
    assign(h, ONE, 'alice')
    h.VPN_DOMAIN.write_text(ONE)
    tunnels = h.load_tunnels()
    tunnels['legacy'] = ONE
    tunnels['gateways']['duplicate.test'] = {'applied': {'target': 'local', 'domain': ONE}}
    h.save_tunnels(tunnels)
    node_id = 'e' * 24
    h.save_nodes({'active': 'tunnel', 'standby': node_id, 'nodes': {
        node_id: {'name': 'Legacy', 'host': ONE, 'port': 4443}}})
    before = h.NODES.read_bytes()
    view = call(h, 'nodes')
    assert view['active'] == h.tunnel_choice(TWO) and not view['standby']
    assert view['local_route_blocked'] is True
    assert view['nodes'][0]['route_blocked'] is True
    assert set(view['tunnels']) == {h.tunnel_choice(TWO)}
    assert call(h, 'profile')['endpoints'][0]['host'] == TWO
    for private in ('tunnel', 'local', node_id, 'tunnel:duplicate.test'):
        with pytest.raises(ValueError, match='tunnel_private'):
            call(h, 'route_nodes', active=private, standby='')
    assert h.NODES.read_bytes() == before


def test_no_public_gateway_does_not_publish_or_reassign_a_private_one(hub):
    h = hub
    call(h, 'route_nodes', active=h.tunnel_choice(ONE), standby=h.tunnel_choice(TWO))
    h.NETWORK.write_text(json.dumps({'primary_host': ONE, 'backup_host': TWO}))
    assign(h, ONE, 'alice')
    assign(h, TWO)
    result = call(h, 'nodes')
    assert not result['active'] and not result['standby'] and not result['tunnels']
    assert h.profile_endpoints() == []
    assert_only(h, 'alice', ONE)


def test_known_public_ip_and_pending_domain_stay_out_of_shared_profiles(hub):
    h = hub
    assign(h, ONE, 'alice')
    pending = 'next.example.test'
    call(h, 'tunnel_domain', gateway=ONE, expected=call(h, 'tunnel_status', gateway=ONE)['applied']['id'],
         domain=pending)
    public_ip = h.load_tunnels()['gateways'][ONE]['public_ip']
    h.NETWORK.write_text(json.dumps({'primary_host': public_ip, 'backup_host': pending}))
    assert call(h, 'nodes')['active'] == h.tunnel_choice(TWO)
    assert [entry['host'] for entry in call(h, 'profile')['endpoints']] == [TWO]
    assert_only(h, 'alice', ONE)


def test_legacy_selection_fallback_matches_shared_profile_and_drops_duplicate_standby(hub):
    h = hub
    assign(h, ONE, 'alice')
    tunnels = h.load_tunnels()
    tunnels['legacy'] = ONE
    h.save_tunnels(tunnels)
    h.save_nodes({'active': h.tunnel_choice(TWO), 'standby': 'local', 'nodes': {}})
    view = call(h, 'nodes')
    assert view['active'] == view['standby'] == ''
    assert [entry['host'] for entry in call(h, 'profile')['endpoints']] == [MAIN, TWO]


def test_legacy_node_matching_private_host_is_filtered_case_insensitively(hub):
    h = hub
    assign(h, ONE, 'alice')
    node_id = 'e' * 24
    h.save_nodes({'active': node_id, 'standby': '', 'nodes': {
        node_id: {'name': 'Alias', 'host': ONE.upper(), 'port': 443}}})
    assert call(h, 'nodes')['nodes'][0]['route_blocked']
    assert [entry['host'] for entry in call(h, 'profile')['endpoints']] == [MAIN, TWO]
