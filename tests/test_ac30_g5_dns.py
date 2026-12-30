"""Only loopback sockets and synthetic DNS messages. No public lookups."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import io
import json
from pathlib import Path
import socket
import threading
import time
from unittest.mock import Mock

import pytest

from test_restore_integration import load_module

LOCAL = ('127.0.0.1', 0)
PRIMARY, SECONDARY = '192.0.2.1', '192.0.2.2'
DOH = 'https://dns.example.test/dns-query'
QUESTION = b'\x03www\x07example\x04test\x00\x00\x10\x00\x01'
QUERY = b'\x0a\x01\x01\x00\x00\x01' + bytes(6) + QUESTION
TC = QUERY[:2] + b'\x83\x80' + QUERY[4:]


def answer(records=1):
    rr = b'\xc0\x0c\x00\x10\x00\x01\x00\x00\x00\x3c\x00\xfb\xfa' + b'x' * 250
    return QUERY[:2] + b'\x81\x80\x00\x01' + records.to_bytes(2, 'big') + bytes(4) + QUESTION + rr * records


def frame(packet):
    return len(packet).to_bytes(2, 'big') + packet


def configure(router, *upstreams):
    router.CONFIG.write_text(json.dumps({'enabled': True, 'default_upstreams': upstreams}))


@pytest.fixture
def router(tmp_path):
    module = load_module('g5_dns', 'helper/dns-router.py')
    module.CONFIG = tmp_path / 'dns.json'
    configure(module, PRIMARY)
    return module


@contextmanager
def listener(router, tcp):
    server, handler = (router.TCPServer, router.TCPHandler) if tcp else (router.UDPServer, router.UDPHandler)
    with server(LOCAL, handler) as service:
        thread = threading.Thread(target=service.serve_forever, args=(.01,), daemon=True)
        thread.start()
        try:
            yield service.server_address
        finally:
            service.shutdown()
            thread.join()


@pytest.fixture
def upstreams(monkeypatch):
    connect = socket.socket.connect
    with socket.socket(type=socket.SOCK_DGRAM) as udp, socket.socket() as tcp, \
            socket.socket(type=socket.SOCK_DGRAM) as other:
        for sock in (udp, tcp, other):
            sock.bind(LOCAL)
            sock.settimeout(1)
        tcp.listen()

        def local(sock, target):
            if target[1] == 53:
                assert target[0] in (PRIMARY, SECONDARY)
                peer = other if target[0] == SECONDARY else tcp if sock.type == socket.SOCK_STREAM else udp
                target = peer.getsockname()
            assert target[0] == '127.0.0.1'
            connect(sock, target)

        monkeypatch.setattr(socket.socket, 'connect', local)
        yield udp, tcp, other


def reply(udp, packet):
    query, peer = udp.recvfrom(65535)
    udp.sendto(packet, peer)
    return query


def exact(sock, size):
    data = b''
    while len(data) < size:
        part = sock.recv(size - len(data))
        assert part, 'unexpected EOF'
        data += part
    return data


def truncated_then_tcp(udp, tcp, response, tc=TC):
    assert reply(udp, tc) == QUERY
    with tcp.accept()[0] as peer:
        peer.settimeout(1)
        assert exact(peer, len(frame(QUERY))) == frame(QUERY)
        for part in (response[:1], response[1:12], response[12:]):
            peer.sendall(part)
            time.sleep(.005)


@pytest.mark.parametrize('tc', [TC, TC[:12]])
def test_tcp_client_and_udp_truncation_retry_preserve_full_frame(router, upstreams, tc):
    udp, tcp, _ = upstreams
    expected = frame(answer(40))
    with listener(router, True) as addr, socket.create_connection(addr, timeout=1.5) as client, \
            ThreadPoolExecutor(1) as pool:
        sent = pool.submit(truncated_then_tcp, udp, tcp, expected, tc)
        raw = frame(QUERY)
        for part in (raw[:1], raw[1:8], raw[8:]):
            client.sendall(part)
            time.sleep(.005)
        size = exact(client, 2)
        assert size + exact(client, int.from_bytes(size, 'big')) == expected
        sent.result()


@pytest.mark.parametrize('bad_frame', [b'\x01', frame(answer())[:-1], frame(TC)])
def test_bad_tcp_retry_uses_next_configured_resolver(router, upstreams, bad_frame):
    udp, tcp, other = upstreams
    configure(router, PRIMARY, SECONDARY)
    with ThreadPoolExecutor(2) as pool:
        sent = pool.submit(truncated_then_tcp, udp, tcp, bad_frame)
        last = pool.submit(reply, other, answer())
        assert router.UDPServer.handle_packet(None, QUERY) == answer()
        sent.result()
        assert last.result() == QUERY


@pytest.mark.parametrize('edns_size', [None, 1232, 8192])
def test_large_udp_reply_honours_client_limit(router, upstreams, edns_size):
    query = QUERY
    if edns_size:
        opt = b'\x00\x00\x29' + edns_size.to_bytes(2, 'big') + bytes(6)
        query = QUERY[:11] + b'\x01' + QUESTION + opt
    large = answer(24)
    with listener(router, False) as addr, socket.socket(type=socket.SOCK_DGRAM) as client, \
            ThreadPoolExecutor(1) as pool:
        sent = pool.submit(reply, upstreams[0], large)
        client.settimeout(1)
        client.sendto(query, addr)
        assert client.recv(65535) == (large if edns_size == 8192 else TC)
        assert sent.result() == query


@pytest.mark.parametrize('part', [b'\x00', frame(QUERY)[:-1]])
def test_incomplete_client_does_not_hold_worker(router, part):
    router.CLIENT_TIMEOUT = .12
    with listener(router, True) as addr, socket.create_connection(addr, timeout=.6) as client:
        client.sendall(part)
        assert client.recv(1) == b''


def test_slow_client_cannot_extend_deadline_with_each_byte(router):
    router.CLIENT_TIMEOUT = .15
    with listener(router, True) as addr, socket.create_connection(addr, timeout=.25) as client:
        client.settimeout(.04)
        for byte in frame(QUERY)[:12]:
            try:
                client.sendall(bytes([byte]))
                assert client.recv(1) == b''
                return
            except TimeoutError:
                continue
            except (BrokenPipeError, ConnectionResetError):
                return
        pytest.fail('Each byte renewed the deadline')


def test_cache_reload_on_atomic_replace_and_disable(router, monkeypatch):
    original = Path.read_text
    reads = []

    def counted(path, *args, **kwargs):
        reads.append(path)
        return original(path, *args, **kwargs)

    monkeypatch.setattr(Path, 'read_text', counted)
    with ThreadPoolExecutor(8) as pool:
        items = list(pool.map(lambda i: router.load_config()['default_upstreams'], range(300)))
    assert items == [[PRIMARY]] * 300
    assert len(reads) == 1
    updated = router.CONFIG.with_suffix('.new')
    updated.write_text(json.dumps({'enabled': True, 'default_upstreams': [SECONDARY]}))
    updated.replace(router.CONFIG)
    assert router.load_config()['default_upstreams'] == [SECONDARY]
    router.CONFIG.write_text('{"enabled":false}')
    router.forward = Mock(side_effect=AssertionError('disabled resolver'))
    assert router.UDPServer.handle_packet(None, QUERY) == router.servfail(QUERY)
    router.CONFIG.unlink()
    assert router.UDPServer.handle_packet(None, QUERY) == router.servfail(QUERY)
    router.forward.assert_not_called()


def test_large_doh_body_and_invalid_length(router):
    data = answer(32)
    for packet, expected in ((data, data), (data[:-1], router.servfail(QUERY))):
        response = io.BytesIO(packet)
        response.status = 200
        response.headers = {'Content-Length': str(len(data))}
        router.urlopen = Mock(return_value=response)
        configure(router, DOH)
        assert router.UDPServer.handle_packet(None, QUERY) == expected


def test_doh_hung_lookup_does_not_block_fallback(router, upstreams):
    configure(router, DOH, SECONDARY)
    router.DOH_FALLBACK_TIMEOUT = .08
    release = threading.Event()

    def stalled(*args, **kwargs):
        release.wait(.7)
        raise TimeoutError()

    router.urlopen = stalled
    with ThreadPoolExecutor(1) as pool:
        sent = pool.submit(reply, upstreams[2], answer())
        try:
            start = time.monotonic()
            assert router.UDPServer.handle_packet(None, QUERY) == answer()
            assert time.monotonic() - start < .5
            assert sent.result() == QUERY
        finally:
            release.set()


def test_udp_load_bounded_and_recovers(router):
    router.UDP_WORKERS = 4
    release = threading.Event()
    entered = threading.Event()
    lock = threading.Lock()
    calls = []

    def busy(packet, *args, **kwargs):
        with lock:
            calls.append(packet[:2])
            if len(calls) == 4:
                entered.set()
        release.wait(2)
        return packet[:2] + answer()[2:]

    router.forward = busy
    with listener(router, False) as addr, socket.socket(type=socket.SOCK_DGRAM) as client:
        client.settimeout(1)
        try:
            for n in range(32):
                client.sendto(n.to_bytes(2, 'big') + QUERY[2:], addr)
            assert entered.wait(1)
            busy_results = [client.recv(4096) for _ in range(28)]
            assert all(packet[3] & 15 == 2 for packet in busy_results)
            assert len(calls) == 4
        finally:
            release.set()
        results = busy_results + [client.recv(4096) for _ in range(4)]
        assert {int.from_bytes(packet[:2], 'big') for packet in results} == set(range(32))
        client.sendto(QUERY, addr)
        assert client.recv(4096) == answer()


@pytest.mark.parametrize('bad_config', ['{"enabled":1}', '{"enabled":"false"}', '[]', '{'])
def test_bad_configuration_never_opens_listeners_or_forwards(router, bad_config):
    router.load_config()
    router.CONFIG.write_text(bad_config)
    router.forward = Mock(side_effect=AssertionError('unexpected upstream'))
    assert router.UDPServer.handle_packet(None, QUERY) == router.servfail(QUERY)
    router.UDPServer = Mock(side_effect=AssertionError('unexpected bind'))
    router.main()
    router.UDPServer.assert_not_called()


def test_overloaded_tcp_closes_promptly_and_does_not_block_udp(router, upstreams):
    router.TCP_WORKERS = 2
    with listener(router, True) as addr, listener(router, False) as datagram, \
            socket.create_connection(addr, timeout=1), socket.create_connection(addr, timeout=1), \
            socket.create_connection(addr, timeout=.5) as third, \
            socket.socket(type=socket.SOCK_DGRAM) as client, ThreadPoolExecutor(1) as pool:
        assert third.recv(1) == b''
        client.settimeout(1)
        sent = pool.submit(reply, upstreams[0], answer())
        client.sendto(QUERY, datagram)
        assert client.recv(4096) == answer()
        assert sent.result() == QUERY


def test_total_chain_budget_keeps_all_stalled_requests_bounded(router):
    configure(router, DOH, DOH + '2', DOH + '3', DOH + '4')
    router.QUERY_TIMEOUT = .12
    router.DOH_FALLBACK_TIMEOUT = .08
    router.TIMEOUT = .08

    def stalled(*args, **kwargs):
        time.sleep(kwargs['timeout'])
        raise TimeoutError()

    router.urlopen = stalled
    start = time.monotonic()
    assert router.UDPServer.handle_packet(None, QUERY) == router.servfail(QUERY)
    assert time.monotonic() - start < .25


@pytest.mark.parametrize('bad', [
    answer()[:-1],  # Truncated RR data even though the TC bit was not set.
    answer()[:len(QUERY) + 1],  # Only the first byte of a compressed name.
    answer().replace(QUESTION, QUESTION[:-4] + b'\x00\x01\x00\x01'),
])
def test_bad_answer_does_not_escape_to_client(router, upstreams, bad):
    configure(router, PRIMARY, SECONDARY)
    with ThreadPoolExecutor(2) as pool:
        sent = pool.submit(reply, upstreams[0], bad)
        last = pool.submit(reply, upstreams[2], answer())
        assert router.UDPServer.handle_packet(None, QUERY) == answer()
        assert sent.result() == last.result() == QUERY


def test_bind_failure_preserves_listener_error(router):
    with socket.socket() as busy:
        busy.bind(LOCAL)
        busy.listen()
        with pytest.raises(OSError):
            router.TCPServer(busy.getsockname(), router.TCPHandler)
