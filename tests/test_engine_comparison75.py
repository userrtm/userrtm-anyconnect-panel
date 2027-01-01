"""Authenticated node reports, ordering and public summaries. Synthetic data only."""
import fcntl
import json
import time
from unittest.mock import Mock

import pytest

from test_tunnel_policy import call, hub, customer, installed
from test_node_access74 import enroll

BASE = {'version': '1.6.1', 'build': 'mobile-adaptive', 'digest': 'a' * 64}
OTHER = {'version': '1.2.4', 'build': 'system', 'digest': 'b' * 64}


def report(h, node, engine, **extras):
    opts = dict(key=node['key'], checks={'admission': True, 'engine': engine, **extras},
                certificate_expires=int(time.time()) + 3600, vpn_ready=True, version='1.8.103')
    out = call(h, 'sync_node', **opts)
    ack = call(h, 'sync_node', revision=out['revision'], **opts)
    assert ack['accounts'] is None
    assert 'digest' not in json.dumps(ack)


def diagnostic(h, key):
    h.diagnostic_targets = lambda: {key: {'host': 'north.example.test', 'port': 443}}
    h.public_endpoint_checks = lambda *a: {'endpoint_tls': True}
    return call(h, 'diagnostics', target=key)


@pytest.mark.parametrize('bad', [
    None, False, [], 'ocserv', {}, {**BASE, 'build': []}, {**BASE, 'build': 'other'},
    {**BASE, 'version': '1.3.0'}, {**BASE, 'version': '1.6.1\n'}, {**BASE, 'version': None},
    {**BASE, 'digest': 'x' * 64}, {**BASE, 'digest': False}, {**BASE, 'path': '/tmp/untrusted'},
    {**OTHER, 'version': '1.0001.1'}, {**OTHER, 'version': '1.2.1٣'},
    {**BASE, 'version': '<html>'}, {**BASE, 'version': '1.6.1.1'}
])
def test_bad_engine_cannot_invalidate_sync_or_contribute_to_parity(installed, bad):
    _, fields = installed.node_report({'checks': dict(engine=bad, udp=True, udp_forwarding='yes',
                                                     udp_firewall=1, https=False)})
    assert fields == {'udp': True, 'https': False}


@pytest.mark.parametrize('local,remote,expected', [
    (BASE, BASE, 'same'), (BASE, OTHER, 'different'),
    (BASE, dict(BASE, build='stock'), 'different'),
    (BASE, dict(BASE, digest='b' * 64), 'different'),
    (None, BASE, 'unknown'), (BASE, None, 'unknown'),
    (OTHER, dict(OTHER, digest=None), 'unknown'), (dict(OTHER, digest=None), OTHER, 'unknown')
])
def test_engine_on_card_and_manual_report(hub, local, remote, expected):
    h = hub
    node = enroll(h, 'test')
    key = node['id']
    report(h, node, remote, udp=True, udp_forwarding=True, udp_firewall=False)
    h.running_ocserv_engine = Mock(return_value=local)
    before = [p.read_bytes() for p in (h.META, h.NODES, h.PASSWD)]
    view = call(h, 'nodes')
    card, = view['nodes']
    assert card['version'] == '1.8.103' and card['status'] == 'ready'
    assert view['local_engine'] == (h.engine_label(local) if remote else None)
    diag = diagnostic(h, key)
    assert diag['udp'] and diag['udp_forwarding'] and not diag['udp_firewall']
    assert diag['local_engine'] == h.engine_label(local) and diag['endpoint_tls']
    for data in (card, diag):
        assert data['engine'] == h.engine_label(remote)
        assert data['engine_comparison'] == expected
        assert 'digest' not in json.dumps(data) and '_engine' not in data
        assert node['key'] not in json.dumps(data)
    assert before == [p.read_bytes() for p in (h.META, h.NODES, h.PASSWD)]


def test_single_probe_without_admission_lock(hub):
    h = hub
    one = enroll(h, 'north')
    two = enroll(h, 'south')
    count = []

    def unlocked():
        with h.CUSTOMER_LOCK.open('a') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            count.append(True)
        return BASE

    h.running_ocserv_engine = unlocked
    report(h, one, BASE)
    report(h, two, OTHER)
    assert not count
    cards = call(h, 'nodes')['nodes']
    assert count == [True]
    assert {row['engine_comparison'] for row in cards} == {'same', 'different'}
    routed = call(h, 'route_nodes', active=one['id'], standby=two['id'])
    assert count == [True, True] and 'digest' not in json.dumps(routed)


@pytest.mark.parametrize('when', [-90, 90])
def test_offline_or_future_report_never_describes_current_engine(hub, when):
    h = hub
    one = enroll(h, 'north')
    report(h, one, BASE, udp=True, udp_forwarding=True)
    data = h.load_nodes()
    data['nodes'][one['id']]['last_seen'] = int(time.time()) + when
    h.save_nodes(data)
    h.running_ocserv_engine = Mock(return_value=BASE)
    view = call(h, 'nodes')
    h.running_ocserv_engine.assert_not_called()
    report_view = diagnostic(h, one['id'])
    assert 'udp' not in report_view and 'udp_forwarding' not in report_view
    for item in (view['nodes'][0], report_view):
        assert item['engine_comparison'] == 'unknown'
        assert item['engine'] is None


def test_legacy_heartbeat_clears_previous_facts(hub):
    h = hub
    one = enroll(h, 'north')
    report(h, one, OTHER, udp_firewall=True)
    h.running_ocserv_engine = Mock(return_value=OTHER)
    assert call(h, 'nodes')['nodes'][0]['engine_comparison'] == 'same'
    call(h, 'sync_node', key=one['key'], version='1.8.74', checks={'nat': True})
    view = diagnostic(h, one['id'])
    assert 'udp_firewall' not in view and 'engine' in view and view['engine'] is None
    assert view['engine_comparison'] == 'unknown'
    assert 'engine' not in h.load_nodes()['nodes'][one['id']]['checks']
