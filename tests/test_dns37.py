"""Loopback-only DNS tests. No system resolver, firewall or VPN changes."""
import json
import socket
import time
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from test_restore_integration import load_module

QUERY = (b'\x11\x22\x01\x00\x00\x01' + bytes(6)
         + b'\x03www\x07example\x03com\x00\x00\x01\x00\x01')
FIRST, SECOND = '192.0.2.1', '192.0.2.2'


@pytest.fixture
def router(tmp_path):
    module = load_module('router37', 'helper/dns-router.py')
    module.CONFIG = tmp_path / 'dns-routing.json'
    module.CONFIG.write_text(json.dumps({
        'enabled': True, 'default_upstreams': [SECOND, FIRST],
        'rules': [{'domains': ['com'], 'upstream': SECOND},
                  {'domains': ['example.com'], 'upstream': FIRST}],
    }))
    return module


@pytest.fixture
def helper(tmp_path):
    module = load_module('helper37', 'helper/ocserv-panel-helper')
    module.CONFIG = tmp_path / 'ocserv.conf'
    module.CONFIG_LOCK = tmp_path / 'config.lock'
    module.DNS_ROUTING = tmp_path / 'dns-routing.json'
    module.run = Mock(return_value=SimpleNamespace(returncode=0))
    module.public_endpoint_checks = Mock(return_value={'endpoint_tls': True})
    return module


@pytest.fixture
def resolvers(monkeypatch):
    original = socket.socket.connect
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as first, \
            socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as second:
        for sock in (first, second):
            sock.bind(('127.0.0.1', 0))
            sock.settimeout(3)
        requests = []

        def loopback(sock, destination):
            host, port = destination
            assert port == 53
            server = {FIRST: first, SECOND: second}[host]
            requests.append((host, sock.gettimeout()))
            original(sock, server.getsockname())

        monkeypatch.setattr(socket.socket, 'connect', loopback)
        yield first, second, requests


def reply(server, *, negative=False):
    packet, sender = server.recvfrom(1024)
    if negative:
        response = packet[:2] + b'\x81\x83' + packet[4:]
    else:
        response = (packet[:2] + b'\x81\x80\x00\x01\x00\x01' + packet[8:]
                    + b'\xc0\x0c\x00\x01\x00\x01\x00\x00\x00\x3c\x00\x04\xc0\x00\x02\x01')
    server.sendto(response, sender)
    return response


def test_silent_rule_uses_next_configured_resolver_promptly(router, resolvers):
    first, second, requests = resolvers
    with ThreadPoolExecutor(max_workers=1) as pool:
        sent = pool.submit(reply, second)
        start = time.monotonic()
        result = router.UDPServer.handle_packet(None, QUERY)
        elapsed = time.monotonic() - start
    assert result == sent.result()
    assert first.recvfrom(1024)[0] == QUERY
    assert requests == [(FIRST, 0.75), (SECOND, 4)]
    assert 0.6 <= elapsed < 2.5


@pytest.mark.parametrize('negative', [True, False])
def test_preferred_answer_is_not_shared_with_fallback(router, resolvers, negative):
    first, _, requests = resolvers
    with ThreadPoolExecutor(max_workers=1) as pool:
        sent = pool.submit(reply, first, negative=negative)
        result = router.TCPServer.handle_packet(None, QUERY)
    assert result == sent.result()
    assert requests == [(FIRST, 0.75)]


def test_doh_timeout_and_single_resolver_budget(router):
    url = 'https://dns.example.com/dns-query'
    router.urlopen = Mock(side_effect=TimeoutError())
    for has_fallback, expected in ((True, 1.5), (False, 4)):
        with pytest.raises(TimeoutError):
            router.forward(QUERY, 'www.example.com', url, has_fallback=has_fallback)
        assert router.urlopen.call_args.kwargs['timeout'] == expected


@pytest.mark.parametrize('bad_reply', [
    QUERY,  # Query reflected instead of a response
    b'\x11\x33\x81\x83' + QUERY[4:],  # Wrong transaction
    QUERY[:2] + b'\x81\x83' + QUERY[4:].replace(b'www', b'abc'),
])
def test_unrelated_reply_is_not_returned(router, resolvers, bad_reply):
    first, second, requests = resolvers

    def mismatch():
        _, peer = first.recvfrom(1024)
        first.sendto(bad_reply, peer)

    with ThreadPoolExecutor(max_workers=2) as pool:
        rejected = pool.submit(mismatch)
        sent = pool.submit(reply, second)
        result = router.UDPServer.handle_packet(None, QUERY)
    rejected.result()
    assert result == sent.result()
    assert requests == [(FIRST, 0.75), (SECOND, 4)]


def test_diagnostics_measure_server_dns_and_keep_order(helper, resolvers):
    first, second, _ = resolvers
    with ThreadPoolExecutor(max_workers=2) as pool:
        pool.submit(reply, first, negative=True)
        pool.submit(reply, second)
        result = helper.check_connectivity(f'dns = {FIRST}\ndns = {SECOND}\n')
    assert result['dns'] and result['https']
    failed, ok = result['dns_resolvers']
    assert failed == {'address': FIRST, 'ok': False, 'latency_ms': None}
    assert ok['address'] == SECOND and ok['ok'] and 0 <= ok['latency_ms'] < 2000


def test_tunnel_exit_reuses_only_selected_media_probe(helper):
    content = f'dns = {FIRST}\n[vhost:entry.example.com]\ndns = {SECOND}\n'
    helper.responds_to_dns = Mock(return_value=True)
    checks = helper.check_whatsapp_media(content, 'entry.example.com')
    helper.responds_to_dns.assert_called_once_with(SECOND, helper.WHATSAPP_MEDIA_HOST)
    resolver, = checks['dns_resolvers']
    assert resolver['address'] == SECOND and resolver['latency_ms'] >= 0
    assert checks['whatsapp_dns'] and checks['whatsapp_tls']
    assert 'dns_resolvers' not in helper.check_whatsapp_media(content)


def test_smart_dns_vpn_only_address_is_not_probed_or_replaced(helper):
    content = 'dns = 10.1.0.1\n'
    helper.CONFIG.write_text(content)
    saved = json.dumps({'enabled': True, 'client_dns': '10.1.0.1',
                        'default_upstreams': ['https://dns.example.com/dns-query']})
    helper.DNS_ROUTING.write_text(saved)
    helper.responds_to_dns = Mock(side_effect=AssertionError('unexpected DNS query'))
    result = helper.check_connectivity(content)
    assert result['dns'] is None
    assert result['dns_resolvers'] == [{'address': '10.1.0.1', 'ok': None, 'smart': True, 'latency_ms': None}]
    assert helper.check_whatsapp_media(content)['whatsapp_dns'] is None
    for op in ('repair_dns', 'repair_whatsapp_dns'):
        with pytest.raises(RuntimeError, match='Smart DNS'):
            helper.action({'op': op})
    assert helper.CONFIG.read_text() == content
    assert helper.DNS_ROUTING.read_text() == saved
    helper.responds_to_dns.assert_not_called()


def test_smart_dns_enabled_while_repair_is_running(helper):
    content = f'dns = {FIRST}\n'
    helper.CONFIG.write_text(content)
    saved = json.dumps({'enabled': True, 'client_dns': '10.1.0.1'})

    def change_during_probe(current, probe):
        helper.DNS_ROUTING.write_text(saved)
        return [SECOND]

    helper.repair_resolvers = change_during_probe
    with pytest.raises(RuntimeError, match='Smart DNS'):
        helper.action({'op': 'repair_dns'})
    assert helper.DNS_ROUTING.read_text() == saved
    assert helper.CONFIG.read_text() == content


def test_smart_dns_writer_cannot_overlap_configuration_repairs(helper):
    import fcntl
    helper.save_dns_routing = Mock(return_value={'enabled': True})
    with helper.CONFIG_LOCK.open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        with pytest.raises(RuntimeError, match='Another panel operation'):
            helper.action({'op': 'save_dns_routing'})
        helper.save_dns_routing.assert_not_called()
    assert helper.action({'op': 'save_dns_routing'}) == {'enabled': True}
