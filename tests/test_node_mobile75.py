"""Fresh mobile profiles and hot certificate rotation on synthetic standalone nodes."""
import hashlib
from pathlib import Path
import re
import socket
import ssl
import subprocess
import threading
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from test_gateway_reload import NAME, ROOT, certificate
from test_restore_integration import load_module


@pytest.fixture
def agent(tmp_path):
    module = load_module('standalone_mobile', 'scripts/node-agent.py')
    module.OCSERV = tmp_path / 'ocserv.conf'
    module.TRAFFIC = str(ROOT / 'helper/panel-traffic')
    module.prepare_runtime = Mock()
    module.command = Mock(return_value=SimpleNamespace(returncode=0, stdout='udp'))
    module.OCSERV.write_text(module.initial_certificate_config('/old-chain.pem', '/old-key.pem', 443))
    return module


def settings(content):
    result = {}
    for key, value in re.findall(r'(?m)^([a-z-]+) = (.+)$', content):
        result.setdefault(key, []).append(value)
    return result


def test_new_node_mobile_policy_matches_main_template_and_keeps_custom_ports(agent):
    script = (ROOT / 'scripts/install-core.sh').read_text()
    hub = settings(script.split('cat > /etc/ocserv/ocserv.conf <<CONF\n')[1].split('\nCONF\n')[0])
    node = settings(agent.initial_certificate_config('/chain.pem', '/key.pem', 9443))
    for key in ('keepalive', 'dpd', 'mobile-dpd', 'switch-to-tcp-timeout', 'idle-timeout',
                'mobile-idle-timeout', 'session-timeout', 'cookie-timeout', 'deny-roaming',
                'persistent-cookies', 'try-mtu-discovery', 'mtu', 'compression', 'route',
                'dns', 'tunnel-all-dns', 'max-same-clients'):
        assert hub[key] == node[key]
    assert node['tcp-port'] == node['udp-port'] == ['9443']
    assert node['auth'] == [f'"plain[passwd={agent.PASSWD}]"']
    assert node['config-per-user'] == [str(agent.LIMITS) + '/']


def test_legacy_config_does_not_trigger_sync_reload_for_new_explicit_defaults(agent):
    agent.CONFIG = agent.OCSERV.with_suffix('.json')
    before = agent.OCSERV.read_text().replace('compression = false\n', '').replace('try-mtu-discovery = false\n', '')
    before = before.replace('1320', '1290').replace('1.1.1.1', '9.9.9.9')
    agent.OCSERV.write_text(before)
    agent.repair_transport(if_needed=True)
    agent.command.assert_not_called()
    assert agent.OCSERV.read_text() == before


def leaf(path):
    return hashlib.sha256(ssl.PEM_cert_to_DER_cert(path.read_text())).hexdigest()


def service_changes(agent):
    return [call.args for call in agent.command.call_args_list
            if call.args[0] == 'systemctl' and call.args[1] not in ('is-active', 'show')]


HUP = ('systemctl', 'kill', '--kill-who=main', '--signal=HUP', 'ocserv.service')


def test_regular_node_renewal_only_reloads_main_process_and_passes_exact_leaf(agent, tmp_path):
    pair = certificate(tmp_path / 'issued', NAME)
    agent.local_health = Mock(return_value={'vpn_ready': True})
    config = {'host': NAME, 'port': 443}
    agent.certificate(config, pair)
    assert service_changes(agent) == [HUP]
    assert config == {'host': NAME, 'port': 443}
    agent.local_health.assert_called_once_with({**config, '_expected_leaf': leaf(pair[0])})


def test_certificate_failure_restores_profile_and_never_restarts_workers(agent, tmp_path):
    pair = certificate(tmp_path / 'issued', NAME)
    before = agent.OCSERV.read_bytes()
    agent.local_health = Mock(return_value={'vpn_ready': False})
    agent.time = SimpleNamespace(monotonic=Mock(side_effect=[0, 13]))
    with pytest.raises(RuntimeError, match='served certificate'):
        agent.certificate({'host': NAME, 'port': 443}, pair)
    assert service_changes(agent) == [HUP, HUP]
    assert agent.OCSERV.read_bytes() == before


@pytest.mark.parametrize('status,state', [(1, 'unknown'), (3, 'activating'), (3, 'deactivating')])
def test_uncertain_service_state_blocks_certificate_write(agent, tmp_path, status, state):
    pair = certificate(tmp_path / 'issued', NAME)
    before = agent.OCSERV.read_bytes()
    agent.command.return_value = SimpleNamespace(returncode=status, stdout=state)
    with pytest.raises(RuntimeError, match='state'):
        agent.certificate({'host': NAME, 'port': 443}, pair)
    assert not service_changes(agent)
    assert agent.OCSERV.read_bytes() == before


def test_initial_issuance_starts_a_stopped_service_without_restart(agent, tmp_path):
    pair = certificate(tmp_path / 'issued', NAME)
    agent.OCSERV.write_text('auth = "pam"\n')
    agent.command.side_effect = lambda *a, **_: SimpleNamespace(returncode=3 if a[1] == 'is-active' else 0,
                                                                stdout='disabled' if 'UnitFileState' in a else 'inactive')
    agent.local_health = Mock(return_value={'vpn_ready': True})
    agent.certificate({'host': NAME, 'port': 443}, pair)
    assert service_changes(agent) == [('systemctl', 'enable', 'ocserv.service'),
                                      ('systemctl', 'start', 'ocserv.service')]


@pytest.mark.parametrize('case', ['ok', 'stale', 'cn-only'])
def test_local_rotation_checks_served_leaf_and_dns_san_over_real_loopback_tls(agent, tmp_path, case):
    cert, key = certificate(tmp_path / 'issued', NAME)
    if case == 'cn-only':
        subprocess.run(['openssl', 'req', '-x509', '-key', str(key), '-days', '1',
                        '-subj', f'/CN={NAME}', '-out', str(cert)], check=True, capture_output=True)
    expected = certificate(tmp_path / 'other', NAME)[0] if case == 'stale' else cert
    server = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    server.load_cert_chain(cert, key)
    agent.ssl = SimpleNamespace(create_default_context=lambda: ssl.create_default_context(cafile=str(cert)),
                                cert_time_to_seconds=ssl.cert_time_to_seconds)
    agent.connectivity_tools = lambda: {'mtu_diagnostics': lambda text: {}}
    agent.Path = lambda value: SimpleNamespace(read_text=lambda: '1') if value == '/proc/sys/net/ipv4/ip_forward' else Path(value)
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        sock.listen()
        sock.settimeout(4)
        def healthy_listeners(*args, **kwargs):
            output = ''
            if args[0] == 'systemctl':
                output = 'ActiveState=active\nMainPID=223\n'
            elif args[0] == 'ss':
                state = 'LISTEN' if 't' in args[1] else 'UNCONN'
                output = f'{state} 0 0 *:{sock.getsockname()[1]} *:* users:(("ocserv",pid=223,fd=8))'
            return SimpleNamespace(returncode=0, stdout=output)
        agent.command.side_effect = healthy_listeners
        def handle():
            with sock.accept()[0] as raw:
                try:
                    with server.wrap_socket(raw, server_side=True):
                        pass
                except ssl.SSLError:
                    if case != 'cn-only':
                        raise
        thread = threading.Thread(target=handle)
        thread.start()
        try:
            result = agent.local_health({'host': NAME, 'port': sock.getsockname()[1],
                                         '_expected_leaf': leaf(expected)})
        finally:
            thread.join(5)
    assert not thread.is_alive()
    assert result['vpn_ready'] == (case == 'ok')
    assert (result['certificate_expires'] > 0) == (case == 'ok')
    if case == 'stale':
        assert result['setup']['fingerprint'] == leaf(cert) != leaf(expected)
