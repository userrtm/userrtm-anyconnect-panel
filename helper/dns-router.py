#!/usr/bin/python3 -I
"""Small DNS forwarder with per-domain UDP and DNS-over-HTTPS upstreams."""
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeout
from functools import lru_cache
import http.client
import ipaddress
import json
import socket
import socketserver
import ssl
import threading
import time
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

CONFIG = Path('/etc/ocserv-panel/dns-routing.json')
TIMEOUT = 4
# Try fallbacks before a typical client's retry. DoH needs time for a TLS handshake.
# Keep the full timeout when a resolver has no configured alternative.
UDP_FALLBACK_TIMEOUT = 0.75
DOH_FALLBACK_TIMEOUT = 1.5
QUERY_TIMEOUT = 7.5  # A domain rule and up to four defaults share this budget.
CLIENT_TIMEOUT = 4
UDP_WORKERS = 32
TCP_WORKERS = 16
MAX_DNS = 65535
CONFIG_LOCK = threading.Lock()


@lru_cache(maxsize=1)
def _read_config(path, revision):
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
    except ValueError:
        return None
    # Match the NAT guard's exact boolean check before opening wildcard sockets.
    if not isinstance(data, dict) or data.get('enabled') is not True:
        return None
    try:
        data['_routes'] = route_index(data)
    except (AttributeError, TypeError):
        return None
    return data


def load_config():
    with CONFIG_LOCK:
        stat = CONFIG.stat()
        revision = (stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns)
        data = _read_config(CONFIG, revision)
    if data is None:
        raise RuntimeError('DNS routing is disabled.')
    return data


def question(packet):
    if len(packet) < 17 or packet[4:6] != b'\x00\x01':
        raise ValueError('Invalid DNS question count')
    offset = 12
    labels = []
    while offset < len(packet):
        length = packet[offset]
        offset += 1
        if length == 0:
            break
        if length & 0xC0 or length > 63 or offset + length > len(packet):
            raise ValueError('Invalid DNS name')
        labels.append(packet[offset:offset + length].decode('ascii').lower())
        offset += length
    if not labels or offset > 12 + 255 or offset + 4 > len(packet):
        raise ValueError('Invalid DNS question')
    return '.'.join(labels), offset + 4


def query_name(packet):
    return question(packet)[0]


def route_index(config):
    # At most 3,000 suffixes. Normalize once per revision, not once per query.
    routes = {}
    for rule in config.get('rules', []):
        for domain in rule.get('domains', []):
            routes.setdefault(domain.lower().strip('.'), rule.get('upstream'))
    return routes


def upstreams_for(name, config):
    routes = config['_routes'] if '_routes' in config else route_index(config)
    while name and name not in routes:
        name = name.partition('.')[2]
    selected = routes.get(name)
    defaults = config.get('default_upstreams', ['1.1.1.1'])
    ordered = ([selected] if selected else []) + defaults
    return list(dict.fromkeys(ordered))


class BoundedPool:
    """Bound both active workers and outstanding submissions, including timed-out calls."""

    def __init__(self, limit):
        self.slots = threading.BoundedSemaphore(limit)
        self.executor = ThreadPoolExecutor(max_workers=limit)

    def submit(self, func, *args):
        if not self.slots.acquire(blocking=False):
            raise BlockingIOError('DNS workers busy')
        try:
            future = self.executor.submit(func, *args)
        except Exception:
            self.slots.release()
            raise
        future.add_done_callback(lambda _: self.slots.release())
        return future


# urllib socket timeouts alone cannot bound getaddrinfo() or a trickling server.
# Do not let a stuck HTTPS endpoint exhaust the two client pools.
DOH_POOL = BoundedPool(16)


def remaining(deadline):
    seconds = deadline - time.monotonic()
    if seconds <= 0:
        raise TimeoutError('DNS deadline expired')
    return seconds


def read_exact(sock, size, deadline):
    data = bytearray()
    while len(data) < size:
        sock.settimeout(remaining(deadline))
        chunk = sock.recv(size - len(data))
        if not chunk:
            raise OSError('Incomplete DNS frame')
        data.extend(chunk)
    return bytes(data)


def read_frame(sock, deadline):
    size = int.from_bytes(read_exact(sock, 2, deadline), 'big')
    if size < 12:
        raise ValueError('Short DNS frame')
    return read_exact(sock, size, deadline)


def send_frame(sock, packet, deadline):
    sock.settimeout(remaining(deadline))
    sock.sendall(len(packet).to_bytes(2, 'big') + packet)


@lru_cache(maxsize=1)
def tls_context():
    return ssl.create_default_context()


def doh_request(request, timeout):
    deadline = time.monotonic() + timeout
    with urlopen(request, timeout=timeout, context=tls_context()) as response:
        length = response.headers.get('Content-Length')
        if response.status != 200 or (length is not None and not 12 <= int(length) <= MAX_DNS):
            raise OSError('Invalid DoH upstream response')
        result = bytearray()
        while len(result) <= MAX_DNS:
            remaining(deadline)
            chunk = response.read1(MAX_DNS + 1 - len(result))
            if not chunk:
                break
            result.extend(chunk)
        if len(result) > MAX_DNS or (length is not None and len(result) != int(length)):
            raise OSError('Invalid DoH response length')
        return bytes(result)


def check_response(result, packet, name):
    if (len(result) < 12 or result[:2] != packet[:2] or not result[2] & 0x80
            or (result[2] ^ packet[2]) & 0x78):
        raise OSError('Unmatched DNS response')
    if result[2] & 2:
        # Even the question can be incomplete. Never deliver this payload.
        return
    offset = 12
    if result[4:6] != b'\x00\x00':
        actual, offset = question(result)
        if actual != name or result[offset - 4:offset] != packet[offset - 4:offset]:
            raise OSError('Unmatched DNS response question')
    elif not result[3] & 15:
        raise OSError('Missing DNS response question')

    # A missing TC flag or a complete transport frame need not mean complete
    # DNS records. Check wire lengths without following compression pointers.
    for count_at in (6, 8, 10):
        for _ in range(int.from_bytes(result[count_at:count_at + 2], 'big')):
            while offset < len(result):
                size = result[offset]
                offset += 1
                if size == 0:
                    break
                if size & 0xC0 == 0xC0:
                    offset += 1
                    break
                if size > 63:
                    raise OSError('Invalid DNS record name')
                offset += size
            if offset + 10 > len(result):
                raise OSError('Short DNS record')
            offset += 10 + int.from_bytes(result[offset + 8:offset + 10], 'big')
            if offset > len(result):
                raise OSError('Short DNS data')


def forward(packet, name, upstream, *, has_fallback=False, deadline=None):
    if deadline is None:
        deadline = time.monotonic() + QUERY_TIMEOUT
    try:
        address = ipaddress.ip_address(upstream)
    except ValueError:
        parsed = urlsplit(upstream)
        if parsed.scheme != 'https' or not parsed.hostname or parsed.username or parsed.password:
            raise ValueError('Unsupported upstream')
        request = Request(upstream, data=packet, method='POST', headers={
            'Content-Type': 'application/dns-message',
            'Accept': 'application/dns-message',
            'User-Agent': 'UserrTM-DNS-Router/1.8',
        })
        timeout = min(DOH_FALLBACK_TIMEOUT if has_fallback else TIMEOUT, remaining(deadline))
        try:
            result = DOH_POOL.submit(doh_request, request, timeout).result(timeout)
        except FutureTimeout as exc:
            raise TimeoutError('DoH deadline expired') from exc
    else:
        family = socket.AF_INET6 if address.version == 6 else socket.AF_INET
        target = (str(address), 53)
        timeout = min(UDP_FALLBACK_TIMEOUT if has_fallback else TIMEOUT, remaining(deadline))
        attempt = min(deadline, time.monotonic() + timeout)
        with socket.socket(family, socket.SOCK_DGRAM) as sock:
            sock.settimeout(timeout)
            sock.connect(target)
            sock.settimeout(remaining(attempt))
            sock.sendall(packet)
            sock.settimeout(remaining(attempt))
            result = sock.recv(MAX_DNS)
        if len(result) >= 12 and result[2] & 2:
            check_response(result, packet, name)
            with socket.socket(family, socket.SOCK_STREAM) as sock:
                sock.settimeout(remaining(attempt))
                sock.connect(target)
                send_frame(sock, packet, attempt)
                result = read_frame(sock, attempt)
    check_response(result, packet, name)
    if result[2] & 2:
        raise OSError('Truncated DNS response')
    return result


def servfail(packet):
    if len(packet) < 12:
        return b''
    flags = int.from_bytes(packet[2:4], 'big')
    return packet[:2] + ((flags | 0x8000 | 0x0080) & 0xFFF0 | 0x0002).to_bytes(2, 'big') + packet[4:]


def udp_reply(packet, result):
    if len(result) <= 512:
        return result
    _, end = question(packet)
    limit = 512
    # EDNS(0) OPT in a standard question. Otherwise use the legacy UDP limit.
    if (packet[6:10] == bytes(4) and packet[10:12] != bytes(2)
            and len(packet) >= end + 11 and packet[end:end + 3] == b'\x00\x00\x29'):
        limit = max(limit, min(65507, int.from_bytes(packet[end + 3:end + 5], 'big')))
    if len(result) <= limit:
        return result
    # Ask the client to retry over TCP instead of emitting a cut DNS record.
    return result[:2] + bytes([result[2] | 2]) + result[3:4] + packet[4:6] + bytes(6) + packet[12:end]


class BoundedServer:
    allow_reuse_address = True

    def __init__(self, *args, **kwargs):
        # TCPServer closes itself on bind failure, so initialize the pool first.
        self.workers = BoundedPool(UDP_WORKERS if self.socket_type == socket.SOCK_DGRAM else TCP_WORKERS)
        super().__init__(*args, **kwargs)

    def process_request(self, request, client_address):
        try:
            self.workers.submit(self.process_request_thread, request, client_address)
        except BlockingIOError:
            if self.socket_type == socket.SOCK_DGRAM:
                packet, sock = request
                if 12 <= len(packet) <= 512:
                    sock.sendto(servfail(packet), client_address)
            self.shutdown_request(request)

    def server_close(self):
        super().server_close()
        self.workers.executor.shutdown(wait=False)

    def handle_packet(self, packet):
        deadline = time.monotonic() + QUERY_TIMEOUT
        try:
            name = query_name(packet)
            upstreams = upstreams_for(name, load_config())
            for index, upstream in enumerate(upstreams):
                try:
                    return forward(packet, name, upstream, has_fallback=index + 1 < len(upstreams),
                                   deadline=deadline)
                except (OSError, ValueError, http.client.HTTPException):
                    continue
        except (OSError, ValueError, KeyError, TypeError, RuntimeError, http.client.HTTPException):
            pass
        return servfail(packet)


class UDPServer(BoundedServer, socketserver.ThreadingUDPServer):
    max_packet_size = MAX_DNS


class UDPHandler(socketserver.BaseRequestHandler):
    def handle(self):
        packet, sock = self.request
        try:
            sock.sendto(udp_reply(packet, self.server.handle_packet(packet)), self.client_address)
        except (OSError, ValueError):
            return


class TCPServer(BoundedServer, socketserver.ThreadingTCPServer):
    pass


class TCPHandler(socketserver.BaseRequestHandler):
    def handle(self):
        try:
            packet = read_frame(self.request, time.monotonic() + CLIENT_TIMEOUT)
            result = self.server.handle_packet(packet)
            send_frame(self.request, result, time.monotonic() + CLIENT_TIMEOUT)
        except (OSError, ValueError):
            return


def main():
    try:
        load_config()
    except (OSError, RuntimeError, ValueError, TypeError):
        # The unit is enabled during installation so an opted-in DNS router
        # comes back after reboot; when the feature is off, exit cleanly.
        return
    servers = [UDPServer(('0.0.0.0', 5353), UDPHandler), TCPServer(('0.0.0.0', 5353), TCPHandler)]
    threads = [threading.Thread(target=server.serve_forever, kwargs={'poll_interval': 0.5}, daemon=True)
               for server in servers]
    try:
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
    finally:
        for server in servers:
            server.server_close()


if __name__ == '__main__':
    main()
