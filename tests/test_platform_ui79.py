"""Offline compatibility reporting on the panel, VPN node and tunnel agent."""
import json
import time
from unittest.mock import Mock

import pytest

from test_engine_comparison75 import BASE, OTHER, report
from test_node_access74 import enroll
from test_restore_integration import load_module
from test_tunnel_policy import ONE, call, customer, hub, installed, policy


HOST = {'os': 'ubuntu', 'release': '26.04', 'arch': 'amd64'}


@pytest.mark.parametrize('os_id, version, machine, expected', [
    ('ubuntu', '22.04', 'x86_64', dict(HOST, release='22.04')),
    ('ubuntu', '24.04', 'x86_64', dict(HOST, release='24.04')),
    ('ubuntu', '26.04', 'x86_64', HOST),
    ('ubuntu', '26.04', 'aarch64', dict(HOST, arch='arm64')),
    ('ubuntu', '26.04', 'ppc64le', dict(HOST, arch='other')),
    ('debian', '12', 'x86_64', dict(HOST, os='other', release='')),
    ('other', '26.04\nPATH', 'untrusted', dict(HOST, os='other', release='', arch='other')),
])
def test_host_report_bounded(installed, os_id, version, machine, expected):
    runtime = Mock()
    runtime.freedesktop_os_release.return_value = {'ID': os_id, 'VERSION_ID': version, 'NAME': 'extra'}
    runtime.machine.return_value = machine
    gateway = load_module('gateway_compatibility', 'scripts/tunnel-agent.py')
    node = load_module('node_compatibility', 'scripts/node-agent.py')
    installed.platform = gateway.platform = node.platform = runtime
    assert gateway.host_platform() == installed.host_platform() == node.host_platform() == expected
    assert installed.add_engine_comparisons({'nodes': []})['local_platform'] == expected
    assert installed.gateway_checks({'host_platform': expected}) == {'host_platform': expected}
    runtime.freedesktop_os_release.side_effect = OSError()
    assert gateway.host_platform()['os'] == installed.host_platform()['os'] == 'other'


@pytest.mark.parametrize('host', [
    None, [], {}, dict(HOST, name='other'), dict(HOST, arch=['amd64']), dict(HOST, os='ubuntu\n'),
    dict(HOST, release='26.04<script>'), dict(HOST, release='٢٦.٠٤'), dict(HOST, release=26),
])
def test_corrupt_platform_dropped_without_rejecting_agent(installed, host):
    checks = dict(host_platform=host, engine_platform='ubuntu22', forwarding=True)
    assert installed.gateway_checks(checks) == {'forwarding': True}
    assert installed.node_report({'checks': checks})[1] == {'forwarding': True, 'engine_platform': 'unsupported'}


@pytest.mark.parametrize('host, code, available', [
    (dict(HOST, release='22.04'), 'ubuntu22', True),
    (dict(HOST, release='24.04'), 'ubuntu24', True),
    (HOST, 'ubuntu26', False),
    (HOST, 'ubuntu22', False),
    (dict(HOST, arch='arm64', release='24.04'), 'ubuntu24', False),
    (dict(HOST, os='other'), 'unsupported', False),
])
def test_node_target_separate_from_engine_eligibility(hub, host, code, available):
    node = enroll(hub, 'node')
    hub.running_ocserv_engine = Mock(return_value=BASE)
    report(hub, node, OTHER, host_platform=host, engine_platform=code)
    row, = call(hub, 'nodes')['nodes']
    assert row['status'] == 'ready' and row['host_platform'] == host
    assert row['engine_sync']['available'] is available
    if available or code == 'ubuntu26':
        assert row['engine_platform'] == code
    if not available:
        with pytest.raises(ValueError, match='node_setup_wait'):
            call(hub, 'node_align_engine', id=node['id'])
    registry = hub.load_nodes()
    registry['nodes'][node['id']]['last_seen'] -= hub.NODE_HEARTBEAT_MAX_AGE + 1
    hub.save_nodes(registry)
    stale, = call(hub, 'nodes')['nodes']
    assert stale['host_platform'] is stale['engine_platform'] is None


def test_switch_to_unsupported_architecture_stops_queued_change(hub):
    node = enroll(hub, 'node')
    hub.running_ocserv_engine = Mock(return_value=BASE)
    report(hub, node, OTHER, host_platform=dict(HOST, release='24.04'), engine_platform='ubuntu24')
    assert call(hub, 'node_align_engine', id=node['id'])['phase'] == 'queued'
    state = hub.load_nodes()['nodes'][node['id']]
    answer = call(hub, 'sync_node', key=node['key'], revision=state['revision'], version=state['version'],
                  checks=dict(admission=True, engine=OTHER, host_platform=dict(HOST, arch='arm64'),
                              engine_platform='ubuntu24'), vpn_ready=True, certificate_expires=int(time.time()) + 3600)
    assert 'engine_job' not in answer
    row, = call(hub, 'nodes')['nodes']
    assert row['engine_platform'] == 'unsupported' and not row['engine_sync']['available']


def test_platform_update_does_not_invalidate_tunnel_policy(hub):
    before = policy(hub)
    registry = hub.load_tunnels()
    gateway = registry['gateways'][ONE]
    gateway.update(diagnostic_checks={'host_platform': HOST}, diagnostic_at=int(time.time()))
    hub.save_tunnels(registry)
    current = policy(hub)
    assert current['revision'] == before['revision']
    assert next(g for g in current['gateways'] if g['id'] == ONE)['host_platform'] == HOST
    gateway['diagnostic_at'] -= hub.NODE_HEARTBEAT_MAX_AGE + 1
    hub.save_tunnels(registry)
    assert all('host_platform' not in g for g in policy(hub)['gateways'])


def test_gateway_omits_optional_label_when_body_would_exceed_4k():
    gateway = load_module('gateway_payload', 'scripts/tunnel-agent.py')
    gateway.host_platform = lambda: HOST
    gateway.read_json = lambda path: {}
    gateway.command = gateway.interface_to = Mock(side_effect=OSError())
    gateway.exists = lambda: True
    assert gateway.gateway_checks()['host_platform'] == HOST
    gateway.gateway_checks = lambda: dict(host_platform=HOST, forwarding=True)
    gateway.request_panel = Mock(return_value=b'{}')
    for size in (2, 4000):
        gateway.fetch({'key': 'offline'}, {'applied': 'a' * size})
        payload = gateway.request_panel.call_args.args[2]
        assert len(payload) <= 4096
        data = json.loads(payload)
        assert data['checks']['forwarding'] and data['applied'] == 'a' * size
        assert ('host_platform' in data['checks']) == (size == 2)
