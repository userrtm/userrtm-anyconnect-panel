"""Isolated admin changes with identity, role, session and TLS checks."""
import time

import pytest

from test_node_setup74 import fleet, installed, panel, setup, healthy, fingerprint, IP, HOST
from test_diagnostics37 import web, login, BASE, HEADERS


def view(h, node):
    return next(row for row in panel(h, 'nodes')['nodes'] if row['id'] == node.id)


def current(h, node, ip=IP):
    first = panel(h, 'sync_node', key=node.key)
    state = healthy('east.example.test', first['revision'])
    state['checks'] = {}
    panel(h, 'sync_node', key=node.key, **state)
    reg = h.load_nodes()
    reg['nodes'][node.id].update(ip=ip, telemetry={'sessions':0})
    h.save_nodes(reg)
    return state


@pytest.mark.parametrize('scope', ['ip', 'domain'])
def test_scoped_target_only_applies_after_agent_dns_and_tls(fleet, monkeypatch, scope):
    h, (node, other) = fleet
    state = current(h, node, '9.9.9.9' if scope == 'ip' else IP)
    original = h.load_nodes()
    old = original['nodes'][node.id]
    target = old['host'] if scope == 'ip' else HOST
    revision = view(h, node)['node_revision']
    assert len(revision) == 64
    meta = h.META.read_bytes()
    unchanged = dict(scope=scope, node_revision=revision, ip=old['ip'], host=old['host'])
    with pytest.raises(ValueError, match='node_setup_'):
        setup(h, node, 'address', **unchanged)
    bad = dict(unchanged, host=HOST, ip='4.4.4.4')
    with pytest.raises(ValueError, match='node_setup_'):
        setup(h, node, 'address', **bad)
    assert h.load_nodes() == original
    ticket = setup(h, node, 'address', **dict(unchanged, host=target, ip=IP))['change']
    assert ticket['host'] == target and ticket['ip'] == IP
    with pytest.raises(ValueError, match='node_setup_stale'):
        setup(h, node, 'address', **dict(unchanged, host=target, ip=IP))
    state['setup']['host'] = target
    panel(h, 'sync_node', key=node.key, **state)
    monkeypatch.setattr(h, 'gateway_ip_matches', lambda *args: False)
    with pytest.raises(ValueError, match='node_setup_dns'):
        setup(h, node, 'apply', change_id=ticket['id'])
    assert h.load_nodes()['nodes'][node.id]['host'] == old['host']
    assert h.load_nodes()['nodes'][node.id]['ip'] == old['ip']
    fingerprint(h, monkeypatch)
    monkeypatch.setattr(h, 'gateway_ip_matches', lambda host, ip: host == target and ip == IP)
    assert setup(h, node, 'apply', change_id=ticket['id'])['applied']
    after = h.load_nodes()['nodes']
    assert after[node.id]['host'] == target and after[node.id]['ip'] == IP
    assert after[node.id]['token_digest'] == old['token_digest']
    assert after[other.id] == original['nodes'][other.id]
    assert h.META.read_bytes() == meta


@pytest.mark.parametrize('reason', ['owner', 'sessions', 'updated', 'standby', 'change', 'missing', 'exit'])
def test_removal_rechecks_node_even_when_a_dialog_is_open(fleet, reason):
    h, (node, _) = fleet
    current(h, node)
    revision = view(h, node)['node_revision']
    reg = h.load_nodes()
    row = reg['nodes'][node.id]
    if reason == 'owner':
        meta = h.load_meta()
        meta['users']['alice']['nodes'] = [node.id]
        h.save_meta(meta)
    elif reason == 'sessions':
        row['telemetry']['sessions'] = 1
    elif reason == 'updated':
        row['name'] = 'another'
    elif reason == 'standby':
        reg['standby'] = node.id
    elif reason == 'missing':
        row.pop('telemetry')
    elif reason == 'exit':
        h.load_tunnels = lambda: {'gateways': {'a.example.test':{'desired':{'target':node.id}}}}
    elif reason == 'change':
        row['change'] = {'id':'a'*24,'expires_at':int(time.time())+600}
    h.save_nodes(reg)
    meta = h.META.read_bytes()
    with pytest.raises(ValueError, match='node_(in_use|setup_busy|setup_stale)'):
        panel(h, 'remove_node', id=node.id, node_revision=revision)
    assert h.load_nodes() == reg
    assert h.META.read_bytes() == meta


def test_removal_only_after_review_and_no_dependencies(fleet):
    h, (node, other) = fleet
    current(h, node)
    revision = view(h, node)['node_revision']
    before = h.META.read_bytes()
    assert panel(h, 'remove_node', id=node.id, node_revision=revision)['removed']
    assert set(h.load_nodes()['nodes']) == {other.id}
    assert h.META.read_bytes() == before


def test_removal_admin_https_csrf_and_revision(web):
    admin = login(web)
    url = '/api/nodes/' + 'a'*24
    body = dict(node_revision='4'*64)
    assert admin.delete(url, base_url=BASE, json=body).status_code == 400
    assert admin.delete(url, base_url='http://panel.example.test', headers=HEADERS, json=body).status_code == 403
    for bad in [{}, {'node_revision':False}, dict(body, op='nodes'), dict(body, id='x'), {'node_revision':'x'*64}]:
        assert admin.delete(url, base_url=BASE, headers=HEADERS, json=bad).status_code == 400
    web.helper.assert_not_called()
    assert admin.delete(url, base_url=BASE, headers=HEADERS, json=body).status_code == 200
    web.helper.assert_called_once_with(dict(op='remove_node', id='a'*24, **body))
