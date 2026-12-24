"""Use the real hub timer against a local resolver double. No network traffic."""
import json
import socket
import time
from unittest.mock import Mock, call

import pytest

from test_gateway_reload import load, NAME, OLD, hub_config
from test_hub_health36 import verified
from test_monitor_hub53 import OK, sample
from test_probe_cadence47 import stable


def records(*addresses):
    return [(socket.AF_INET6 if ':' in address else socket.AF_INET,
             socket.SOCK_STREAM, socket.IPPROTO_TCP, '', (address, 80)) for address in addresses]


@pytest.fixture
def lookup(stable, monkeypatch):
    h, hub, checks, _, _, _, _ = stable
    hub['dns_matches'] = load('scripts/tunnel-hub.py', 'dns_matches')['dns_matches']
    resolver = Mock()
    monkeypatch.setattr(socket, 'getaddrinfo', resolver)
    h['record_vpn_health'] = Mock(return_value=False)
    checks.return_value = OK
    return resolver


@pytest.mark.parametrize('reply,reason', [
    (socket.gaierror(socket.EAI_NONAME, 'private'), 'not_found'),
    (socket.gaierror(socket.EAI_AGAIN, 'private'), 'temporary'),
    (socket.gaierror(socket.EAI_FAIL, 'private'), 'resolver'),
    (socket.gaierror('private'), 'resolver'),
    (TimeoutError('private'), 'temporary'),
    (OSError('private'), 'resolver'),
    ([], 'empty'),
    (records('192.0.2.7'), 'ipv4_mismatch'),
    (records('8.8.8.8', '192.0.2.7'), 'multiple'),
    (records('192.0.2.7', '192.0.2.8'), 'multiple'),
    (records('2001:db8::1'), 'ipv6'),
    (records('8.8.8.8', '2001:db8::1'), 'ipv6'),
])
def test_same_single_lookup_gates_tls_and_reports_only_a_reason(stable, lookup, reply, reason):
    h, hub, checks, _, action, _, _ = stable
    lookup.side_effect = [reply]
    before = h['CONFIG'].read_bytes()
    hub['timer_sync'](h)
    lookup.assert_called_once_with(OLD, 80, type=socket.SOCK_STREAM)
    checks.assert_not_called()
    h['record_vpn_health'].assert_called_once_with([dict(sample(error='dns'), dns_reason=reason)])
    assert not action('tunnel_policy')['gateways'][0]['ready']
    assert h['CONFIG'].read_bytes() == before
    assert 'dns_reason' not in json.dumps(h['load_tunnels']())


def test_error_does_not_follow_the_next_successful_resolution(stable, lookup):
    h, hub, checks, _, action, _, _ = stable
    lookup.side_effect = [records('8.8.8.8', '2001:db8::2'), records('8.8.8.8', '8.8.8.8')]
    hub['timer_sync'](h)
    hub['timer_sync'](h)
    assert lookup.call_count == 2
    checks.assert_called_once_with(OLD, 443, ipv4_only=True, verified_ipv4='8.8.8.8', measure=True)
    assert action('tunnel_policy')['gateways'][0]['ready']
    assert h['record_vpn_health'].call_args_list == [
        call([dict(sample(error='dns'), dns_reason='ipv6')]),
        call([sample(ms=81, attempts=1, expires=1900000000)]),
    ]


def test_independent_gateways_do_not_share_reasons(verified, lookup):
    h, hub, checks, _, _, enroll, _ = verified
    enroll(NAME, '1.1.1.1', 'B')
    lookup.side_effect = lambda name, *a, **kw: records('192.0.2.15') if name == NAME else []
    hub['timer_sync'](h)
    assert lookup.call_count == 2
    checks.assert_not_called()
    assert {s['gateway']: s['dns_reason'] for s in h['record_vpn_health'].call_args.args[0]} == {
        OLD: 'empty', NAME: 'ipv4_mismatch',
    }


@pytest.mark.parametrize('change', ['stale', 'replacement'])
def test_unusable_observations_cannot_attach_old_dns_reasons(stable, lookup, change):
    h, hub, *_ = stable
    lookup.return_value = records('192.0.2.1')
    observations = {}
    hub['synchronize_hub'](h, observations=observations)
    registry = h['load_tunnels']()
    old = registry['gateways'][OLD]
    if change == 'stale':
        old['last_seen'] = int(time.time()) - 90
    else:
        old['progress']['forwarding_id'] = 'e' * 16
    h['save_tunnels'](registry)
    assert hub['timer_samples'](h, observations) == ([sample(error='stale')] if change == 'stale' else [])


def test_legacy_dns_consumer_still_gets_boolean_only(stable, lookup):
    _, hub, *_ = stable
    lookup.side_effect = [records('8.8.8.8'), records('8.8.8.8', '1.1.1.1')]
    assert hub['dns_matches'](OLD, '8.8.8.8') is True
    assert hub['dns_matches'](OLD, '8.8.8.8') is False


def test_nodata_and_reused_measurement(stable, lookup):
    _, hub, *_ = stable
    no_data = getattr(socket, 'EAI_NODATA', None)
    reply = socket.gaierror(no_data, 'private') if no_data not in (None, socket.EAI_NONAME) else []
    lookup.side_effect = [reply, records('8.8.8.8')]
    measurement = {}
    assert not hub['dns_matches'](OLD, '8.8.8.8', measurement)
    assert measurement == {'dns_reason': 'empty'}
    assert hub['dns_matches'](OLD, '8.8.8.8', measurement)
    assert not measurement
