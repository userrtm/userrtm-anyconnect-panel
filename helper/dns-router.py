#!/usr/bin/python3 -I
"""Small DNS forwarder with per-domain UDP and DNS-over-HTTPS upstreams."""
import http.client
import ipaddress
import json
import socket
import socketserver
import ssl
import sys
import threading
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

CONFIG = Path('/etc/ocserv-panel/dns-routing.json')
TIMEOUT = 4


def load_config():
    data = json.loads(CONFIG.read_text(encoding='utf-8'))
    if not data.get('enabled'):
        raise RuntimeError('DNS routing is disabled.')
    return data


def query_name(packet):
    if len(packet) < 17:
        raise ValueError('Short DNS packet')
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
    if not labels or offset + 4 > len(packet):
        raise ValueError('Invalid DNS question')
    return '.'.join(labels)


def upstreams_for(name, config):
    selected = None
    selected_length = -1
    for rule in config.get('rules', []):
        for domain in rule.get('domains', []):
            domain = domain.lower().strip('.')
            if (name == domain or name.endswith('.' + domain)) and len(domain) > selected_length:
                selected = rule.get('upstream')
                selected_length = len(domain)
    defaults = config.get('default_upstreams', ['1.1.1.1'])
    ordered = ([selected] if selected else []) + defaults
    return list(dict.fromkeys(ordered))


def forward(packet, name, upstream):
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
        with urlopen(request, timeout=TIMEOUT, context=ssl.create_default_context()) as response:
            result = response.read(4096)
            if response.status != 200 or not result:
                raise OSError('DoH upstream returned an invalid response')
            return result
    family = socket.AF_INET6 if address.version == 6 else socket.AF_INET
    with socket.socket(family, socket.SOCK_DGRAM) as sock:
        sock.settimeout(TIMEOUT)
        target = (str(address), 53, 0, 0) if family == socket.AF_INET6 else (str(address), 53)
        sock.sendto(packet, target)
        result, _ = sock.recvfrom(4096)
        if len(result) < 12:
            raise OSError('DNS upstream returned a short response')
        return result


def servfail(packet):
    if len(packet) < 12:
        return b''
    flags = int.from_bytes(packet[2:4], 'big')
    return packet[:2] + ((flags | 0x8000 | 0x0080) & 0xFFF0 | 0x0002).to_bytes(2, 'big') + packet[4:]


class UDPServer(socketserver.ThreadingUDPServer):
    allow_reuse_address = True
    daemon_threads = True

    def handle_packet(self, packet):
        try:
            name = query_name(packet)
            for upstream in upstreams_for(name, load_config()):
                try:
                    return forward(packet, name, upstream)
                except (OSError, ValueError, http.client.HTTPException):
                    continue
            return servfail(packet)
        except (OSError, ValueError, KeyError, TypeError, json.JSONDecodeError, http.client.HTTPException):
            return servfail(packet)


class UDPHandler(socketserver.BaseRequestHandler):
    def handle(self):
        packet, sock = self.request
        sock.sendto(self.server.handle_packet(packet), self.client_address)


class TCPServer(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True

    def handle_packet(self, packet):
        return UDPServer.handle_packet(self, packet)


class TCPHandler(socketserver.StreamRequestHandler):
    def handle(self):
        size = int.from_bytes(self.rfile.read(2), 'big')
        if size < 12 or size > 4096:
            return
        packet = self.rfile.read(size)
        if len(packet) != size:
            return
        result = self.server.handle_packet(packet)
        self.wfile.write(len(result).to_bytes(2, 'big') + result)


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
