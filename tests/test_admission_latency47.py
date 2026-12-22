"""Reconciliation shares one local sample only while holding the admission lock."""
import subprocess
import time
from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import Mock, call

import pytest

from test_restore_integration import load_module


NOW = 1_800_000_000
LOCAL = {'Username': 'alice', 'State': 'connected', 'ID': 51, 'raw_connected_at': NOW - 200}


@pytest.fixture
def inventory():
    helper = load_module('admission47', 'helper/ocserv-panel-helper')
    traffic = load_module('traffic47', 'helper/panel-traffic')
    registry = {
        'nodes': {'east': {'last_seen': NOW, 'revision': 'rev', 'usage_scoped': True}},
        'admission': {'epoch': '', 'slots': {'local': {'alice': {'51': {'at': NOW - 200, 'grant': 'a' * 32}}}}},
    }
    helper.time = traffic.time = SimpleNamespace(time=lambda: NOW, monotonic=time.monotonic)
    helper.load_nodes = lambda: registry
    helper.save_nodes = Mock()
    helper.node_accounts = lambda: ({'alice': ('fixture', None, 2)}, 'rev')
    helper.read_node_usage = lambda _: {
        'sampled_at': NOW, 'received_at': NOW, 'available': True, 'session_control': True, 'sample_time': 1,
        'users': {'alice': {'sessions': 1, 'session_keys': [f'44:{NOW - 400}']}},
    }
    helper.run = Mock(return_value=SimpleNamespace(stdout='active', returncode=0))
    helper.runpy = SimpleNamespace(run_path=Mock(return_value=vars(traffic)))
    traffic.live_sessions = Mock(return_value=[LOCAL])
    traffic.subprocess = SimpleNamespace(run=Mock(return_value=SimpleNamespace(returncode=0)))
    return helper, traffic, registry


def test_one_query_per_pass_and_no_cache_between_passes(inventory):
    helper, traffic, registry = inventory
    helper.enforce_shared_limits()
    traffic.live_sessions.assert_called_once_with(timeout=0.8)
    helper.runpy.run_path.assert_called_once_with(helper.TRAFFIC)
    assert '51' in registry['admission']['slots']['local']['alice']
    traffic.live_sessions.return_value = []
    helper.enforce_shared_limits()
    assert traffic.live_sessions.call_count == 2
    assert 'alice' not in registry['admission']['slots']['local']
    traffic.subprocess.run.assert_not_called()


@pytest.mark.parametrize('bad', ['occtl_timeout', 'status_timeout', 'partial', 'invalid'])
def test_unavailable_inventory_preserves_reservations_and_never_queues_disconnects(inventory, bad):
    helper, traffic, registry = inventory
    original = deepcopy(registry)
    if bad == 'invalid':
        traffic.live_sessions.return_value = {}
    elif bad == 'partial':
        traffic.live_sessions.return_value = [LOCAL, {'ID': 52}]
    else:
        traffic.live_sessions.side_effect = subprocess.TimeoutExpired('occtl', 0.8)
        if bad == 'status_timeout':
            helper.run.side_effect = subprocess.TimeoutExpired('systemctl', 0.4)
    helper.enforce_shared_limits()
    assert registry == original
    helper.save_nodes.assert_not_called()
    traffic.live_sessions.assert_called_once_with(timeout=0.8)
    if bad.endswith('timeout'):
        helper.run.assert_called_once_with(['systemctl', 'is-active', 'ocserv.service'], timeout=0.4)
    traffic.subprocess.run.assert_not_called()


@pytest.mark.parametrize('same_worker', [True, False])
def test_exact_worker_still_rechecked_before_disconnect(inventory, same_worker):
    helper, traffic, registry = inventory
    helper.node_accounts = lambda: ({'alice': ('fixture', None, 1)}, 'rev')
    current = LOCAL if same_worker else dict(LOCAL, raw_connected_at=NOW - 1)
    traffic.live_sessions.side_effect = [[LOCAL], [current]]
    helper.enforce_shared_limits()
    assert traffic.live_sessions.call_args_list == [call(timeout=0.8), call()]
    assert not registry['nodes']['east'].get('pending_disconnects')
    if same_worker:
        assert traffic.subprocess.run.call_args.args[0] == ['occtl', '--', 'disconnect', 'id', '51']
    else:
        traffic.subprocess.run.assert_not_called()
