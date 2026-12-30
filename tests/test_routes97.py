"""Concurrent general failover reviews must not change customer access."""
from unittest.mock import patch

import pytest

from test_node_management74 import (FIRST, SECOND, BASE, HEADERS, installed, login,
                                    monitor, provision, web)


def test_same_grants_and_single_metadata_pass(monitor):
    h = monitor
    h.load_tunnels = lambda: {'gateways': {}, 'legacy': ''}
    provision(h)
    h.META.write_text('{"users":{"test":{"nodes":["' + FIRST + '"]}}}')
    before = h.META.read_bytes()
    with patch.object(h, 'load_meta', wraps=h.load_meta) as reads:
        view = h.locked_action({'op': 'nodes'})
    assert reads.call_count == 1
    assert {node['id']:node['count'] for node in view['nodes']} == {FIRST:1, SECOND:0}
    assert h.META.read_bytes() == before


@pytest.mark.parametrize('changed', ['primary', 'replacement', 'standby', 'private', 'auto'])
@pytest.mark.parametrize('op', ['route_nodes', 'node_failover'])
def test_review_again_when_peer_or_route_changes(monitor, changed, op):
    h = monitor
    h.load_tunnels = lambda: {'gateways': {}, 'legacy': ''}
    reg = provision(h)
    ticket = h.locked_action({'op':'nodes'})['routing_revision']
    if changed == 'replacement':
        reg['nodes'][FIRST]['ip'] = '192.0.2.21'
    elif changed == 'primary':
        reg['active'], reg['standby'] = SECOND, FIRST
    elif changed == 'standby':
        reg['standby'] = ''
    elif changed == 'private':
        reg['nodes'][SECOND]['private'] = True
    else:
        reg['auto_failover'] = {'pair':[FIRST, SECOND]}
    h.save_nodes(reg)
    before = h.load_nodes(), h.META.read_bytes(), h.PASSWD.read_bytes()
    args = {'active':SECOND, 'standby':FIRST} if op == 'route_nodes' else {'enabled':True}
    with pytest.raises(ValueError, match='node_changed'):
        h.locked_action(dict(op=op, routing_revision=ticket, **args))
    assert before == (h.load_nodes(), h.META.read_bytes(), h.PASSWD.read_bytes())


def test_heartbeat_does_not_invalidate_review(monitor):
    h = monitor
    h.load_tunnels = lambda: {'gateways': {}, 'legacy': ''}
    reg = provision(h)
    ticket = h.locked_action({'op':'nodes'})['routing_revision']
    reg['nodes'][FIRST]['last_seen'] -= 1
    h.save_nodes(reg)
    h.locked_action(dict(op='node_failover', enabled=True, routing_revision=ticket))
    assert h.load_nodes()['auto_failover']['pair'] == [FIRST, SECOND]


@pytest.mark.parametrize('url,op,body', [
    ('failover','node_failover',{'enabled':True}),
    ('routing','route_nodes',{'active':FIRST,'standby':SECOND})])
def test_review_transported_to_locked_action(web, url, op, body):
    admin = login(web)
    def send(value):
        return admin.post('/api/nodes/'+url, base_url=BASE, headers=HEADERS,
                          json=dict(body, routing_revision=value))
    for value in (None, '', ['a'*64], 'b'*63, 'c'*65):
        assert send(value).status_code == 400
    web.helper.assert_not_called()
    assert send('a'*64).status_code == 200
    web.helper.assert_called_once_with(dict(body, op=op, routing_revision='a'*64))
