"""Read-only exit version diagnostics and explicit ocserv close reasons."""
import subprocess
import time
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from test_restore_integration import installed


@pytest.mark.parametrize('stdout,stderr,code,expected', [
    ('OpenConnect VPN Server 1.2.4\nCompiled with GnuTLS 3.8.0', '', 0, '1.2.4'),
    ('', 'ocserv 1.5.0-1\n', 0, '1.5.0'),
    ('GnuTLS 3.8.0\n', '', 0, None),
    ('ocserv 1.5.0\n', '', 1, None),
    ('ocserv 1.2.3.4', '', 0, None),
    ('ocserv 1.5.0<script>', '', 0, None),
])
def test_version_read_only_and_bounded(installed, stdout, stderr, code, expected):
    h = installed
    h.run = Mock(return_value=SimpleNamespace(stdout=stdout, stderr=stderr, returncode=code))
    assert h.installed_ocserv_version() == expected
    h.run.assert_called_once_with(['ocserv', '--version'], timeout=1)


@pytest.mark.parametrize('exc', [FileNotFoundError(), subprocess.TimeoutExpired('ocserv', 1)])
def test_missing_version_optional(installed, exc):
    h = installed
    h.run = Mock(side_effect=exc)
    assert h.installed_ocserv_version() is None


@pytest.mark.parametrize('target,exit_id,expected', [
    ('local', None, '1.5.0'),
    ('tunnel:example.test', 'local', '1.5.0'),
    ('tunnel:example.test', 'remote', None),
    ('primary', None, None),
])
def test_version_belongs_to_selected_exit(installed, target, exit_id, expected):
    h = installed
    h.diagnostic_targets = lambda: {target: {'host': 'example.test', 'port': 443}}
    h.load_tunnels = lambda: {'gateways': {'example.test': {'applied': {'target': exit_id}}}}
    h.load_nodes = lambda: {'nodes': {}}
    h.public_endpoint_checks = lambda *a: {}
    h.vpn_service_checks = lambda: {}
    h.check_whatsapp_media = lambda *a: {}
    h.gateway_session_diagnostics = lambda *a: {}
    h.recent_capacity_events = lambda: {}
    h.check_connectivity = lambda *a: {}
    h.ufw_udp_status = lambda *a: None
    h.installed_ocserv_version = Mock(return_value='1.5.0')
    h.run = Mock(return_value=SimpleNamespace(returncode=0, stdout='', stderr=''))
    report = h.action({'op': 'diagnostics', 'target': target})
    assert report.get('ocserv_version') == expected
    assert h.installed_ocserv_version.call_count == int(expected is not None)


def test_temporary_disconnect_is_not_manual_or_generic(installed):
    h = installed
    now = int(time.time())
    h.customer_edit_meta = lambda req: {'users': {'alice': {'created_at': now - 3600}}}
    h.local_closes = lambda *a: [(now - 3, 10, '12', '14')]
    prefix = 'main[vhost:example.test: alice]:192.0.2.3:43104 user disconnected '
    journal = [(10**6 * (now - n), prefix + f'(reason: {reason}, rx: 12, tx: 14)')
               for n, reason in [(3, 'anyconnect client disconnected'), (10, 'user disconnected'),
                                 (20, 'unspecified error'), (30, 'unknown (5)'), (40, 'DPD timeout')]]
    journal.extend([(10**6 * now, journal[0][1].replace('alice', 'bob')),
                    (10**6 * now, 'worker[alice]: received BYE packet; exiting')])
    h._ocserv_events = lambda *a: journal
    report = h.action({'op': 'customer_disconnects', 'username': 'alice', 'expected_profile': 'a' * 43})
    assert [event['reason'] for event in report['events']] == [
        'reconnect', 'user', 'error', 'unknown', 'network']
    assert report['events'][0]['duration'] == 10
    assert all(set(event) == {'at', 'duration', 'reason'} for event in report['events'])
