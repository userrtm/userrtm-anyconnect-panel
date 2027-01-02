"""Public names in the private enrollment pilot. Synthetic registries and local locks only."""
import time

import pytest

from test_certificate_ingress import (
    ONE, TWO, THREE, pilot, hub, customer, installed, fetch, grant, healthy,
    update_gate, sample, publish, enroll, enroll_third,
)
from test_tunnel_policy import card, call, policy


def edit(h, key=ONE, **changes):
    body = dict(alias='Panel only', capacity=7, pinned=False, revision=policy(h)['revision'])
    return call(h, 'set_tunnel_display', gateway=key, **dict(body, **changes))


def snapshot(h, names):
    get = fetch(h)
    check = fetch(h, check=True)
    for field in ('certificate_nodes', 'certificate_labels', 'certificate_generation'):
        assert get[field] == check[field]
    assert get['certificate_labels'] == names
    assert names.keys() <= set(get['certificate_nodes'])
    return get['certificate_generation']


def test_explicit_publish_legacy_post_clear_and_revision(pilot):
    h = pilot
    assert 'public_name' not in card(h, ONE)
    before = snapshot(h, {})
    edit(h, alias='Node 5')
    assert snapshot(h, {}) == before
    legacy = dict(alias='Node 5', capacity=7, pinned=False)
    assert h.load_tunnels()['gateways'][ONE]['display'] == legacy == h.display_options(legacy)
    old = policy(h)['revision']
    edit(h, public_name='  Türkmenistan  01 ')
    assert card(h, ONE)['public_name'] == 'Türkmenistan 01'
    saved = h.load_tunnels()['gateways'][ONE]
    assert saved['setup_public_name'] == 'Türkmenistan 01'
    assert saved['display'] == {'alias':'Panel only','capacity':7,'pinned':False}
    assert h.display_options(saved['display']) == saved['display']
    published = snapshot(h, {ONE: 'Türkmenistan 01'})
    assert published != before
    with pytest.raises(ValueError, match='tunnel_changed'):
        edit(h, revision=old, public_name='Stale')
    edit(h, alias='Panel only 02', pinned=True)
    assert card(h, ONE)['public_name'] == 'Türkmenistan 01'
    assert snapshot(h, {ONE: 'Türkmenistan 01'}) == published
    edit(h, public_name='Berlin')
    assert snapshot(h, {ONE: 'Berlin'}) != published
    edit(h, public_name='')
    assert 'public_name' not in card(h, ONE)
    assert 'public_name' not in h.load_tunnels()['gateways'][ONE]['display']
    assert 'setup_public_name' not in h.load_tunnels()['gateways'][ONE]
    assert snapshot(h, {}) == before


def test_reject_unsafe_names_without_mutation(pilot):
    h = pilot
    good = 'İstanbul Сервер ' + 'G' * 32
    assert len(good) == 48
    edit(h, public_name=good)
    before = h.TUNNEL.read_bytes()
    for bad in (None, 42, False, [], '0x7f000001', '123456', '10.0.0.1', '::1', 'vpn.example.test',
                'https://vpn.test', 'VPN@example.test', 'VPN / 1', 'VPN\\1', '🌍', '<b>VPN</b>',
                '   ', 'VPN\t', '\nVPN', 'VPN\r', 'VPN\x00', 'VPN\u202e', 'VPN\u200b', good + 'A'):
        with pytest.raises(ValueError, match='tunnel_invalid'):
            edit(h, public_name=bad)
    assert h.TUNNEL.read_bytes() == before
    snapshot(h, {ONE: good})


def test_labels_follow_grants_and_newly_ready_tunnels_only(pilot, monkeypatch):
    h = pilot
    edit(h, public_name='Almanya 1')
    edit(h, TWO, public_name='Hollanda 2')
    both = {ONE: 'Almanya 1', TWO: 'Hollanda 2'}
    snapshot(h, {ONE: both[ONE]})
    for check in (False, True):
        assert 'certificate_labels' not in fetch(h, name='alice', check=check)
    grant(h, tunnel=TWO, tunnels=[TWO, ONE])
    mixed = snapshot(h, both)
    enroll_third(h, monkeypatch, publish_now=False)
    edit(h, THREE, public_name='Paris')
    grant(h, tunnel='*', tunnel_all=True)
    snapshot(h, both)
    publish(h, THREE)
    snapshot(h, both)
    healthy(h, THREE)
    assert snapshot(h, {**both, THREE: 'Paris'}) != mixed
    grant(h, tunnel=ONE)
    snapshot(h, {ONE: both[ONE]})
    grant(h)
    assert 'certificate_labels' not in fetch(h, check=True)


def test_block_and_domain_change_invalidate_existing_label(pilot):
    h = pilot
    edit(h, public_name='Paris')
    edit(h, TWO, public_name='Berlin')
    grant(h, tunnel=TWO, tunnels=[TWO, ONE])
    original = snapshot(h, {ONE: 'Paris', TWO: 'Berlin'})
    update_gate(h, error='public_banned')
    blocked = snapshot(h, {TWO: 'Berlin'})
    assert blocked != original and fetch(h)['certificate_nodes'] == [TWO]
    new = 'current.example.test'
    previous = h.load_tunnels()['gateways'][ONE]
    current = dict(previous['applied'], domain=new, id='e'*24)
    update_gate(h, desired=current, error=None)
    assert snapshot(h, {TWO: 'Berlin'}) == blocked
    update_gate(h, applied=current)
    assert snapshot(h, {TWO: 'Berlin'}) == blocked
    sample(h, new)
    latest = snapshot(h, {new: 'Paris', TWO: 'Berlin'})
    assert latest not in (original, blocked) and ONE not in fetch(h)['certificate_nodes']


def test_private_node_requires_grant_and_current_path(pilot, monkeypatch):
    h = pilot
    n = enroll(h, 'east', private=True, port=9443, report=True)
    grant(h, nodes=[n['id']], tunnel=ONE)
    now = int(time.time()) + 2
    monkeypatch.setattr(h.time, 'time', lambda: now)
    payload = dict(key=n['key'], checks={'admission': True, 'device_gateway': 'ready'},
                   certificate_expires=now+3600, vpn_ready=True)
    sync = call(h, 'sync_node', **payload)
    call(h, 'sync_node', revision=sync['revision'], **payload)
    addr = 'east.example.test:9443'
    edit(h, public_name='Paris')
    original = snapshot(h, {addr: 'east', ONE: 'Paris'})
    registry = h.load_nodes()
    gateway = registry['nodes'][n['id']]
    gateway['name'] = 'Node 5'
    h.save_nodes(registry)
    renamed = snapshot(h, {addr: 'Node 5', ONE: 'Paris'})
    assert renamed != original
    gateway['name'] = 'Administrator note'
    h.save_nodes(registry)
    assert snapshot(h, {ONE: 'Paris'}) != renamed
    assert addr in fetch(h)['certificate_nodes']
    gateway['name'] = 'Node 5'
    for changes in ({'checks': dict(gateway['checks'], https=False)}, {'path_down': True},
                    {'maintenance': True}, {'awaiting_endpoint_sync': True}, {'admission': False}):
        registry['nodes'][n['id']] = dict(gateway, **changes)
        h.save_nodes(registry)
        assert snapshot(h, {ONE: 'Paris'}) != renamed
        assert fetch(h)['certificate_nodes'] == [ONE]
    registry['nodes'][n['id']] = gateway
    h.save_nodes(registry)
    assert snapshot(h, {addr: 'Node 5', ONE: 'Paris'}) == renamed
    grant(h, tunnel=ONE)
    snapshot(h, {ONE: 'Paris'})


def test_only_conventional_node_names_are_public(pilot):
    h = pilot
    for safe in ('Node 5', 'Node-09', 'İstanbul', 'Almanya 01', 'Сервер 2'):
        assert h._certificate_node_label({'name': safe}) == safe
    for name in ('Node 5\n', 'root', '10.20.30.40', 'vpn.example.test', 'Node 5 user', 'Node 5555',
                 'https://vpn.example.test', '192.0.2.1:443', None):
        assert not h._certificate_node_label({'name': name})
    assert not h._certificate_node_label({'name': 'Node 5', 'conversion_display': {'alias': 'Node 5'}})
    for host in ('10.20.30.40', '::1', '12345678', 'intranet'):
        assert not h._certificate_public_domain(host)
