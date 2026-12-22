"""Check real local admission decisions and traffic ledger contention in isolation."""
import fcntl
import os
import sqlite3
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest

from test_restore_integration import load_module
from test_tunnel_policy import IP, ONE, TWO, assign, customer, hub, installed


@pytest.mark.parametrize('operation', ['nodes', 'profile', 'customer_profile', 'pam-account', 'pam-password'])
def test_read_only_requests_share_the_admission_lock(hub, operation):
    reader = hub.load_meta

    def checked_read():
        with hub.CUSTOMER_LOCK.open('a') as lock:
            fcntl.flock(lock, fcntl.LOCK_SH | fcntl.LOCK_NB)
        with hub.CUSTOMER_LOCK.open('a') as lock, pytest.raises(BlockingIOError):
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return reader()

    hub.load_meta = Mock(side_effect=checked_read)
    if operation.startswith('pam-'):
        hub.verify_vpn_password = Mock(return_value=True)
        password = b'fixture' if operation == 'pam-password' else None
        assert hub.verify_web_auth('alice', password)
        assert hub.verify_vpn_password.call_count == int(password is not None)
    else:
        token = reader()['users']['alice']['profile_token']
        assert hub.locked_action({'op': operation, 'token': token})
    assert hub.load_meta.called


def test_simultaneous_pam_code_consumption_revalidates_under_writer_lock(hub):
    reader = hub.load_meta
    meta = reader()
    code = hub.issue_web_login_code(meta, meta['users']['alice'], hub.users_list()['alice']).encode()
    first_reads = threading.Barrier(2, timeout=5)
    state = threading.local()

    def simultaneous_read():
        snapshot = reader()
        if not getattr(state, 'read', False):
            state.read = True
            first_reads.wait()
        return snapshot

    hub.load_meta = simultaneous_read
    hub.verify_vpn_password = Mock(return_value=False)
    with ThreadPoolExecutor(max_workers=2) as pool:
        attempts = list(pool.map(lambda _: hub.verify_web_auth('alice', code), range(2)))
    assert sorted(attempts) == [False, True]
    assert not reader()['users']['alice']['web_login_codes']
    hub.verify_vpn_password.assert_not_called()


def test_standalone_hub_checks_every_connect_and_needs_no_release_lock(hub, tmp_path):
    assign(hub, ONE, 'alice')
    local = load_module('hub48', 'helper/panel-traffic')
    local.NODE_CONFIG = tmp_path / 'unused'
    local.NODE_REGISTRY = hub.NODES
    local.GRANTS = tmp_path / 'grants'
    local.runpy = SimpleNamespace(run_path=Mock(return_value=vars(hub)))
    event = {'REASON': 'connect', 'USERNAME': 'alice', 'ID': '51', 'IP_REAL': IP[ONE], 'VHOST': ONE}
    assert local.check_admission(event)
    assert not list(local.GRANTS.iterdir())
    with hub.CUSTOMER_LOCK.open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        assert local.check_admission(dict(event, REASON='disconnect'))
        local.runpy.run_path.assert_called_once_with(local.PANEL_HELPER)
    assert not local.check_admission(dict(event, IP_REAL=IP[TWO], VHOST=TWO))
    assert local.check_admission(event)
    assert local.runpy.run_path.call_count == 3


def test_busy_traffic_database_bounds_connect_wait_and_records_final_counters(tmp_path):
    local = load_module('traffic48', 'helper/panel-traffic')
    local.DB = tmp_path / 'traffic.db'
    with closing(sqlite3.connect(local.DB)) as writer, patch.dict(
            os.environ, clear=True, USERNAME='alice', ID='51', REASON='connect'):
        writer.execute('BEGIN IMMEDIATE')
        start = time.monotonic()
        # This is caught as a non-fatal telemetry error by the hook entry point.
        with pytest.raises(sqlite3.OperationalError, match='locked'):
            local.save_session()
        assert time.monotonic() - start < 1.5
        writer.rollback()
        os.environ.update(REASON='disconnect', STATS_BYTES_IN='203', STATS_BYTES_OUT='607', STATS_DURATION='90')
        local.sqlite3 = SimpleNamespace(connect=Mock(wraps=sqlite3.connect))
        local.save_session()
        local.sqlite3.connect.assert_called_once_with(local.DB, timeout=5)
        assert writer.execute('SELECT username, up, down FROM usage').fetchall() == [('alice', 203, 607)]
