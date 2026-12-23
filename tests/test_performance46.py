"""Use real isolated files and locks, with no external service manager or VPN."""
import fcntl
import subprocess
import threading
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from test_tunnel_policy import MAIN, ONE, assign, call, customer, hub, installed


@pytest.mark.parametrize('operation', ['customers', 'state'])
def test_snapshot_reuses_reads_only_within_one_request(hub, operation):
    h = hub
    assign(h, ONE, 'alice')
    h.save_nodes({'nodes': {}, 'active': 'local', 'standby': '', 'selection_saved': True})
    h.maintenance_state = h.service_status = h.service_logs = lambda: {}
    h.revoke_local_sessions = Mock(return_value=set())
    load_meta = h.load_meta
    meta = load_meta()
    meta['users']['gone'] = {'status': 'active', 'expires_at': 1}
    h.save_meta(meta)
    reads = ('load_meta', 'load_tunnels', 'get_settings', 'network_settings')
    for key in reads:
        setattr(h, key, Mock(wraps=getattr(h, key)))

    first = call(h, operation)
    assert [getattr(h, key).call_count for key in reads] == [1] * len(reads)
    assert first['settings']['primary_host'] == MAIN
    assert first['users'][0]['tunnel_domain'] == ONE
    assert first['users'][1]['status'] == 'expired'
    assert first['users'][1]['password_missing']
    h.revoke_local_sessions.assert_called_once_with({'gone'}, cursor=None, invalidate=['gone'], budget=1.2)

    saved = load_meta()
    assert saved['users']['gone']['status'] == 'expired'
    saved['users']['alice']['max_same_clients'] = 7
    h.save_meta(saved)
    h.VPN_DOMAIN.write_text('replacement.example.test')
    second = call(h, operation)
    assert [getattr(h, key).call_count for key in reads] == [2] * len(reads)
    assert second['settings']['primary_host'] == 'replacement.example.test'
    if operation == 'state':
        assert second['settings']['endpoints'][0]['host'] == 'replacement.example.test'
    assert second['users'][0]['max_same_clients'] == 7
    assert second['users'][1]['profile_token'] == first['users'][1]['profile_token']


def test_state_probes_overlap_only_after_releasing_customer_lock(installed):
    h = installed
    h.VPN_DOMAIN.write_text(MAIN)

    def check_lock():
        with h.CUSTOMER_LOCK.open('a') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)

    # Synchronize without timing assertions that depend on the CI machine's load.
    barrier = threading.Barrier(3, action=check_lock, timeout=5)

    def probe(result):
        barrier.wait()
        return result

    h.maintenance_state = lambda: probe({'firewall': True})
    h.service_status = lambda: probe({'active': 'active'})
    h.service_logs = lambda: probe({'logs': ['ok']})
    result = call(h, 'state')
    assert result['settings']['firewall']
    assert result['service']['active'] == 'active'
    assert result['logs'] == ['ok']


def test_service_status_uses_one_bounded_systemd_read(installed):
    h = installed
    h.run = Mock(return_value=SimpleNamespace(
        returncode=0, stdout='ActiveEnterTimestamp=Mon 10:00 UTC\nActiveState=inactive\n'))
    assert h.service_status() == {'active': 'inactive', 'since': 'Mon 10:00 UTC'}
    h.run.assert_called_once_with(
        ['systemctl', 'show', '-p', 'ActiveState', '-p', 'ActiveEnterTimestamp', 'ocserv.service'], timeout=5)
    h.run.return_value.returncode = 1
    assert h.service_status() == {'active': 'unknown', 'since': ''}
    h.run.side_effect = subprocess.TimeoutExpired('systemctl', 5)
    assert h.service_status() == {'active': 'unknown', 'since': ''}
