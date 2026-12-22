"""Manual TCP/TLS timings use only the original probe's attempts."""
import socket
import ssl
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock

import pytest

from test_gateway_reload import OLD, hub_config


IP = '8.8.8.8'
GATEWAY = {'applied': {'domain': OLD}, 'public_ip': IP}


@pytest.fixture
def probe(hub_config):
    helper, _ = hub_config
    clock = [100.0]

    def advance(seconds):
        clock[0] += seconds

    def resolve(*args, **kwargs):
        advance(2)  # DNS time must stay out of the TCP/TLS measurement.
        return [(socket.AF_INET, None, None, None, (IP, 80))]

    def dial(address, port, timeout, *, small_segments):
        assert (address, port) == (IP, 443)
        advance(0.025)
        return MagicMock()

    helper['time'] = SimpleNamespace(monotonic=lambda: clock[0], sleep=advance)
    helper['socket'] = SimpleNamespace(getaddrinfo=resolve, SOCK_STREAM=socket.SOCK_STREAM)
    context = MagicMock()
    helper['ssl'] = SimpleNamespace(create_default_context=lambda: context,
                                    SSLCertVerificationError=ssl.SSLCertVerificationError, HAS_ALPN=True)
    helper['gateway_probe_socket'] = Mock(side_effect=dial)
    return helper, context, advance


@pytest.mark.parametrize('outcomes,elapsed,error', [
    ([(0.05, None)], 75, None),
    ([(4.5, TimeoutError), (0.05, None)], 4800, None),
    ([(4.5, TimeoutError), (6.0, TimeoutError)], 10750, 'public_timeout'),
    ([(0.05, ssl.SSLCertVerificationError)], 75, 'public_tls'),
])
def test_manual_probe_counts_only_actual_attempts(probe, outcomes, elapsed, error):
    helper, context, advance = probe
    replies = iter(outcomes)

    def handshake(connection, server_hostname):
        assert server_hostname == OLD
        delay, failure = next(replies)
        advance(delay)
        if failure:
            raise failure()
        return MagicMock()

    context.wrap_socket.side_effect = handshake
    result = helper['gateway_endpoint_checks'](OLD, GATEWAY)
    assert result['endpoint_tls'] is (error is None)
    assert result.get('endpoint_error') == error
    assert result['gateway_probe_ms'] == elapsed
    assert result['gateway_probe_attempts'] == len(outcomes) == helper['gateway_probe_socket'].call_count
    assert context.wrap_socket.call_count == len(outcomes)


def test_budget_exhaustion_after_tcp_failure_does_not_count_an_unused_retry(probe):
    helper, context, advance = probe

    def fail(*args, **kwargs):
        advance(11.9)
        raise TimeoutError

    helper['gateway_probe_socket'].side_effect = fail
    result = helper['gateway_endpoint_checks'](OLD, GATEWAY)
    assert not result['endpoint_tcp'] and not result['endpoint_tls']
    assert result['gateway_probe_attempts'] == helper['gateway_probe_socket'].call_count == 1
    context.wrap_socket.assert_not_called()


def test_no_timings_for_dns_mismatch_or_timer_probes(probe):
    helper, context, _ = probe
    assert helper['gateway_endpoint_checks'](OLD, dict(GATEWAY, public_ip='1.1.1.1')) == {
        'endpoint_dns': False, 'endpoint_tcp': None, 'endpoint_tls': None}
    helper['gateway_probe_socket'].assert_not_called()
    assert helper['public_endpoint_checks'](OLD, 443, ipv4_only=True, verified_ipv4=IP) == {
        'endpoint_dns': True, 'endpoint_tcp': True, 'endpoint_tls': True}
    assert context.wrap_socket.call_count == 1
