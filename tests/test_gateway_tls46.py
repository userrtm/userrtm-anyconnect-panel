"""Reproduce the two TLS paths without contacting a production entry."""
import socket
import ssl
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import Mock, patch

import pytest

from test_gateway_reload import NAME, OLD, certificate, hub_config, service_calls
from test_hub_health36 import verified
from test_tls45 import TIMEOUT


def test_timeout_then_refusal_reports_latest_tcp_result(hub_config):
    h, _ = hub_config
    with patch.object(socket, 'create_connection') as first, patch.object(socket, 'socket') as second, \
            patch.object(ssl, 'create_default_context') as context, patch.object(h['time'], 'sleep'):
        ctx = context.return_value
        ctx.wrap_socket.side_effect = TimeoutError
        raw = second.return_value.__enter__.return_value
        raw.connect.side_effect = ConnectionRefusedError
        assert h['gateway_tls_check'](OLD, 443, '8.8.8.8') == {
            'endpoint_dns': True, 'endpoint_tcp': False, 'endpoint_tls': False}
        first.assert_called_once_with(('8.8.8.8', 443), timeout=2.0)
        raw.connect.assert_called_once_with(('8.8.8.8', 443))
        ctx.wrap_socket.assert_called_once_with(first.return_value.__enter__.return_value, server_hostname=OLD)
        ctx.set_alpn_protocols.assert_called_once_with(['http/1.1'])


def test_diagnostics_follow_published_name_and_exact_dns_only(verified):
    h, hub, checks, key, call, _, sync = verified
    state = h['load_tunnels']()['gateways'][OLD]
    checks.reset_mock()
    probe = h['gateway_endpoint_checks']
    answer = (socket.AF_INET, None, None, None, ('8.8.8.8', 80))
    with patch.object(socket, 'getaddrinfo', return_value=[answer]) as dns:
        assert not probe(NAME, state)['endpoint_dns']
        assert not probe(OLD, dict(state, removing=True))['endpoint_dns']
        assert not probe(OLD, dict(state, public_ip='127.0.0.1'))['endpoint_dns']
        dns.assert_not_called()
        dns.return_value = [answer, (socket.AF_INET6, None, None, None, ('::1', 80))]
        assert not probe(OLD, state)['endpoint_dns']
        dns.side_effect = socket.gaierror
        assert not probe(OLD, state)['endpoint_dns']
        checks.assert_not_called()
        dns.side_effect = None
        dns.return_value = [answer]
        assert probe(OLD, state)['endpoint_tls']
        checks.assert_called_once_with(OLD, 443, ipv4_only=True, verified_ipv4='8.8.8.8', measure=True)


def test_real_local_sni_does_not_clear_public_failure(verified, monkeypatch):
    h, hub, checks, key, call, _, sync = verified
    cert, private = certificate(hub['lineage'](OLD), OLD)
    server = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    server.load_cert_chain(cert, private)
    names = []
    server.set_servername_callback(lambda sock, name, ctx: names.append(name))
    monkeypatch.setenv('SSL_CERT_FILE', str(cert))
    checks.return_value = TIMEOUT
    hub['gateway_banned'] = Mock(return_value=False)
    dial = socket.create_connection
    with socket.socket() as listener, ThreadPoolExecutor(max_workers=1) as pool:
        listener.bind(('127.0.0.1', 0))
        listener.listen()
        listener.settimeout(4)

        def serve():
            for _ in range(2):
                with listener.accept()[0] as raw:
                    raw.settimeout(3)
                    with server.wrap_socket(raw, server_side=True):
                        pass

        def local(target, timeout):
            assert target == (hub['HUB'], 443)
            return dial(listener.getsockname(), timeout)

        ready = pool.submit(serve)
        with patch.object(socket, 'create_connection', side_effect=local):
            for attempt in range(2):
                state = sync()[OLD]
                assert state.get('probe_retry') is (True if attempt == 0 else None)
                rows = (state, call('tunnel_status', gateway=OLD),
                        call('tunnel_metrics')['gateways'][0], call('tunnel_policy')['gateways'][0])
                assert all(row['error'] == 'public_timeout' and row['tls_local'] == 'ok' for row in rows)
                assert not rows[-1]['ready'] and rows[-2]['wireguard']
        ready.result(4)
    assert names == [OLD, OLD]
    checks.return_value = {'endpoint_tls': True}
    assert 'tls_local' not in sync()[OLD]
    assert call('tunnel_policy')['gateways'][0]['ready']
    assert not service_calls(hub)


@pytest.mark.parametrize('failure, expected', [
    (ConnectionRefusedError, 'tcp'), (ssl.SSLCertVerificationError, 'cert'),
    (ssl.SSLError, 'tls'), (TimeoutError, 'tls_timeout'), (None, 'cert')
])
def test_local_status_never_reloads_or_publishes(verified, failure, expected):
    h, hub, checks, _, call, _, sync = verified
    certificate(hub['lineage'](OLD), OLD)
    hub['gateway_banned'] = Mock(return_value=False)
    checks.return_value = TIMEOUT
    with patch.object(socket, 'create_connection') as dial, patch.object(ssl, 'create_default_context') as ctx:
        if expected == 'tcp':
            dial.side_effect = failure
        else:
            ctx.return_value.wrap_socket.side_effect = failure
            ctx.return_value.wrap_socket.return_value.__enter__.return_value.getpeercert.return_value = b'other'
        assert sync()[OLD]['tls_local'] == expected
        dial.assert_called_once_with((hub['HUB'], 443), timeout=1.5)
        checks.return_value = {'endpoint_tcp': False}
        assert 'tls_local' not in sync()[OLD]
        assert dial.call_count == 1
    assert not call('tunnel_policy')['gateways'][0]['ready']
    assert not service_calls(hub)


def test_late_local_observation_cannot_override_new_epoch(verified):
    h, hub, checks, key, call, enroll, sync = verified
    checks.return_value = TIMEOUT
    hub['gateway_banned'] = Mock(return_value=False)
    enroll(NAME, '1.1.1.1', 'B')

    def disconnect(helper, name, port):
        assert name == OLD
        call('tunnel_sync', key=key, wireguard_key='A'*43+'=', forwarding_ready=False)
        return 'ok'

    hub['local_tls_status'] = Mock(side_effect=disconnect)
    state = sync()
    hub['local_tls_status'].assert_called_once()
    assert state[OLD]['error'] == 'wireguard'
    assert not state[NAME].get('applied')
    assert all('tls_local' not in item for item in state.values())


def test_certificate_check_shared_within_one_pass_and_invalidated_on_rotation(verified):
    h, hub, checks, _, call, _, sync = verified
    _, private = certificate(hub['lineage'](OLD), OLD)
    verify = hub['valid_cert'] = Mock(return_value=True)
    for count in (1, 2):
        assert not sync()[OLD]['error']
        assert verify.call_count == count

    def change_file(domain):
        private.replace(private.with_suffix('.old'))
        private.write_text('fixture')
        verify.side_effect = None
        verify.return_value = False
        return True

    checks.reset_mock()
    verify.side_effect = change_file
    assert sync()[OLD]['error'] == 'hub_cert'
    assert verify.call_count == 4
    assert not call('tunnel_policy')['gateways'][0]['ready']
    checks.assert_not_called()
    assert not service_calls(hub)
