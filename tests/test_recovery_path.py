"""One real panel fixture, no real network or privileged changes."""
import socket
import ssl
import time
from unittest.mock import Mock, call, patch

import pytest

from test_gateway_reload import OLD, NAME, hub_config, load, service_calls
from test_hub_health36 import verified


@pytest.fixture
def scenario(verified):
    helper, hub, checks, key, submit, _, _ = verified
    runner = load('scripts/gateway-recovery.py', 'diagnose')
    hub['local_tls_status'] = Mock(return_value='ok')
    hub['gateway_banned'] = Mock(return_value=False)
    runner['command'] = Mock(side_effect=AssertionError('unexpected process'))
    runner['set_trial'] = Mock()
    runner['remove_trial'] = Mock()
    runner['active_trial'] = Mock(side_effect=[False, True])
    runner['attempt'] = Mock(side_effect=['TLS_TIMEOUT', 'OK'] * 2 + ['OK'])
    return helper, hub, runner


@pytest.mark.parametrize('outcomes,expected', [
    (['OK'], 'NORMAL_OK'), (['CERT'], 'CERT'), (['TLS_ERROR'], 'TLS_ERROR'),
    (['TCP_TIMEOUT'], 'TCP_TIMEOUT'), (['TLS_TIMEOUT', 'CERT'], 'REDUCED_CERT'),
    (['TLS_TIMEOUT', 'TLS_TIMEOUT'], 'REDUCED_TLS_TIMEOUT'),
    (['TLS_TIMEOUT', 'OK', 'OK'], 'INTERMITTENT'),
    (['TLS_TIMEOUT', 'OK', 'TLS_TIMEOUT', 'MSS_UNAVAILABLE'], 'REDUCED_MSS_UNAVAILABLE'),
])
def test_unproven_case_is_read_only(scenario, outcomes, expected):
    h, hub, runner = scenario
    runner['attempt'].side_effect = outcomes
    assert runner['diagnose'](h, hub, OLD, 'trial') == expected
    runner['set_trial'].assert_not_called()
    runner['remove_trial'].assert_not_called()
    assert not service_calls(hub)


@pytest.mark.parametrize('mode,expected', [('check', 'SIZE_SENSITIVE'), ('trial', 'TRIAL_OK'), ('undo', 'UNDO_OK')])
def test_trial_requires_two_pairs_plus_final_confirmation(scenario, mode, expected):
    h, hub, runner = scenario
    files = [h[name] for name in ('CONFIG', 'TUNNEL', 'META', 'HUB_CONFIG', 'PASSWD')]
    initial = [p.read_bytes() for p in files]
    assert runner['diagnose'](h, hub, OLD, mode) == expected
    calls = [call(h, OLD, '8.8.8.8', small) for small in (False, True)] * 2
    if mode == 'trial':
        runner['set_trial'].assert_called_once_with('10.78.0.2', 443, 600)
        calls += calls[:1]
    else:
        runner['set_trial'].assert_not_called()
    if mode == 'undo':
        runner['remove_trial'].assert_called_once_with('10.78.0.2', 443)
        calls = []
    else:
        runner['remove_trial'].assert_not_called()
    assert runner['attempt'].call_args_list == calls
    assert [p.read_bytes() for p in files] == initial
    assert not service_calls(hub)


@pytest.mark.parametrize('final', ['CERT', 'TCP_TIMEOUT', 'TLS_TIMEOUT', OSError()])
def test_trial_reverts_on_failed_verification(scenario, final):
    h, hub, runner = scenario
    runner['attempt'].side_effect = ['TLS_TIMEOUT', 'OK'] * 2 + [final]
    if isinstance(final, OSError):
        with pytest.raises(OSError):
            runner['diagnose'](h, hub, OLD, 'trial')
    else:
        assert runner['diagnose'](h, hub, OLD, 'trial') == 'RECHECK_FAILED'
    runner['remove_trial'].assert_called_once_with('10.78.0.2', 443)


@pytest.mark.parametrize('cause,expected', [('local', 'LOCAL_CERT'), ('banned', 'PEER_BANNED'),
                                              ('dns', 'DNS_MISMATCH'), ('stale', 'GATEWAY_CHANGED'),
                                              ('active', 'TRIAL_ACTIVE')])
def test_guard_before_opening_public_socket(scenario, cause, expected):
    h, hub, runner = scenario
    if cause == 'local':
        hub['local_tls_status'].return_value = 'cert'
    elif cause == 'banned':
        hub['gateway_banned'].return_value = True
    elif cause == 'dns':
        hub['dns_matches'] = lambda *_: False
    elif cause == 'active':
        runner['active_trial'] = Mock(return_value=True)
    else:
        registry = h['load_tunnels']()
        registry['gateways'][OLD]['last_seen'] = int(time.time()) - 90
        h['save_tunnels'](registry)
    assert runner['diagnose'](h, hub, OLD, 'trial') == expected
    runner['attempt'].assert_not_called()
    runner['set_trial'].assert_not_called()


def test_no_arbitrary_hostname_or_changed_peer(scenario):
    h, hub, runner = scenario
    with pytest.raises(ValueError):
        runner['diagnose'](h, hub, NAME, 'trial')
    runner['attempt'].assert_not_called()

    def change(*args):
        if runner['attempt'].call_count == 4:
            registry = h['load_tunnels']()
            registry['gateways'][OLD]['progress']['forwarding_id'] = 'another'
            h['save_tunnels'](registry)
        return 'OK' if args[-1] else 'TLS_TIMEOUT'

    runner['attempt'].side_effect = change
    assert runner['diagnose'](h, hub, OLD, 'trial') == 'GATEWAY_CHANGED'
    runner['set_trial'].assert_not_called()


def test_same_sni_and_protocol_on_both_attempts(verified):
    h, _, *_ = verified
    attempt = load('scripts/gateway-recovery.py', 'attempt')['attempt']
    with patch.object(socket, 'create_connection'), patch.object(socket, 'socket') as reduced, \
            patch.object(ssl, 'create_default_context') as ctx:
        raw = reduced.return_value.__enter__.return_value
        raw.getsockopt.return_value = 1148
        for small in (False, True):
            assert attempt(h, OLD, '8.8.8.8', small) == 'OK'
        ctx.return_value.set_alpn_protocols.assert_not_called()
        assert [c.kwargs['server_hostname'] for c in ctx.return_value.wrap_socket.call_args_list] == [OLD, OLD]
        raw.setsockopt.assert_called_once_with(socket.IPPROTO_TCP, socket.TCP_MAXSEG, 1160)
        raw.getsockopt.return_value = 1400
        assert attempt(h, OLD, '8.8.8.8', True) == 'MSS_UNAVAILABLE'
        ctx.return_value.wrap_socket.side_effect = ssl.SSLCertVerificationError('bad')
        assert attempt(h, OLD, '8.8.8.8', False) == 'CERT'
