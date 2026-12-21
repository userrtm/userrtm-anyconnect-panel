"""Simulate independent VPN probes, a failed candidate, and late gateway updates."""
import time
from unittest.mock import Mock

import pytest

from test_gateway_reload import NAME, OLD, hub_config


@pytest.fixture
def verified(hub_config):
    h, hub = hub_config
    checks = h['public_endpoint_checks'] = Mock(return_value={'endpoint_tls': True})

    def call(op, **kwargs):
        return h['locked_action']({'op': op, **kwargs})

    def enroll(domain, ip, peer):
        key = call('tunnel_enroll', domain=domain, public_ip=ip, automatic=True)['key']
        call('tunnel_sync', key=key, wireguard_key=peer * 43 + '=', forwarding_ready=True,
             checks={'wg_handshake': True, 'wg_handshake_at': int(time.time())})
        return key

    def sync():
        hub['synchronize_hub'](h)
        return h['load_tunnels']()['gateways']

    key = enroll(OLD, '8.8.8.8', 'A')
    state = sync()[OLD]
    assert state['desired'] == state['applied'] and not state['error']
    return h, hub, checks, key, call, enroll, sync


@pytest.mark.parametrize(('probe', 'reason'), [
    ({'endpoint_dns': False, 'endpoint_tcp': None, 'endpoint_tls': None}, 'dns'),
    ({'endpoint_dns': True, 'endpoint_tcp': False, 'endpoint_tls': False}, 'public_tcp'),
    ({'endpoint_dns': True, 'endpoint_tcp': True, 'endpoint_tls': False}, 'public_tls'),
])
def test_one_warning_per_incident_keeps_actual_error_and_existing_profiles(verified, probe, reason):
    h, hub, checks, _, call, _, sync = verified
    call('route_nodes', active='tunnel:' + OLD, standby='')
    profile = h['customer_profile']('a' * 43)
    applied = call('tunnel_status', gateway=OLD)['applied']
    initial = [h[path].read_bytes() for path in ('META', 'PASSWD', 'NODES', 'CONFIG')]
    checks.return_value = probe
    for attempt in range(3):
        state = sync()[OLD]
        assert state['error'] == reason and state['applied'] == applied
        assert state.get('probe_retry') is (True if attempt == 0 else None)
        assert not call('tunnel_policy')['gateways'][0]['ready']
        assert h['customer_profile']('a' * 43) == profile
    checks.return_value = {'endpoint_tls': True}
    state = sync()[OLD]
    assert not state['error'] and 'probe_retry' not in state
    assert call('tunnel_policy')['gateways'][0]['ready']
    hub['dns_matches'] = lambda *_: False
    state = sync()[OLD]
    assert state['error'] == 'dns' and state['probe_retry'] is True
    assert initial == [h[path].read_bytes() for path in ('META', 'PASSWD', 'NODES', 'CONFIG')]


def test_simultaneous_dns_failure_recovers_without_reconfiguring_peers(verified):
    h, hub, checks, _, call, enroll, sync = verified
    enroll(NAME, '1.1.1.1', 'B')
    old = sync()
    before = h['CONFIG'].read_bytes()
    checks.reset_mock()
    hub['dns_matches'] = lambda *_: False
    affected = sync()
    checks.assert_not_called()
    for name in (OLD, NAME):
        assert affected[name]['error'] == 'dns' and affected[name]['probe_retry']
        assert affected[name]['applied'] == old[name]['applied']
    hub['dns_matches'] = lambda *_: True
    recovered = sync()
    assert recovered == old
    assert h['CONFIG'].read_bytes() == before


def test_candidate_failure_does_not_invalidate_other_verified_ingress(verified):
    h, hub, checks, _, call, enroll, sync = verified
    active = call('tunnel_status', gateway=OLD)['applied']
    enroll(NAME, '1.1.1.1', 'B')
    hub['wait_for_ingress'].side_effect = RuntimeError('candidate rejected')
    checks.reset_mock()
    states = sync()
    checks.assert_called_once_with(OLD, 443, ipv4_only=True, verified_ipv4='8.8.8.8')
    assert states[OLD]['applied'] == active and not states[OLD]['error']
    assert states[NAME]['error'] == 'hub_install' and 'applied' not in states[NAME]
    assert 'probe_retry' not in states[NAME]
    assert hub['managed_names'](h['CONFIG'].read_text())[0] == {OLD}
    assert call('tunnel_status', gateway=OLD)['phase'] == 'complete'


def test_real_hub_install_failure_without_candidate_remains_visible(verified):
    h, hub, checks, _, call, _, sync = verified
    hub['reconcile_vhosts'] = Mock(side_effect=RuntimeError('ocserv inactive'))
    state = sync()[OLD]
    assert state['error'] == 'hub_install' and 'probe_retry' not in state


def test_rename_failure_is_immediate_and_does_not_replace_verified_name(verified):
    h, _, checks, _, call, _, sync = verified
    active = call('tunnel_status', gateway=OLD)['applied']
    call('tunnel_domain', gateway=OLD, domain=NAME, expected=active['id'])
    checks.return_value = {'endpoint_dns': True, 'endpoint_tcp': False, 'endpoint_tls': False}
    state = sync()[OLD]
    assert state['error'] == 'public_tcp' and 'probe_retry' not in state
    assert state['applied'] == active and state['desired']['domain'] == NAME


@pytest.mark.parametrize('outcome', [True, False])
def test_late_public_probe_cannot_clear_or_mask_newer_forwarding_failure(verified, outcome):
    h, hub, checks, key, call, _, sync = verified
    before = call('tunnel_status', gateway=OLD)['applied']

    def lose_forwarding(*args, **kwargs):
        call('tunnel_sync', key=key, wireguard_key='A' * 43 + '=', forwarding_ready=False)
        return {'endpoint_tls': outcome}

    checks.side_effect = lose_forwarding
    state = sync()[OLD]
    assert state['error'] == 'wireguard' and 'probe_retry' not in state
    assert state['applied'] == before
    assert not call('tunnel_policy')['gateways'][0]['ready']


def test_public_probe_error_does_not_skip_other_domains(verified):
    h, hub, checks, key, call, enroll, sync = verified
    enroll(NAME, '1.1.1.1', 'B')

    def check(host, *args, **kwargs):
        if host == OLD:
            raise OSError('resolution error')
        return {'endpoint_tls': True}

    checks.side_effect = check
    state = sync()
    assert state[OLD]['error'] == 'public' and 'probe_retry' not in state[OLD]
    assert state[NAME]['applied'] == state[NAME]['desired'] and not state[NAME]['error']


def test_recovery_during_public_check_ignores_failure_from_previous_forwarding_period(verified):
    h, hub, checks, key, call, _, sync = verified
    registry = h['load_tunnels']()
    registry['gateways'][OLD]['progress']['gateway_applied_at'] -= 10
    h['save_tunnels'](registry)

    def outage(*args, **kwargs):
        for ready in (False, True):
            call('tunnel_sync', key=key, wireguard_key='A' * 43 + '=', forwarding_ready=ready)
        return {'endpoint_tls': False}

    checks.side_effect = outage
    state = sync()[OLD]
    assert not state['error'] and 'probe_retry' not in state


def test_stale_heartbeat_while_probing_cannot_publish_new_domain(verified):
    h, hub, checks, _, call, _, sync = verified
    active = call('tunnel_status', gateway=OLD)['applied']
    call('tunnel_domain', gateway=OLD, domain=NAME, expected=active['id'])

    def timeout(*args, **kwargs):
        registry = h['load_tunnels']()
        registry['gateways'][OLD]['last_seen'] = int(time.time()) - 90
        h['save_tunnels'](registry)
        return {'endpoint_tls': True}

    checks.side_effect = timeout
    state = sync()[OLD]
    assert state['applied'] == active and state['desired']['domain'] == NAME
    assert not call('tunnel_policy')['gateways'][0]['ready']
