"""Public SNI checks and a single operator-requested recheck against an isolated hub."""
import fcntl
import socket
import ssl
import threading
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest

from test_gateway_guard35 import BASE, HEADERS, admin
from test_gateway_reload import NAME, OLD, certificate, hub_config, load, service_calls
from test_hub_health36 import verified
from test_tunnel_policy import ONE, TWO, assert_only, assign, call, card, connect, customer, hub, installed, policy


@pytest.mark.parametrize('failure,reason', [
    (TimeoutError(), 'public_timeout'), (ConnectionResetError(), 'public_handshake'),
    (ssl.SSLEOFError(), 'public_handshake'), (ssl.SSLError('bad protocol'), 'public_handshake'),
])
def test_timeout_and_interrupted_handshake_are_not_certificate_failure(hub_config, failure, reason):
    h, panel = hub_config
    state = {'desired': {'domain': OLD}, 'public_ip': '8.8.8.8', 'hub_address': '10.78.0.2'}
    panel['command'].return_value = SimpleNamespace(returncode=0, stdout='10.78.0.20    4m\n')
    with patch.object(socket, 'create_connection') as tcp, patch.object(socket, 'socket') as reduced, \
            patch.object(ssl, 'create_default_context') as ctx, \
            patch.object(h['time'], 'sleep'), patch.object(socket, 'getaddrinfo', side_effect=AssertionError):
        wrap = ctx.return_value.wrap_socket
        wrap.side_effect = failure
        assert panel['public_probe_error'](h, state) == reason
        small = reduced.return_value.__enter__.return_value
        assert tcp.call_count + small.connect.call_count == wrap.call_count == 2
        if reason == 'public_timeout':
            small.connect.assert_called_once_with(('8.8.8.8', 443))
            small.setsockopt.assert_called_once_with(socket.IPPROTO_TCP, socket.TCP_MAXSEG, 1160)
        else:
            reduced.assert_not_called()
        assert all(c.args[0] == ('8.8.8.8', 443) for c in tcp.call_args_list)
        assert all(c.kwargs.get('server_hostname') == OLD for c in wrap.call_args_list)
        wrap.side_effect = [failure, wrap.return_value]
        assert panel['public_probe_error'](h, state) is None
        assert tcp.call_count + small.connect.call_count == 4
        tcp.side_effect = ConnectionRefusedError()
        assert panel['public_probe_error'](h, state) == 'public_tcp'
        assert tcp.call_count + small.connect.call_count == 6


@pytest.mark.parametrize('code,reason', [(10, 'public_expired'), (62, 'public_name'), (20, 'public_tls')])
def test_rejected_certificate_never_retries_or_reaches_another_address(hub_config, code, reason):
    h, _ = hub_config
    failure = ssl.SSLCertVerificationError('rejected')
    failure.verify_code = code
    with patch.object(socket, 'create_connection') as tcp, patch.object(ssl, 'create_default_context') as ctx:
        ctx.return_value.wrap_socket.side_effect = failure
        result = h['gateway_tls_check'](OLD, 443, '8.8.8.8')
        assert result == dict(endpoint_dns=True, endpoint_tcp=True, endpoint_tls=False, endpoint_error=reason)
        for ip in ('127.0.0.1', '10.78.0.1', '224.0.0.1', '::1'):
            with pytest.raises(ValueError):
                h['gateway_tls_check'](OLD, 443, ip)
        tcp.assert_called_once()


def test_real_tls_sni_with_one_interruption_bad_name_and_untrusted_certificate(hub_config, tmp_path, monkeypatch):
    h, _ = hub_config
    cert, key = certificate(tmp_path / 'fixture', NAME)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(cert, key)
    names = []
    context.set_servername_callback(lambda sock, name, ctx: names.append(name))
    monkeypatch.setenv('SSL_CERT_FILE', str(cert))
    dial = socket.create_connection
    with socket.socket() as listener:
        listener.bind(('127.0.0.1', 0))
        listener.listen()
        listener.settimeout(4)

        def serve():
            for n in range(4):
                with listener.accept()[0] as raw:
                    if not n:
                        continue
                    try:
                        with context.wrap_socket(raw, server_side=True):
                            pass
                    except ssl.SSLError:
                        pass

        def local(target, timeout):
            assert target == ('8.8.8.8', 443)
            return dial(listener.getsockname(), timeout)

        server = threading.Thread(target=serve, daemon=True)
        server.start()
        with patch.object(socket, 'create_connection', side_effect=local) as tcp:
            check = h['gateway_tls_check']
            assert check(NAME, 443, '8.8.8.8') == dict(endpoint_dns=True, endpoint_tcp=True, endpoint_tls=True)
            assert check('other.example.test', 443, '8.8.8.8')['endpoint_error'] == 'public_name'
            monkeypatch.delenv('SSL_CERT_FILE')
            assert check(NAME, 443, '8.8.8.8')['endpoint_error'] == 'public_tls'
            assert tcp.call_count == 4
        server.join(4)
        assert not server.is_alive()
        assert names == [NAME, 'other.example.test', NAME]


def test_banned_peer_report_only_and_successful_recovery(verified):
    h, panel, checks, key, action, enroll, sync = verified
    checks.return_value = {'endpoint_tcp': True, 'endpoint_tls': False, 'endpoint_error': 'public_handshake'}
    panel['command'].return_value = SimpleNamespace(returncode=0, stdout='IP   time\n 10.78.0.2    1m\n')
    assert sync()[OLD]['error'] == 'public_banned'
    assert action('tunnel_metrics')['gateways'][0]['error'] == 'public_banned'
    assert panel['command'].call_args.args == ('occtl', 'show', 'ip', 'bans')
    assert not service_calls(panel)
    checks.return_value = {'endpoint_tls': True}
    assert not sync()[OLD]['error']


def test_prior_tls_failure_survives_same_second_wireguard_flap_and_late_probe(verified):
    h, panel, checks, key, action, enroll, sync = verified
    checks.return_value = {'endpoint_tls': False, 'endpoint_error': 'public_name'}
    assert sync()[OLD]['error'] == 'public_name'

    def flap(*args, **kwargs):
        for ready in (False, False, True):
            action('tunnel_sync', key=key, wireguard_key='A' * 43 + '=', forwarding_ready=ready)
        return {'endpoint_tls': True}

    checks.side_effect = flap
    assert sync()[OLD]['error'] == 'public_name'
    assert not action('tunnel_policy')['gateways'][0]['ready']
    checks.side_effect = None
    checks.return_value = {'endpoint_tls': True}
    assert not sync()[OLD]['error']


@pytest.fixture
def failed_gateway(hub, tmp_path, monkeypatch):
    h = hub
    assign(h, ONE, 'alice', default=ONE)
    registry = h.load_tunnels()
    registry['gateways'][ONE]['error'] = 'public_timeout'
    h.save_tunnels(registry)
    panel = load('scripts/tunnel-hub.py', 'recheck_gateway')
    panel.update(LOCK=tmp_path / 'hub.lock', valid_cert=Mock(return_value=True), dns_matches=Mock(return_value=True),
                 command=Mock(side_effect=AssertionError('no service changes on manual retry')))
    real_run_path = h.runpy.run_path
    monkeypatch.setattr(h.runpy, 'run_path', lambda path, *a, **kw: panel if path == str(h.HUB_PROGRAM)
                        else real_run_path(path, *a, **kw))
    h.public_endpoint_checks = Mock(return_value={'endpoint_tls': True})
    return h, panel, {'gateway': ONE, 'revision': policy(h)['revision']}


def test_https_route_rechecks_one_verified_tunnel_then_allows_separate_key_creation(admin, failed_gateway):
    h, panel, body = failed_gateway
    path = '/api/tunnel-recheck'
    assert card(h, ONE)['recheck'] and not card(h, ONE)['ready']
    assert admin.post(path, base_url=BASE, json=body).status_code == 400
    for invalid in ({}, dict(body, gateway=''), dict(body, host='other.example.test'),
                    dict(body, gateway=['test']), dict(body, revision=[])):
        assert admin.post(path, base_url=BASE, headers=HEADERS, json=invalid).status_code == 400
    assert admin.post(path, base_url=BASE, headers=HEADERS, json=dict(body, revision='f' * 64)).status_code == 409
    h.public_endpoint_checks.assert_not_called()
    original = h.META.read_bytes(), h.PASSWD.read_bytes()
    with pytest.raises(ValueError, match='tunnel_unavailable'):
        call(h, 'add_user', username='new', password='fixture')
    assert_only(h, 'alice', ONE)
    assert connect(h, 'alice', ONE)
    assert not connect(h, 'alice', TWO)

    def verify(host, port, **kwargs):
        assert (host, port, kwargs['verified_ipv4']) == (ONE, 443, '8.8.8.8')
        # A concurrent login must not wait behind network I/O.
        assert connect(h, 'alice', ONE)
        with panel['LOCK'].open('a') as lock, pytest.raises(BlockingIOError):
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return {'endpoint_tls': True}

    h.public_endpoint_checks.side_effect = verify
    response = admin.post(path, base_url=BASE, headers=HEADERS, json=body)
    assert response.status_code == 200 and response.json == policy(h)
    assert card(h, ONE)['ready'] and policy(h)['revision'] == body['revision']
    assert (h.META.read_bytes(), h.PASSWD.read_bytes()) == original
    panel['dns_matches'].assert_called_once_with(ONE, '8.8.8.8')
    panel['valid_cert'].assert_called_once_with(ONE)
    call(h, 'add_user', username='new', password='fixture', tunnel=ONE, tunnel_revision=body['revision'])
    assert_only(h, 'new', ONE)


@pytest.mark.parametrize('cause', ['dns', 'hub_cert', 'public_name', 'public_expired', 'public_tls'])
def test_recheck_failure_stays_closed_without_changing_assignments(failed_gateway, cause):
    h, panel, body = failed_gateway
    panel['dns_matches'].return_value = cause != 'dns'
    panel['valid_cert'].return_value = cause != 'hub_cert'
    h.public_endpoint_checks.return_value = {'endpoint_tls': False, 'endpoint_error': cause}
    for attempt in range(2):
        result = call(h, 'tunnel_recheck', **body)
        # A local certificate error disables manual checks altogether.
        cooling_down = attempt == 1 and cause != 'hub_cert'
        assert result == (dict(policy(h), recheck_status='cooldown') if cooling_down else policy(h))
        assert not card(h, ONE)['ready'] and card(h, ONE)['error'] == cause
        with pytest.raises(ValueError, match='tunnel_unavailable'):
            call(h, 'add_user', username='new', password='fixture')
    assert_only(h, 'alice', ONE)
    assert h.public_endpoint_checks.call_count == (0 if cause in ('dns', 'hub_cert') else 1)
    assert 'new' not in h.load_meta()['users']


def test_manual_probe_cannot_publish_new_domain_or_override_an_outage(failed_gateway):
    h, panel, body = failed_gateway
    with pytest.raises(ValueError, match='tunnel_invalid'):
        call(h, 'tunnel_recheck', **dict(body, gateway=TWO))
    with panel['LOCK'].open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        assert call(h, 'tunnel_recheck', **body) == dict(policy(h), recheck_status='busy')
    h.public_endpoint_checks.assert_not_called()

    def outage(*args, **kwargs):
        registry = h.load_tunnels()
        state = registry['gateways'][ONE]
        state.update(error='wireguard')
        state['progress'].pop('gateway_applied_at')
        h.save_tunnels(registry)
        return {'endpoint_tls': True}

    h.public_endpoint_checks.side_effect = outage
    call(h, 'tunnel_recheck', **body)
    assert not card(h, ONE)['ready'] and card(h, ONE)['error'] == 'wireguard'
    registry = h.load_tunnels()
    state = registry['gateways'][ONE]
    state.update(error='public_timeout', desired=dict(state['desired'], domain=NAME))
    h.save_tunnels(registry)
    call(h, 'tunnel_recheck', **body)
    assert not card(h, ONE).get('recheck')
    assert_only(h, 'alice', ONE)
    h.public_endpoint_checks.assert_called_once()


def test_standalone_hub_upgrade_can_still_call_prior_strict_helper(hub_config):
    h, panel = hub_config
    h.pop('gateway_tls_check')
    calls = []

    def previous(host, port, *, ipv4_only=False):
        calls.append((host, port, ipv4_only))
        return {'endpoint_tls': False}

    h['public_endpoint_checks'] = previous
    assert panel['public_probe_error'](h, {'desired': {'domain': OLD}}) == 'public_tls'
    assert calls == [(OLD, 443, True)]


def test_saving_same_domain_and_cancelling_a_rename_never_clear_tls_failure(verified):
    h, panel, checks, key, action, enroll, sync = verified
    checks.return_value = {'endpoint_tls': False, 'endpoint_error': 'public_expired'}
    applied = sync()[OLD]['applied']

    def change(host, expected):
        return action('tunnel_domain', gateway=OLD, domain=host, expected=expected)['status']

    assert change(OLD, applied['id'])['error'] == 'public_expired'
    candidate = change(NAME, applied['id'])['desired']
    cancelled = change(OLD, candidate['id'])
    assert cancelled['error'] and cancelled['applied'] == cancelled['desired'] == applied
    assert not action('tunnel_policy')['gateways'][0]['ready']
    checks.return_value = {'endpoint_tls': True}
    assert not sync()[OLD]['error']
    assert action('tunnel_policy')['gateways'][0]['ready']


@pytest.mark.parametrize('local_error,reload', [(None, False), (10, True), (62, True), (20, False), ('timeout', False)])
def test_renewal_reload_requires_local_cert_evidence_and_public_success(verified, local_error, reload):
    h, panel, checks, key, action, enroll, sync = verified
    cert, _ = certificate(panel['lineage'](OLD), OLD)
    rejected = {'endpoint_tls': False, 'endpoint_error': 'public_expired'}
    checks.return_value = rejected
    with patch.object(socket, 'create_connection') as tcp, patch.object(ssl, 'create_default_context') as ctx:
        if local_error:
            failure = ssl.SSLCertVerificationError('rejected')
            failure.verify_code = local_error
            ctx.return_value.wrap_socket.side_effect = TimeoutError if local_error == 'timeout' else failure
        assert sync()[OLD]['error'] == 'public_expired'
        assert not action('tunnel_policy')['gateways'][0]['ready']
        tcp.assert_called_once_with((panel['HUB'], 443), timeout=1.5)
        assert sync()[OLD]['error'] == 'public_expired'
        if reload:
            h['config_check'].assert_called_once()
            assert service_calls(panel) == [('systemctl', 'kill', '--kill-who=main', '--signal=HUP', 'ocserv.service')]
            panel['wait_for_ingress'].assert_called_once_with(panel['HUB'], 443, OLD, cert, timeout=4)
            assert checks.call_count == 4  # enrollment, failure, post-HUP public failure, next cycle
        else:
            assert not service_calls(panel)
        checks.return_value = {'endpoint_tls': True}
        assert not sync()[OLD]['error']


def test_invalid_config_blocks_renewal_reload(verified):
    h, panel, checks, key, action, enroll, sync = verified
    certificate(panel['lineage'](OLD), OLD)
    checks.return_value = {'endpoint_tls': False, 'endpoint_error': 'public_name'}
    h['config_check'].side_effect = RuntimeError('invalid')
    failure = ssl.SSLCertVerificationError('rejected')
    failure.verify_code = 62
    with patch.object(socket, 'create_connection'), patch.object(ssl, 'create_default_context') as ctx:
        ctx.return_value.wrap_socket.side_effect = failure
        assert sync()[OLD]['error'] == 'public_name'
    assert not service_calls(panel)


def test_periodic_hub_maintenance_shares_read_only_policy_with_local_logins(verified):
    h, panel, checks, key, action, enroll, sync = verified
    def applying_rules(*args):
        with h['CUSTOMER_LOCK'].open('a') as lock, pytest.raises(BlockingIOError):
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        assert action('session_admission', admission={'event': 'connect', 'username': 'fixture'})['allowed']
    panel['reconcile_firewall'] = applying_rules
    assert not sync()[OLD]['error']


def test_mismatched_on_disk_key_never_signals_live_vpn(verified, tmp_path):
    h, panel, checks, key, action, enroll, sync = verified
    _, server_key = certificate(panel['lineage'](OLD), OLD)
    _, wrong = certificate(tmp_path / 'other', OLD)
    server_key.write_bytes(wrong.read_bytes())
    checks.return_value = {'endpoint_tls': False, 'endpoint_error': 'public_expired'}
    failure = ssl.SSLCertVerificationError('expired')
    failure.verify_code = 10
    with patch.object(socket, 'create_connection'), patch.object(ssl, 'create_default_context') as ctx:
        ctx.return_value.wrap_socket.side_effect = failure
        assert sync()[OLD]['error'] == 'public_expired'
    assert not service_calls(panel)
