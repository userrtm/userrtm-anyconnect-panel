"""Reproduce the early version rejection from the standalone command."""
import os
import runpy
import socket
import ssl
import sys
from unittest.mock import Mock, patch

import pytest

from test_gateway_reload import OLD, hub_config, load
from test_hub_health36 import verified


@pytest.mark.parametrize('old_hub,omit_option', [(True, False), (False, True), (True, True), (False, False)])
def test_cli_runs_with_mixed_helpers_and_missing_socket_symbol(verified, tmp_path, monkeypatch, capsys,
                                                              old_hub, omit_option):
    h, hub, *_ = verified
    runner = load('scripts/gateway-recovery.py', 'main')
    runner['VERSION'] = tmp_path / 'VERSION'
    runner['VERSION'].write_text('1.8.46\n')
    h.pop('gateway_probe_socket', None)
    if old_hub:
        hub.pop('local_tls_status', None)
    else:
        hub['local_tls_status'] = Mock(return_value='ok')
    if omit_option:
        monkeypatch.delattr(socket, 'TCP_MAXSEG', raising=False)
    runner['local_tls_status'] = Mock(return_value='ok')
    runner['command'] = Mock(side_effect=AssertionError('unexpected network write'))
    runner['active_trial'] = Mock(return_value=False)
    hub['gateway_banned'] = Mock(return_value=False)
    runner['attempt'] = Mock(return_value='OK')
    monkeypatch.setattr(sys, 'argv', ['recovery', OLD, 'trial'])
    monkeypatch.setattr(os, 'geteuid', lambda: 0)
    monkeypatch.setattr(runpy, 'run_path', Mock(side_effect=[h, hub]))
    old_path = os.environ.get('PATH', '')
    with patch.dict(os.environ, PATH=old_path):
        runner['main']()
    out = capsys.readouterr().out
    assert 'Panel 1.8.46' in out and 'NORMAL_OK' in out
    assert 'TLS kontrolü ' + ('araç' if old_hub else 'panel') in out
    assert 'MSS ' + ('sistem' if omit_option else 'Python') in out
    assert runner['local_tls_status'].call_count == int(old_hub)
    runner['attempt'].assert_called_once_with(h, OLD, '8.8.8.8', False)


@pytest.mark.parametrize('result, expected', [
    (1148, 'OK'), (1400, 'MSS_UNAVAILABLE'), (0, 'MSS_UNAVAILABLE'), (OSError(), 'MSS_UNAVAILABLE')
])
def test_linux_option_without_python_symbol(monkeypatch, result, expected):
    mod = load('scripts/gateway-recovery.py', 'attempt')
    monkeypatch.delattr(socket, 'TCP_MAXSEG', raising=False)
    monkeypatch.setattr(sys, 'platform', 'linux')
    with patch.object(socket, 'socket') as factory, patch.object(ssl, 'create_default_context') as ctx:
        client = factory.return_value.__enter__.return_value
        if isinstance(result, OSError):
            client.setsockopt.side_effect = result
        else:
            client.getsockopt.return_value = result
        assert mod['attempt']({}, OLD, '8.8.8.8', True) == expected
        client.setsockopt.assert_called_once_with(socket.IPPROTO_TCP, 2, 1160)
        if expected == 'OK':
            ctx.return_value.wrap_socket.assert_called_once_with(client, server_hostname=OLD)
        else:
            ctx.return_value.wrap_socket.assert_not_called()
