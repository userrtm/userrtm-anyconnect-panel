"""Dashboard and permission editor use the same persistent registration date."""
import time

from test_node_access74 import acl, sync
from test_tunnel_policy import call, customer, hub, installed


def test_registration_survives_heartbeats_and_handles_legacy_rows(acl):
    h, east, west = acl
    registry = h.load_nodes()
    new = registry['nodes'][east['id']]
    assert 0 < new['registered_at'] <= int(time.time())
    new['registered_at'] -= 500
    old = registry['nodes'][west['id']]
    del old['registered_at']
    h.save_nodes(registry)
    sync(h, east)
    cards = {r['id']: r for r in call(h, 'nodes')['nodes']}
    options = {r['id']: r for r in call(h, 'node_access')['nodes']}
    assert cards[east['id']]['registered_at'] == options[east['id']]['registered_at'] == new['registered_at']
    assert cards[west['id']]['registered_at'] is options[west['id']]['registered_at'] is None
    assert options[east['id']]['eligible'] is True
    assert 'registered_at' not in h.load_nodes()['nodes'][west['id']]
