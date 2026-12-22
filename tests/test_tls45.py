"""Public gateway verification under intermittent packet loss, with no external connections."""
import socket
import ssl
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock, patch

import pytest

from test_gateway_reload import NAME, OLD, hub_config, service_calls
from test_hub_health36 import verified

TIMEOUT = {'endpoint_tcp': True, 'endpoint_tls': False, 'endpoint_error': 'public_timeout'}


@pytest.mark.parametrize('verify_error,expected', [
    (10, 'public_expired'), (62, 'public_name'), (20, 'public_tls'), (None, 'public_timeout')
])
def test_retry_deadline_and_certificate_checks(hub_config, verify_error, expected):
    h, _ = hub_config
    ip = '8.8.8.8'
    now = [0.0]
    def advance(amount):
        now[0] += amount
    h['time'] = SimpleNamespace(monotonic=lambda: now[0], sleep=advance)
    first, second = MagicMock(), MagicMock()
    def dial(destination, timeout):
        assert destination == (ip, 443)
        advance(timeout)
        return first
    def connect(destination):
        assert destination == (ip, 443)
        second.setsockopt.assert_called_once_with(socket.IPPROTO_TCP, socket.TCP_MAXSEG, 1160)
        advance(second.settimeout.call_args.args[0])
    second.connect.side_effect = connect
    def handshake(raw, server_hostname):
        assert server_hostname == OLD
        if raw is first.__enter__.return_value:
            advance(raw.settimeout.call_args.args[0])
            raise TimeoutError
        assert raw is second
        advance(second.settimeout.call_args.args[0])
        if verify_error is None:
            raise TimeoutError
        rejected = ssl.SSLCertVerificationError('rejected')
        rejected.verify_code = verify_error
        raise rejected
    with patch.object(socket, 'create_connection', side_effect=dial) as default, \
         patch.object(socket, 'socket') as factory, patch.object(ssl, 'create_default_context') as ctx:
        factory.return_value.__enter__.return_value = second
        ctx.return_value.wrap_socket.side_effect = handshake
        assert h['gateway_tls_check'](OLD, 443, ip) == dict(TIMEOUT, endpoint_dns=True, endpoint_error=expected)
        assert default.call_count == factory.call_count == 1
        factory.assert_called_with(socket.AF_INET, socket.SOCK_STREAM)
        assert ctx.call_count == 1 and ctx.return_value.wrap_socket.call_count == 2
        assert now[0] == pytest.approx(12)
        first.__exit__.assert_called_once()
        factory.return_value.__exit__.assert_called_once()


def test_restricted_socket_option_still_needs_verified_handshake(hub_config):
    h, _ = hub_config
    with patch.object(socket, 'create_connection'), patch.object(socket, 'socket') as reduced, \
            patch.object(ssl, 'create_default_context') as ctx, patch.object(h['time'], 'sleep'):
        raw = reduced.return_value.__enter__.return_value
        raw.setsockopt.side_effect = OSError('unsupported option')
        wrap = ctx.return_value.wrap_socket
        wrap.side_effect = [TimeoutError(), wrap.return_value]
        assert h['gateway_tls_check'](OLD, 443, '8.8.8.8')['endpoint_tls']
        raw.connect.assert_called_once_with(('8.8.8.8', 443))
        wrap.assert_called_with(raw, server_hostname=OLD)


def test_consistent_warning_and_automatic_recovery_without_configuration_changes(verified):
    h, hub, checks, _, call, _, sync = verified
    hub['gateway_banned'] = Mock(return_value=False)
    initial = {key: h[key].read_bytes() for key in ('META', 'CONFIG', 'NODES', 'PASSWD', 'HUB_CONFIG') if h[key].exists()}
    policy = call('tunnel_policy')
    checks.return_value = TIMEOUT
    for attempt in range(2):
        sync()
        rows = (call('tunnel_policy')['gateways'][0], call('tunnel_metrics')['gateways'][0],
                call('tunnel_status', gateway=OLD))
        assert not rows[0]['ready']
        assert rows[1]['wireguard'] is True
        assert all(row['error'] == 'public_timeout' for row in rows)
        assert all(row.get('probe_retry') is (True if not attempt else None) for row in rows)
    checks.return_value = {'endpoint_tls': True}
    sync()
    assert call('tunnel_policy') == policy
    assert call('tunnel_status', gateway=OLD)['phase'] == 'complete'
    assert all(h[key].read_bytes() == value for key, value in initial.items())
    assert not service_calls(hub)


def test_public_success_reopens_only_recovered_gateway_while_peer_stalls(verified):
    h, hub, checks, key, call, enroll, sync = verified
    enroll(NAME, '1.1.1.1', 'B')
    sync()
    hub['gateway_banned'] = Mock(return_value=False)
    checks.return_value = TIMEOUT
    sync()
    assert not any(row['ready'] for row in call('tunnel_policy')['gateways'])
    slow = threading.Event()
    release = threading.Event()
    def check(host, port, **kwargs):
        if host == OLD:
            slow.set()
            assert release.wait(5)
            return TIMEOUT
        assert slow.wait(5)
        return {'endpoint_tls': True}
    checks.side_effect = check
    with ThreadPoolExecutor(max_workers=1) as pool:
        running = pool.submit(sync)
        try:
            assert slow.wait(3)
            deadline = time.monotonic() + 3
            while time.monotonic() < deadline:
                ready = [row['domain'] for row in call('tunnel_policy')['gateways'] if row['ready']]
                if ready:
                    break
                time.sleep(0.01)
            assert ready == [NAME] and not running.done()
        finally:
            release.set()
        result = running.result(3)
    assert result[OLD]['error'] == 'public_timeout' and not result[NAME]['error']


def test_recovery_does_not_clear_new_wireguard_failure(verified):
    h, hub, checks, key, call, _, sync = verified
    hub['gateway_banned'] = Mock(return_value=False)
    checks.return_value = TIMEOUT
    sync()
    def disconnect(*args, **kwargs):
        call('tunnel_sync', key=key, wireguard_key='A'*43+'=', forwarding_ready=False)
        return {'endpoint_tls': True}
    checks.side_effect = disconnect
    assert sync()[OLD]['error'] == 'wireguard'
    assert not call('tunnel_policy')['gateways'][0]['ready']
