"""Overlapping dashboard reads should not occupy both panel workers on a hung occtl."""
import fcntl
import sqlite3
import subprocess
from unittest.mock import Mock, call

import pytest

from test_restore_integration import load_module


@pytest.fixture
def traffic(tmp_path):
    module = load_module('traffic48live', 'helper/panel-traffic')
    module.DB = tmp_path / 'traffic.db'
    module.CONFIG = tmp_path / 'ocserv.conf'
    module.CONFIG.write_text(f'disconnect-script = {module.HOOK}\n')
    module.LIVE_LOCK = tmp_path / 'live.lock'
    module.cpu_report = module.memory_report = lambda: None
    with sqlite3.connect(module.DB) as db:
        module.ensure_tables(db)
        db.execute("INSERT INTO usage VALUES ('alice', 1, 2)")
    module.live_sessions = Mock(return_value=[
        {'Username': 'alice', 'ID': 52, 'State': 'connected', 'RX': 30, 'TX': 40},
    ])
    return module


def test_slow_dashboard_read_keeps_completed_bytes_and_releases_lock(traffic):
    traffic.live_sessions.side_effect = subprocess.TimeoutExpired('occtl', 0.8)
    sample = traffic.usage_report(dashboard=True)
    assert not sample['available']
    assert sample['users']['alice']['download'] == 2
    assert 'live_counters' not in sample['users']['alice']
    traffic.live_sessions.side_effect = None
    recovered = traffic.usage_report(dashboard=True)
    assert recovered['available'] and recovered['users']['alice']['download'] == 42
    assert traffic.live_sessions.call_args_list == [call(timeout=0.8), call(timeout=0.8)]


def test_busy_dashboard_does_not_skip_node_reports_or_disconnect_rechecks(traffic):
    with traffic.LIVE_LOCK.open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        assert not traffic.usage_report(dashboard=True)['available']
        traffic.live_sessions.assert_not_called()
        assert traffic.node_report()['sessions'] == 1
        assert traffic.disconnect_sessions({'bob': None}) == 0
    assert traffic.live_sessions.call_args_list == [call(), call()]
    assert traffic.usage_report(dashboard=True)['available']


def test_unwritable_lock_still_observes_dashboard_deadline(traffic, tmp_path):
    traffic.LIVE_LOCK = tmp_path / 'missing' / 'live.lock'
    assert traffic.usage_report(dashboard=True)['available']
    traffic.live_sessions.assert_called_once_with(timeout=0.8)
