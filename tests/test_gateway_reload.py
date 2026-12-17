"""Domain activation is transactional. Only the main VPN process receives HUP."""
import json
import runpy
import socket
import ssl
import subprocess
import threading
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

ROOT = Path(__file__).resolve().parents[1]
NAME = 'new.example.test'
OLD = 'old.example.test'


def load(path, method):
    return runpy.run_path(str(ROOT / path))[method].__globals__


def certificate(directory, name):
    directory.mkdir(exist_ok=True)
    leaf, key = directory / 'fullchain.pem', directory / 'privkey.pem'
    subprocess.run(['openssl', 'req', '-x509', '-nodes', '-newkey', 'ec', '-pkeyopt', 'ec_paramgen_curve:prime256v1',
                    '-days', '1', '-subj', f'/CN={name}', '-addext', f'subjectAltName=DNS:{name},DNS:{OLD}',
                    '-keyout', str(key), '-out', str(leaf)], check=True, capture_output=True)
    return leaf, key


@pytest.fixture
def hub_config(tmp_path):
    helper = load('helper/ocserv-panel-helper', 'config_check')
    hub = load('scripts/tunnel-hub.py', 'reconcile_vhosts')
    helper.update(CONFIG=tmp_path / 'vpn.conf', CONFIG_LOCK=tmp_path / 'lock', CUSTOMER_LOCK=tmp_path / 'users.lock',
                  TUNNEL=tmp_path / 'tunnels.json', NODES=tmp_path / 'nodes.json', SECRET_KEY=tmp_path / 'key',
                  VPN_DOMAIN=tmp_path / 'vpn-domain', HUB_CONFIG=tmp_path / 'hub.json', PASSWD=tmp_path / 'passwd',
                  META=tmp_path / 'users.json')
    helper['SECRET_KEY'].write_text('test-only-key')
    helper['PASSWD'].write_text('fixture:*:$6$example$fixturePasswordHash\n')
    helper['META'].write_text(json.dumps({'users': {'fixture': {'max_same_clients': 10, 'profile_token': 'a' * 43}}}))
    helper['HUB_CONFIG'].write_text(json.dumps({'endpoint': 'exit.example.test:51821',
                                                'public_key': 'C' * 43 + '=', 'tcp_port': 443, 'udp_port': 443}))
    helper['VPN_DOMAIN'].write_text('exit.example.test')
    hub.update(LE=tmp_path, LOCK=tmp_path / 'hub.lock', RETRIES=tmp_path / 'retries.json',
               command=Mock(return_value=SimpleNamespace(returncode=0)), legacy_vhost_udp=lambda: True,
               reconcile_firewall=Mock(), reconcile_peers=Mock(), valid_cert=lambda _: True, dns_matches=lambda *_: True,
               wait_for_ingress=Mock())
    original = f'auth = "plain[passwd={helper["PASSWD"]}]"\ntcp-port = 443\nudp-port = 443\nmtu = 1320\n'
    original += 'server-cert = /default/cert.pem\nserver-key = /default/key.pem\n'
    helper['CONFIG'].write_text(hub['vhost_config'](original, {OLD}, copy_legacy_udp=True))
    helper['write_config_file'] = lambda path, data, *args: path.write_bytes(data)
    helper['config_check'] = Mock()
    return helper, hub


def service_calls(hub):
    return [c.args for c in hub['command'].call_args_list if c.args[0] == 'systemctl' and c.args[1] != 'is-active']


def test_gateway_hot_reload_and_noop_preserve_live_accounts(hub_config):
    helper, hub = hub_config
    before = helper['PASSWD'].read_bytes(), helper['META'].read_bytes()
    assert hub['reconcile_vhosts'](helper, {OLD, NAME})
    assert not hub['reconcile_vhosts'](helper, {OLD, NAME})
    hub['wait_for_ingress'].assert_any_call(hub['HUB'], 443, NAME, hub['lineage'](NAME) / 'fullchain.pem')
    hub['wait_for_ingress'].assert_any_call(hub['HUB'], 443, 'exit.example.test', Path('/default/cert.pem'))
    assert service_calls(hub) == [('systemctl', 'kill', '--kill-who=main', '--signal=HUP', 'ocserv.service')]
    assert (helper['PASSWD'].read_bytes(), helper['META'].read_bytes()) == before
    assert helper['CONFIG'].read_text().count('plain[passwd=') == 3


def test_rejected_new_sni_restores_old_config_without_restart(hub_config):
    helper, hub = hub_config
    original = helper['CONFIG'].read_bytes()
    hub['wait_for_ingress'].side_effect = RuntimeError('SNI mismatch')
    with pytest.raises(RuntimeError, match='Prior VPN configuration restored.*SNI mismatch'):
        hub['reconcile_vhosts'](helper, {OLD, NAME})
    current = helper['CONFIG'].read_text()
    assert hub['managed_names'](current) == ({OLD}, {NAME})
    assert original.decode().split(hub['BEGIN'])[0] == current.split(hub['BEGIN'])[0]
    assert str(hub['lineage'](NAME)) in current
    assert service_calls(hub) == [('systemctl', 'kill', '--kill-who=main', '--signal=HUP', 'ocserv.service')] * 2


def test_stopped_service_and_invalid_staging_do_not_apply(hub_config):
    helper, hub = hub_config
    original = helper['CONFIG'].read_bytes()
    hub['command'].return_value.returncode = 3
    with pytest.raises(RuntimeError, match='stopped'):
        hub['reconcile_vhosts'](helper, {NAME})
    hub['command'].return_value.returncode = 0
    helper['config_check'].side_effect = RuntimeError('invalid')
    with pytest.raises(RuntimeError, match='invalid'):
        hub['reconcile_vhosts'](helper, {NAME})
    assert not service_calls(hub)
    assert helper['CONFIG'].read_bytes() == original


def test_failed_external_tls_rolls_back_only_the_candidate_and_preserves_profile(hub_config):
    h, hub = hub_config
    action = lambda op, **args: h['locked_action']({'op': op, **args})
    key = action('tunnel_enroll', domain=OLD, automatic=True, public_ip='8.8.8.8')['key']
    action('tunnel_sync', key=key, wireguard_key='B' * 43 + '=', forwarding_ready=True)
    h['public_endpoint_checks'] = lambda host, *_args, **_kw: {'endpoint_tls': host == OLD}
    hub['synchronize_hub'](h)
    active = action('tunnel_status', gateway=OLD)['applied']
    action('route_nodes', active='tunnel:' + OLD, standby='')
    profile = h['customer_profile']('a' * 43)
    accounts = h['node_accounts']()
    action('tunnel_domain', gateway=OLD, domain=NAME, expected=active['id'])
    hub['synchronize_hub'](h)
    current = action('tunnel_status', gateway=OLD)
    assert current['error'] == 'public_tls' and current['applied'] == active
    assert hub['managed_names'](h['CONFIG'].read_text()) == ({OLD}, {NAME})
    assert str(hub['lineage'](NAME)) in h['CONFIG'].read_text()
    assert h['customer_profile']('a' * 43) == profile and h['node_accounts']() == accounts
    assert service_calls(hub) == [('systemctl', 'kill', '--kill-who=main', '--signal=HUP', 'ocserv.service')]


def test_loopback_tls_rejects_another_leaf_for_the_same_name(tmp_path):
    hub = load('scripts/tunnel-hub.py', 'wait_for_ingress')
    agent = load('scripts/tunnel-agent.py', 'verify_loaded_certificate')
    cert, key = certificate(tmp_path / 'live', NAME)
    other, _ = certificate(tmp_path / 'mismatch', NAME)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(cert, key)
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        port = sock.getsockname()[1]
        sock.listen()
        sock.settimeout(0.1)
        done = threading.Event()

        def serve():
            while not done.is_set():
                try:
                    with sock.accept()[0] as raw, context.wrap_socket(raw, server_side=True):
                        pass
                except (TimeoutError, ssl.SSLError):
                    pass

        thread = threading.Thread(target=serve)
        thread.start()
        try:
            hub['wait_for_ingress']('127.0.0.1', port, NAME, cert, timeout=1)
            agent['verify_loaded_certificate'](f'tcp-port = {port}\n', NAME, cert)
            with pytest.raises(RuntimeError, match='SIGHUP'):
                hub['wait_for_ingress']('127.0.0.1', port, NAME, other, timeout=0.1)
        finally:
            done.set()
            thread.join(2)


def test_manual_gateway_certificate_rolls_back_without_stopping_or_starting_vpn(tmp_path):
    agent = load('scripts/tunnel-agent.py', 'attach_certificate')
    cert, key = certificate(tmp_path / 'new', NAME)
    command = Mock(return_value=SimpleNamespace(returncode=0))
    agent.update(OCSERV=tmp_path / 'vpn.conf', NODE_CONFIG=tmp_path / 'node.json', PANEL_LOCK=tmp_path / 'lock',
                 PANEL_DOMAIN=tmp_path / 'vpn-domain', command=command,
                 verify_loaded_certificate=Mock(side_effect=RuntimeError('SNI mismatch')))
    agent['PANEL_DOMAIN'].write_text(OLD)
    old_key = tmp_path / 'old.key'
    old_key.write_bytes(key.read_bytes())
    original = f'server-cert = /old/cert.pem\nserver-key = {old_key}\nmtu = 1320\n'
    agent['OCSERV'].write_text(original)
    with pytest.raises(RuntimeError, match='SNI mismatch'):
        agent['attach_certificate'](NAME, cert, key)
    assert agent['OCSERV'].read_text() == original
    assert service_calls(agent) == [('systemctl', 'kill', '--kill-who=main', '--signal=HUP', 'ocserv.service')] * 2
    command.reset_mock()
    command.return_value.returncode = 3
    agent['attach_certificate'](NAME, cert, key)
    assert not service_calls(agent)
    assert str(cert) in agent['OCSERV'].read_text()


def test_manual_gateway_refuses_incompatible_private_key_on_running_service(tmp_path):
    agent = load('scripts/tunnel-agent.py', 'attach_certificate')
    old_cert, old_key = certificate(tmp_path / 'old', OLD)
    cert, key = certificate(tmp_path / 'new', NAME)
    command = Mock(return_value=SimpleNamespace(returncode=0))
    agent.update(OCSERV=tmp_path / 'vpn.conf', NODE_CONFIG=tmp_path / 'node.json', PANEL_LOCK=tmp_path / 'lock',
                 PANEL_DOMAIN=tmp_path / 'vpn-domain', command=command)
    agent['PANEL_DOMAIN'].write_text(OLD)
    original = f'server-cert = {old_cert}\nserver-key = "{old_key}"\nmtu = 1290\n'
    agent['OCSERV'].write_text(original)
    with pytest.raises(RuntimeError, match='private key.*maintenance'):
        agent['attach_certificate'](NAME, cert, key)
    assert not service_calls(agent)
    assert agent['OCSERV'].read_text() == original
    command.return_value.returncode = 3
    agent['attach_certificate'](NAME, cert, key)
    assert not service_calls(agent)
    assert str(key) in agent['OCSERV'].read_text() and 'mtu = 1290' in agent['OCSERV'].read_text()


def test_gateway_retirement_preserves_custom_mtu_and_unchanged_active_domains(hub_config):
    h, hub = hub_config
    config = h['CONFIG']
    config.write_text(config.read_text().replace('mtu = 1320', 'mtu = 1290'))
    assert hub['reconcile_vhosts'](h, {OLD, NAME})
    assert hub['reconcile_vhosts'](h, {NAME})
    assert not hub['reconcile_vhosts'](h, {NAME})
    candidate = config.read_text()
    assert hub['managed_names'](candidate) == ({NAME}, {OLD})
    assert str(hub['lineage'](NAME)) in candidate and str(hub['lineage'](OLD)) in candidate
    assert candidate.count('mtu = 1290') == 3 and 'mtu = 1320' not in candidate
    assert str(hub['lineage'](OLD) / 'privkey.pem') in candidate.split(hub['RETIRED_BEGIN'])[1]
    assert len(service_calls(hub)) == 1
    assert hub['reconcile_vhosts'](h, {OLD})
    assert hub['managed_names'](config.read_text()) == ({OLD}, {NAME})
    assert str(hub['lineage'](OLD)) in config.read_text()


def test_primary_tls_failure_does_not_publish_candidate(hub_config):
    h, hub = hub_config
    hub['wait_for_ingress'].side_effect = [None, RuntimeError('primary certificate mismatch')]
    with pytest.raises(RuntimeError, match='primary certificate mismatch'):
        hub['reconcile_vhosts'](h, {OLD, NAME})
    assert hub['managed_names'](h['CONFIG'].read_text()) == ({OLD}, {NAME})
    assert str(hub['lineage'](NAME)) in h['CONFIG'].read_text()


def test_domain_cannot_take_a_managed_nodes_address(hub_config):
    h, _ = hub_config
    h['locked_action']({'op': 'add_node', 'name': 'Node', 'host': NAME, 'port': 443})
    with pytest.raises(ValueError, match='managed node'):
        h['locked_action']({'op': 'tunnel_enroll', 'domain': NAME, 'automatic': True, 'public_ip': '8.8.8.8'})


def test_node_certificate_deploy_hook_skips_unrelated_or_inactive_services(tmp_path):
    installer = (ROOT / 'scripts/install-node.sh').read_text()
    hook = installer.split('cat > "$node_hook" <<\'HOOK\'\n')[1].split('\nHOOK\n')[0]
    node = tmp_path / 'node.json'
    node.write_text(json.dumps({'host': NAME}))
    config = tmp_path / 'ocserv.conf'
    config.write_text(f'server-cert = /etc/letsencrypt/live/{NAME}/fullchain.pem\n')
    hook = hook.replace('/etc/ocserv-node/node.json', str(node)).replace('/etc/ocserv/ocserv.conf', str(config))
    prefix = 'systemctl() { echo "$*"; if [ "$1" = is-active ]; then return "$state"; fi; }\nocserv() { echo "checked"; }\n'
    for name, state, expected in ((OLD, 0, False), (NAME, 3, False), (NAME, 0, True)):
        result = subprocess.run(['/bin/sh'], input=f'state={state}\n{prefix}{hook}\n',
                                env={'RENEWED_LINEAGE': '/etc/letsencrypt/live/' + name},
                                check=True, text=True, capture_output=True)
        assert ('--signal=HUP' in result.stdout) == expected
        assert ('checked' in result.stdout) == expected and 'restart' not in result.stdout
