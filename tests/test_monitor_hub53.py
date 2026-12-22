"""Exercise the timer path without public requests, system services or Telegram."""
import fcntl
import socket
import ssl
import sys
import threading
import time
from types import SimpleNamespace
from unittest.mock import Mock, call

import pytest

from test_gateway_reload import OLD, NAME, certificate, hub_config, service_calls
from test_hub_health36 import verified
from test_probe_cadence47 import stable


OK = {'endpoint_tls': True, 'gateway_probe_ms': 81, 'gateway_probe_attempts': 1,
      'gateway_cert_expires': 1900000000}
TIMEOUT = {'endpoint_tcp': True, 'endpoint_tls': False, 'endpoint_error': 'public_timeout',
           'gateway_probe_ms': 10721, 'gateway_probe_attempts': 2}


def sample(name=OLD, error=None, local=None, *, ms=None, attempts=None, expires=None):
    return {'gateway': name, 'domain': name, 'error': error, 'local': local,
            'ms': ms, 'attempts': attempts, 'expires': expires}


def test_real_verified_certificate_measured_in_the_same_handshake(hub_config, tmp_path, monkeypatch):
    h, hub = hub_config
    key = h['locked_action']({'op': 'tunnel_enroll', 'domain': OLD, 'public_ip': '8.8.8.8',
                              'automatic': True})['key']
    h['locked_action']({'op': 'tunnel_sync', 'key': key, 'wireguard_key': 'A' * 43 + '=',
                        'forwarding_ready': True})
    record = h['record_vpn_health'] = Mock()
    leaf, private = certificate(tmp_path / 'fixture-cert', NAME)
    monkeypatch.setenv('SSL_CERT_FILE', str(leaf))
    server_tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    server_tls.load_cert_chain(leaf, private)
    with socket.socket() as listener:
        listener.bind(('127.0.0.1', 0))
        listener.listen()
        listener.settimeout(4)

        def serve():
            with listener.accept()[0] as raw:
                with server_tls.wrap_socket(raw, server_side=True):
                    pass

        worker = threading.Thread(target=serve, daemon=True)
        worker.start()
        h['gateway_probe_socket'] = Mock(side_effect=lambda *a, **kw: socket.create_connection(
            listener.getsockname(), timeout=3))
        hub['timer_sync'](h)
        worker.join(timeout=5)
        assert not worker.is_alive()
    h['gateway_probe_socket'].assert_called_once()
    record.assert_called_once()
    observation, = record.call_args.args[0]
    assert 86300 < observation['expires'] - time.time() <= 86400
    assert observation['ms'] >= 0
    assert observation == sample(ms=observation['ms'], attempts=1, expires=observation['expires'])


def test_sync_timer_records_one_real_exchange_without_locks_or_credentials(stable, monkeypatch):
    h, hub, checks, _, _, _, clock = stable
    checks.return_value = dict(OK, key_hash='secret', public_ip='private')

    def check_locks(samples):
        for path in (hub['LOCK'], h['CONFIG_LOCK'], h['CUSTOMER_LOCK']):
            with path.open('a') as lock:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        delivered.append(samples)

    delivered = []
    h['record_vpn_health'] = check_locks
    hub['runpy'] = SimpleNamespace(run_path=lambda _: h)
    monkeypatch.setattr(sys, 'argv', ['tunnel-hub', 'sync'])
    hub['main']()
    assert delivered == [[sample(ms=81, attempts=1, expires=1900000000)]]
    clock.seconds += 15
    hub['main']()
    assert delivered[-1] == [] and len(delivered) == 2
    checks.assert_called_once_with(OLD, 443, ipv4_only=True, verified_ipv4='8.8.8.8', measure=True)
    assert all(args[1] == 'show' for args in service_calls(hub))


def test_confirmed_public_timeout_and_real_recovery_are_not_lost(stable):
    h, hub, checks, _, action, _, clock = stable
    record = h['record_vpn_health'] = Mock()
    hub['local_tls_status'].return_value = 'tls_timeout'
    checks.return_value = TIMEOUT
    for _ in range(2):
        hub['timer_sync'](h)
        clock.seconds += 15
        assert not action('tunnel_policy')['gateways'][0]['ready']
    checks.return_value = OK
    hub['timer_sync'](h)
    clock.seconds += 45
    hub['timer_sync'](h)
    assert action('tunnel_policy')['gateways'][0]['ready']
    outage = [sample(error='public_timeout', local='tls_timeout', ms=10721, attempts=2)]
    assert record.call_args_list == [call(outage), call(outage), call([]),
                                     call([sample(ms=81, attempts=1, expires=1900000000)])]
    assert checks.call_count == 3 and hub['local_tls_status'].call_count == 2
    assert all(args[1] == 'show' for args in service_calls(hub))


def test_precheck_failures_do_not_fabricate_probe_times(stable):
    h, hub, checks, _, _, _, _ = stable
    record = h['record_vpn_health'] = Mock()
    hub['dns_matches'].return_value = False
    hub['timer_sync'](h)
    hub['dns_matches'].return_value = True
    hub['valid_cert'].return_value = False
    h['acme_email'] = Mock(side_effect=ValueError)
    hub['timer_sync'](h)
    assert record.call_args_list == [call([sample(error='dns')]), call([sample(error='hub_cert')])]
    checks.assert_not_called()


def test_superseded_public_success_cannot_mask_wireguard_or_heartbeat_failure(stable):
    h, hub, checks, key, action, _, _ = stable
    record = h['record_vpn_health'] = Mock()

    def lost(*args, **kwargs):
        action('tunnel_sync', key=key, wireguard_key='A' * 43 + '=', forwarding_ready=False)
        return OK

    checks.side_effect = lost
    hub['timer_sync'](h)
    registry = h['load_tunnels']()
    registry['gateways'][OLD]['last_seen'] = int(time.time()) - 90
    h['save_tunnels'](registry)
    hub['timer_sync'](h)
    assert record.call_args_list == [call([sample(error='wireguard')]), call([sample(error='stale')])]
    checks.assert_called_once()


def test_changed_forwarding_identity_discards_sample(stable):
    h, hub, checks, _, _, _, _ = stable
    record = h['record_vpn_health'] = Mock()

    def moved(*args, **kwargs):
        registry = h['load_tunnels']()
        registry['gateways'][OLD]['progress']['forwarding_id'] = '1' * 16
        h['save_tunnels'](registry)
        return OK

    checks.side_effect = moved
    hub['timer_sync'](h)
    record.assert_called_once_with([])


def test_concurrent_routes_keep_independent_results(verified):
    h, hub, checks, _, _, enroll, _ = verified
    record = h['record_vpn_health'] = Mock()
    enroll(NAME, '1.1.1.1', 'B')
    checks.reset_mock()
    checks.side_effect = lambda name, *args, **kwargs: OK if name == NAME else TIMEOUT
    hub['local_tls_status'] = Mock(return_value='ok')
    hub['gateway_banned'] = Mock(return_value=False)
    hub['timer_sync'](h)
    assert checks.call_count == 2 and record.call_count == 1
    assert {s['gateway']: s for s in record.call_args.args[0]} == {
        OLD: sample(error='public_timeout', local='ok', ms=10721, attempts=2),
        NAME: sample(NAME, ms=81, attempts=1, expires=1900000000),
    }


def test_cert_refresh_uses_final_verified_result(stable):
    h, hub, checks, _, _, _, _ = stable
    record = h['record_vpn_health'] = Mock()
    checks.side_effect = [dict(TIMEOUT, endpoint_error='public_expired'), OK]
    hub['refresh_renewed_certificate'] = Mock(return_value=True)
    hub['timer_sync'](h)
    assert checks.call_count == 2
    record.assert_called_once_with([sample(ms=81, attempts=1, expires=1900000000)])


def test_monitor_outage_never_blocks_sync_or_masks_its_failure(stable, capsys):
    h, hub, checks, _, _, _, _ = stable
    record = h['record_vpn_health'] = Mock(side_effect=OSError('private'))
    hub['timer_sync'](h)
    checks.assert_called_once()
    assert not h['load_tunnels']()['gateways'][OLD]['error']
    hub['reconcile_firewall'].side_effect = RuntimeError('firewall')
    with pytest.raises(RuntimeError, match='firewall'):
        hub['timer_sync'](h)
    assert record.call_count == 2
    assert 'private' not in capsys.readouterr().err


def test_standard_legacy_call_and_no_hub(stable):
    h, hub, checks, _, _, _, _ = stable
    h.pop('record_vpn_health', None)
    hub['timer_sync'](h)
    checks.assert_called_once_with(OLD, 443, ipv4_only=True, verified_ipv4='8.8.8.8')
    record = h['record_vpn_health'] = Mock()
    h['HUB_CONFIG'].unlink()
    hub['timer_sync'](h)
    record.assert_not_called()
