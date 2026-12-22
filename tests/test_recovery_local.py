"""Verify the recovery script can diagnose the local listener without hub extensions."""
import socket
import ssl
import subprocess
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

import pytest

from test_gateway_reload import OLD, certificate, hub_config, load


@pytest.fixture
def recovery(tmp_path):
    module = load('scripts/gateway-recovery.py', 'local_tls_status')
    module['LE'] = tmp_path
    return module


@pytest.mark.parametrize('case', ['ok', 'untrusted', 'wrong_name', 'different_leaf'])
def test_standalone_local_tls_identity(recovery, hub_config, tmp_path, monkeypatch, case):
    helper, hub = hub_config
    domain = 'different.example.test' if case == 'wrong_name' else OLD
    cert, key = certificate(tmp_path / 'listener', OLD)
    expected, _ = certificate(hub['lineage'](domain), domain)
    if case != 'different_leaf':
        expected.write_bytes(cert.read_bytes())
    trust = certificate(tmp_path / 'other', 'other.example.test')[0] if case == 'untrusted' else cert
    monkeypatch.setenv('SSL_CERT_FILE', str(trust))
    server = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    server.load_cert_chain(cert, key)
    server.num_tickets = 0
    names = []
    server.set_servername_callback(lambda sock, name, ctx: names.append(name))
    original = socket.create_connection

    def serve():
        raw, _ = listener.accept()
        with raw:
            raw.settimeout(3)
            try:
                with server.wrap_socket(raw, server_side=True):
                    return True
            except (ssl.SSLError, ConnectionResetError):
                return False

    def dial(address, timeout):
        assert address == ('10.78.0.1', 443)
        return original(listener.getsockname(), timeout)

    with socket.socket() as listener, ThreadPoolExecutor(max_workers=1) as pool:
        listener.bind(('127.0.0.1', 0))
        listener.listen()
        listener.settimeout(3)
        pending = pool.submit(serve)
        with patch.object(socket, 'create_connection', side_effect=dial) as calls, \
                patch.object(subprocess, 'run', side_effect=AssertionError('unexpected service action')):
            result = recovery['local_tls_status'](helper, domain, 443)
        assert result == ('ok' if case == 'ok' else 'cert')
        assert calls.call_count == 1
        assert pending.result() == (case in ('ok', 'different_leaf'))
        assert names == [domain]


def test_missing_certificate_does_not_dial_or_modify_services(recovery, hub_config):
    helper, _ = hub_config
    with patch.object(socket, 'create_connection') as dial, patch.object(subprocess, 'run') as command:
        assert recovery['local_tls_status'](helper, OLD, 443) is None
    dial.assert_not_called()
    command.assert_not_called()


@pytest.mark.parametrize('connect_error,handshake_error,expected', [
    (ConnectionRefusedError(), None, 'tcp'),
    (TimeoutError(), None, 'tcp_timeout'),
    (None, TimeoutError(), 'tls_timeout'),
    (None, ssl.SSLError('bad handshake'), 'tls'),
    (None, ssl.SSLCertVerificationError('bad chain'), 'cert'),
])
def test_standalone_local_tls_failures(recovery, hub_config, connect_error, handshake_error, expected):
    helper, hub = hub_config
    certificate(hub['lineage'](OLD), OLD)
    with patch.object(socket, 'create_connection', side_effect=connect_error), \
            patch.object(ssl, 'create_default_context') as context, patch.object(subprocess, 'run') as command:
        context.return_value.wrap_socket.side_effect = handshake_error
        assert recovery['local_tls_status'](helper, OLD, 443) == expected
    command.assert_not_called()
