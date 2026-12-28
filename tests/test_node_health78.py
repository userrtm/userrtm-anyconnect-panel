"""Expired node requests and independent account synchronization incidents."""

import json
import time
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest

from test_health_dispatch53 import batches, enable, installed, monitor, report, tick
from test_node_management74 import FIRST, SECOND, provision
from test_update_safety import CANDIDATE


def change_request(action, deadline):
    return dict(id='f' * 24, action=action, host='replacement.example.test',
                ip='192.0.2.9', expires_at=deadline)


@pytest.mark.parametrize('which', [FIRST, SECOND])
@pytest.mark.parametrize('action', ['address', 'replace'])
def test_enabled_failover_waits_until_expiration_then_requires_three_votes(monitor, which, action):
    h = monitor
    h.load_tunnels = lambda: {'gateways': {}, 'legacy': ''}
    reg = provision(h)
    h.set_node_failover(reg, dict(op='node_failover', enabled=True), h.now)
    change = change_request(action, h.now + 120)
    reg['nodes'][which]['change'] = change

    def heartbeat(delta):
        reg['nodes'][SECOND]['last_seen'] = h.now + delta
        h.check_node_failover(reg, SECOND, h.now + delta)

    for delta in (75, 90, 105, 119):
        heartbeat(delta)
    assert 'votes' not in reg['auto_failover']
    heartbeat(120)
    heartbeat(135)
    assert reg['active'] == FIRST
    heartbeat(150)
    assert reg['active'] == SECOND and reg['standby'] == FIRST
    assert 'auto_failover' not in reg
    assert h.node_setup_view(reg['nodes'][which], h.now + 150)['status'] == 'expired'
    assert reg['nodes'][which]['host'] != change['host']


@pytest.mark.parametrize('action', ['address', 'replace'])
def test_expired_request_never_applied_and_no_longer_blocks_updates(monitor, action):
    h = monitor
    h.load_tunnels = lambda: {'gateways': {}, 'legacy': ''}
    reg = provision(h)
    node = reg['nodes'][SECOND]
    node['change'] = change_request(action, h.now + 1)
    node['version'] = CANDIDATE
    h.save_nodes(reg)
    request = dict(op='queue_node_update', id=SECOND, version='9.9.9')
    assert not h.engine_node_ready(node, node['revision'], h.now)
    assert not h.failover_eligible(reg, h.now)
    with pytest.raises(ValueError, match='node_setup_busy'):
        h.locked_action(request)
    h.now += 1
    assert h.engine_node_ready(node, node['revision'], h.now)
    assert h.failover_eligible(reg, h.now)
    assert h.locked_action(request)['phase'] == 'queued'
    with pytest.raises(ValueError, match='node_setup_wait'):
        h.locked_action(dict(op='node_setup', id=SECOND, action='apply', change_id=node['change']['id']))
    assert h.load_nodes()['nodes'][SECOND]['host'] == node['host']


def test_grant_mismatch_alert_only_for_affected_node_survives_outage(monitor):
    h = monitor
    reg = provision(h)
    # This account belongs only to the second node. Both still report the old snapshot.
    h.META.write_text(json.dumps({'users': {'alice': {'nodes': [SECOND]}}}))
    h.PASSWD.write_text('alice:*:syntheticpasswordhash\n')
    assert h.node_accounts(FIRST)[1] != h.node_accounts(SECOND)[1]
    enable(h)
    second = reg['nodes'][SECOND]

    def beat():
        for node in reg['nodes'].values():
            node['last_seen'] = h.now
        h.save_nodes(reg)
        return tick(h, None)

    assert beat()['alerts'] == []
    result = beat()
    assert result['alerts'] == [dict(kind='node_sync', domain=second['host'], since=h.now)]
    assert batches(h) == [['open']]
    events = h.send_health_alerts.call_args.args[1]
    assert events[0]['reason'] == 'node_syncing'
    with patch.object(h, 'time', time):
        assert 'Güncel müşteri listesi' in h._health_message(events)
    assert 'alice' not in str(events) and 'syntheticpasswordhash' not in str(events)
    second['vpn_ready'] = False
    beat()
    assert {item['kind'] for item in beat()['alerts']} == {'node', 'node_sync'}
    second['vpn_ready'] = True
    second['revision'] = h.node_accounts(SECOND)[1]
    assert len(beat()['alerts']) == 2
    assert not beat()['alerts']
    assert batches(h) == [['open'], ['open'], ['resolved', 'resolved']]


def test_standalone_monitor_ignores_maintenance_and_unknown_revision(monitor):
    h = monitor
    reg = provision(h)
    reg['nodes'][FIRST]['maintenance'] = True
    h.read_tunnel_hub = lambda: None
    h.node_revisions = Mock(wraps=h.node_revisions)

    def beat():
        h.now += 300
        for node in reg['nodes'].values():
            node.update(last_seen=h.now, revision='')
        h.save_nodes(reg)
        h.record_standalone_node_health()
        return report(h)['alerts']

    assert not beat()
    with patch.object(h, 'node_revisions', side_effect=OSError('unreadable')):
        assert not beat()
    assert not beat()
    assert beat() == [dict(kind='node_sync', domain='two.example.test', since=h.now)]
    assert h.node_revisions.call_count == 3
    reg['nodes'][SECOND]['maintenance'] = True
    assert not beat()
    h.send_health_alerts.assert_not_called()


def test_rollback_returns_server_start_for_excluding_stale_status(monitor):
    h = monitor
    h.run = Mock(return_value=SimpleNamespace(returncode=0))
    reply = h.locked_action({'op': 'rollback_snapshot', 'snapshot_id': '123456789012'})
    assert reply == dict(started=True, started_at=h.now)
    assert h.run.call_count == 1
