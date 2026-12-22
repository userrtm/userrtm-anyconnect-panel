"""Reproduce the v1.8.45 local timeout without touching production sockets or units."""
import fcntl
import socket
import subprocess
import time
from threading import Barrier, Lock
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest

from test_gateway_guard35 import BASE, HEADERS, admin
from test_gateway_reload import OLD, certificate, hub_config, load
from test_hub_health36 import verified
from test_tls_recovery38 import failed_gateway
from test_tunnel_policy import ONE, call, customer, hub, installed

URL = '/api/tunnel-recover'
CONFIRM = 'restart_ocserv'


def test_recover_requires_https_admin_confirmation_and_latest_policy(admin, failed_gateway):
    h, panel, original = failed_gateway
    body = dict(original, confirm=CONFIRM)
    assert admin.get(URL, base_url=BASE).status_code == 405
    assert admin.post(URL, base_url=BASE, json=body).status_code == 400
    for invalid in [original, dict(body, confirm=True), dict(body, gateway=''),
                    dict(body, gateway=[ONE]), dict(body, address='127.0.0.1')]:
        assert admin.post(URL, base_url=BASE, headers=HEADERS, json=invalid).status_code == 400
    assert admin.post(URL, base_url=BASE, headers=HEADERS, json=dict(body, revision='f' * 64)).status_code == 409
    assert admin.post(URL, base_url=BASE, headers=HEADERS, json=body).json == {'recovery_status': 'unsafe'}
    assert admin.post(URL, base_url=BASE.replace('https:', 'http:'), headers=HEADERS, json=body).status_code == 403
    with pytest.raises(ValueError, match='tunnel_invalid'):
        call(h, 'tunnel_recover', **original)
    panel['command'].assert_not_called()


@pytest.fixture
def stalled(verified):
    h, panel, _, _, action, _, _ = verified
    meta = h['load_meta']()
    meta['tunnel_policy'] = {'managed': [OLD], 'default': OLD}
    h['save_meta'](meta)
    registry = h['load_tunnels']()
    registry['gateways'][OLD].update(error='public_timeout', tls_local='tls_timeout')
    h['save_tunnels'](registry)
    request = dict(op='tunnel_recover', confirm=CONFIRM, gateway=OLD, revision=action('tunnel_policy')['revision'])
    directory = panel['lineage'](OLD)
    directory.mkdir()
    for name in ('fullchain.pem', 'privkey.pem'):
        (directory / name).write_text('fixture')
    panel['time'] = SimpleNamespace(monotonic=time.monotonic, monotonic_ns=time.monotonic_ns, time=time.time,
                                    sleep=lambda delay: None)
    panel['command'] = Mock()
    panel['gateway_banned'] = Mock(return_value=False)
    panel['local_tls_status'] = Mock(return_value='tls_timeout')
    panel['active_vpn_service'] = Mock(side_effect=[{'InvocationID': x} for x in 'aab'])

    def run():
        return panel['recover_gateway'](h, request)

    return h, panel, run, action


@pytest.mark.parametrize('fault', [
    'first_miss', 'healthy', 'expired', 'removed', 'wrong_dns', 'wrong_cert', 'wg_failure', 'ban', 'config',
    'during_restart', 'changed_peer', 'invalid_configuration', 'cert_rotation', 'unmanaged_sni', 'old_worker',
])
def test_abort_safely_before_any_restart(stalled, fault):
    h, panel, run, action = stalled
    registry = h['load_tunnels']()
    state = registry['gateways'][OLD]
    if fault == 'first_miss':
        state['probe_retry'] = True
    elif fault == 'healthy':
        state['tls_local'] = 'ok'
    elif fault == 'expired':
        state['last_seen'] -= 70
    elif fault == 'removed':
        state['removing'] = True
    elif fault == 'wg_failure':
        state['diagnostic_checks']['wg_handshake'] = False
    elif fault == 'wrong_dns':
        panel['dns_matches'] = lambda *_: False
    elif fault == 'wrong_cert':
        panel['valid_cert'] = lambda *_: False
    elif fault == 'ban':
        panel['gateway_banned'].return_value = True
    elif fault == 'config':
        h['config_check'].side_effect = lambda **_: h['CONFIG'].write_text('changed')
    elif fault == 'during_restart':
        panel['active_vpn_service'].side_effect = [{}, {}]
    elif fault == 'changed_peer':
        def change(**kwargs):
            state['progress']['forwarding_id'] = 'changed'
            h['save_tunnels'](registry)
        h['config_check'].side_effect = change
    elif fault == 'invalid_configuration':
        h['config_check'].side_effect = RuntimeError('invalid')
    elif fault == 'cert_rotation':
        h['config_check'].side_effect = lambda **_: (panel['lineage'](OLD) / 'privkey.pem').unlink()
    elif fault == 'unmanaged_sni':
        h['CONFIG'].write_text('tcp-port = 443\n')
    elif fault == 'old_worker':
        panel['active_vpn_service'].side_effect = [{'InvocationID': x} for x in 'ab']
    h['save_tunnels'](registry)
    assert run()['recovery_status'] == 'unsafe'
    panel['command'].assert_not_called()


@pytest.mark.parametrize('lock', ['CONFIG_LOCK', 'LOCK', 'CUSTOMER_LOCK'])
def test_nonblocking_recovery_locks(stalled, lock):
    h, panel, run, _ = stalled
    with (h.get(lock) or panel[lock]).open('a') as fd:
        fcntl.flock(fd, fcntl.LOCK_EX)
        assert run() == {'recovery_status': 'busy'}
    panel['command'].assert_not_called()


@pytest.mark.parametrize('direct,loopback,status', [
    ('ok', 'ok', 'healthy'), ('cert', 'tls_timeout', 'unsafe'), ('tcp_timeout', 'ok', 'unsafe'),
    ('tls_timeout', 'tcp', 'unsafe'), ('tls', 'tls_timeout', 'unsafe'), (None, 'tls_timeout', 'unsafe'),
])
def test_healthy_or_ambiguous_path_never_restarts(stalled, direct, loopback, status):
    h, panel, run, _ = stalled
    panel['local_tls_status'].side_effect = lambda *a, address, **kw: direct if address == panel['HUB'] else loopback
    assert run()['recovery_status'] == status
    panel['command'].assert_not_called()


@pytest.mark.parametrize('result', ['ok', 'pending', 'failed', 'job_timeout', 'same_invocation'])
def test_restart_is_single_confirmed_action_with_independent_public_recheck(stalled, result):
    h, panel, run, action = stalled
    before = [h[name].read_bytes() for name in ('CONFIG', 'META', 'TUNNEL', 'PASSWD')]
    seen = set()
    overlap, inspect_lock = Barrier(2, timeout=5), Lock()

    def check(helper, domain, port, **kwargs):
        assert (domain, port) == (OLD, 443)
        # Ensure both probes overlap. Serialize only the exclusive test
        # assertion so that the two probes cannot contend with one another.
        if 'address' in kwargs:
            overlap.wait()
        with inspect_lock, h['CUSTOMER_LOCK'].open('a') as fd:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            if 'address' in kwargs:
                seen.add(kwargs['address'])
                return 'tls_timeout'
        return 'ok' if result == 'ok' else 'tcp'

    panel['local_tls_status'].side_effect = check
    if result == 'failed':
        panel['command'].side_effect = subprocess.CalledProcessError(1, 'systemctl')
    if result == 'job_timeout':
        panel['command'].side_effect = subprocess.TimeoutExpired('systemctl', 1)
    if result == 'same_invocation':
        panel['active_vpn_service'].side_effect = None
        panel['active_vpn_service'].return_value = {'InvocationID': 'a'}
    assert run()['recovery_status'] == {'ok': 'restarted', 'failed': 'failed'}.get(result, 'pending')
    assert seen == {'10.78.0.1', '127.0.0.1'}
    assert run() == {'recovery_status': 'cooldown'}
    h['config_check'].assert_called_once_with(timeout=4)
    panel['command'].assert_called_once_with('systemctl', '--no-block', 'try-restart', 'ocserv.service', timeout=1)
    assert [h[name].read_bytes() for name in ('CONFIG', 'META', 'TUNNEL', 'PASSWD')] == before
    policy = action('tunnel_policy')
    assert not policy['gateways'][0]['ready']
    if result == 'ok':
        checked = panel['recheck_gateway'](h, dict(op='tunnel_recheck', gateway=OLD, revision=policy['revision']))
        assert checked['gateways'][0]['ready'] and 'tls_local' not in checked['gateways'][0]


def test_real_silent_tls_socket_and_tcp_timeout_are_distinct(hub_config):
    h, panel = hub_config
    certificate(panel['lineage'](OLD), OLD)
    with socket.socket() as listener:
        listener.bind(('127.0.0.1', 0))
        listener.listen()
        assert panel['local_tls_status'](h, OLD, listener.getsockname()[1], address='127.0.0.1',
                                         handshake_timeout=0.15) == 'tls_timeout'
        listener.settimeout(1)
        with listener.accept()[0] as raw:
            assert raw.recv(1) == b'\x16'
    with patch.object(socket, 'create_connection', side_effect=TimeoutError):
        assert panel['local_tls_status'](h, OLD, 443) == 'tcp_timeout'


@pytest.mark.parametrize('stage', ['tcp_timeout', 'tls_timeout'])
def test_cli_rechecks_legacy_timeout_before_stopping_without_changes(verified, stage):
    h, panel, *_ = verified
    runner = load('scripts/gateway-recovery.py', 'diagnose')
    panel['local_tls_status'] = Mock(return_value='timeout')
    panel['gateway_banned'] = Mock(return_value=False)
    runner['local_tls_status'] = Mock(return_value=stage)
    runner['command'] = Mock(side_effect=AssertionError('unexpected network write'))
    assert runner['diagnose'](h, panel, OLD, 'trial') == 'LOCAL_' + stage.upper()
    runner['local_tls_status'].assert_called_once_with(h, OLD, 443)
