"""Private namespace fixtures used by check-youtube-linux.sh only.

Two mock occtl rows stand in for the account roster. All table management,
session-to-interface checks, WireGuard traffic, DNS, ICMP and per-flow routing
use the Linux implementations. A synthetic WAN replaces the public Internet.
"""
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, HTTPServer
import os
from pathlib import Path
import runpy
import selectors
import socket
import ssl
import subprocess as sp
import sys
import threading
import time

DE, AL, DNS = '9.77.0.2', '9.77.0.6', '9.77.0.11'
VIDEO, OTHER, MEDIA = '9.77.0.9', '9.77.0.10', '9.77.0.12'
EXIT_ID = 'a' * 24


def web(tmp):
    class Service(BaseHTTPRequestHandler):
        def do_GET(self):
            healthy = (self.client_address[0] == AL and self.path == '/generate_204'
                       and not (tmp / 'outage').exists())
            self.send_response(204 if healthy else 503)
            if not healthy:
                self.send_header('Content-Length', '0')
            self.end_headers()

    https = HTTPServer(('9.77.0.13', 443), Service)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(tmp / 'tls.crt', tmp / 'tls.key')
    https.socket = context.wrap_socket(https.socket, server_side=True)
    threading.Thread(target=https.serve_forever, daemon=True).start()
    # Return the IP the WAN actually saw, not a local route-table prediction.
    with selectors.DefaultSelector() as selector:
        for host in (VIDEO, OTHER, MEDIA):
            for kind in (socket.SOCK_STREAM, socket.SOCK_DGRAM):
                listener = socket.socket(type=kind)
                listener.bind((host, 443))
                if kind == socket.SOCK_STREAM:
                    listener.listen()
                selector.register(listener, selectors.EVENT_READ, kind)
        (tmp / 'web.ready').touch()
        while True:
            for key, _ in selector.select():
                sock = key.fileobj
                if key.data == socket.SOCK_STREAM:
                    peer, addr = sock.accept()
                    with peer:
                        peer.settimeout(4)
                        peer.sendall(socket.inet_aton(addr[0]) + peer.recv(64))
                else:
                    payload, addr = sock.recvfrom(1024)
                    sock.sendto(socket.inet_aton(addr[0]) + payload, addr)


def exchange(host, port, kind, packet):
    with socket.socket(type=kind) as sock:
        sock.settimeout(4)
        sock.connect((host, port))
        if kind == socket.SOCK_DGRAM:
            sock.sendall(packet)
            return sock.recv(4096)
        if port == 53:
            sock.sendall(len(packet).to_bytes(2, 'big') + packet)
            size = int.from_bytes(sock.recv(2, socket.MSG_WAITALL), 'big')
        else:
            sock.sendall(packet)
            size = len(packet) + 4
        return sock.recv(size, socket.MSG_WAITALL)


def probe(name, dest, expected):
    for kind in (socket.SOCK_DGRAM, socket.SOCK_STREAM):
        question = b''.join(bytes([len(label)]) + label.encode('ascii') for label in name.split('.'))
        packet = os.urandom(2) + bytes.fromhex('01000001000000000000') + question + bytes.fromhex('0000010001')
        response = exchange(DNS, 53, kind, packet)
        assert response[:2] == packet[:2] and response[3] & 15 == 0, name
        assert socket.inet_aton(dest) in response[len(packet):], (name, response)
        payload = os.urandom(12)
        response = exchange(dest, 443, kind, payload)
        assert response[4:] == payload, (kind, name, 'echo failed')
        actual = socket.inet_ntoa(response[:4])
        assert actual == expected, (kind, name, actual, expected)
    print(f'{name} via {expected} on TCP and UDP 443')


def smart(tmp):
    module = runpy.run_path('helper/dns-router.py')['main'].__globals__
    module['CONFIG'] = tmp / 'dns-routing.json'
    module['main']()


def key(tmp, name):
    return (tmp / (name + '.pub')).read_text().strip()


def exit_worker(tmp):
    module = runpy.run_path('scripts/yt_exit.py')['cleanup'].__globals__
    module['RUNTIME'] = tmp / 'exit.json'
    module['cleanup']()
    engine = module['Network']({
        'role': 'exit', 'exit_id': EXIT_ID, 'enabled': True, 'ip': '10.244.231.1', 'port': 51986,
        'peers': [{'ip': '10.244.231.2', 'public_key': key(tmp, 'de'), 'endpoint': DE}],
    }, tmp / 'al.key')
    try:
        engine.start()
        engine.tick()
        (tmp / 'exit.ready').touch()
        # The source closes its write end to simulate a gateway stop.
        sys.stdin.buffer.read(1)
    finally:
        engine.close()
    assert not sp.check_output(['wg', 'show', 'interfaces']).strip()
    assert b'userrtm_yt_al_' not in sp.check_output(['nft', 'list', 'tables'])


@contextmanager
def exit_gateway(ns, tmp):
    ready = tmp / 'exit.ready'
    ready.unlink(missing_ok=True)
    with sp.Popen(['ip', 'netns', 'exec', ns, sys.executable, __file__, 'exit', tmp],
                  stdin=sp.PIPE) as proc:
        try:
            for _ in range(100):
                if ready.exists() or proc.poll() is not None:
                    break
                time.sleep(.1)
            assert ready.exists() and proc.poll() is None, 'Exit failed to start'
            yield
        finally:
            proc.stdin.close()
            assert proc.wait(timeout=12) == 0, 'Exit failed to shut down'


def source(tmp, al, one, two):
    def check(client, name, dest, expected):
        sp.run(['ip', 'netns', 'exec', client, sys.executable, __file__, 'probe', tmp,
                name, dest, expected], timeout=18, check=True)

    def verify(engine, expected, users=0):
        for _ in range(12):
            report = engine.tick()
            if report['state'] == expected and (not users or report['sessions'] == users):
                return report
            time.sleep(.5)
        sp.run(['ip', '-4', 'addr'])
        sp.run(['ip', '-4', 'route'])
        sp.run(['nft', 'list', 'table', 'ip', 'uyt_source'])
        raise AssertionError((expected, users, report))

    rows = [
        {'Username': username, 'State': 'connected', 'Device': f'vpns{100+i}',
         'IPv4': f'10.20.30.{2+i}', 'P-t-P IPv4': '10.20.30.1',
         'ID': str(123+i), 'raw_connected_at': int(time.time())}
        for i, username in enumerate(('alpha', 'bravo'))
    ]
    module = runpy.run_path('scripts/yt_network.py')['cleanup'].__globals__
    real_run = module['run']

    def fixture_run(*args, **kwargs):
        # Keep the actual TLS probe and WG interface binding. Resolve the name
        # only to the fixture and trust its temporary certificate for this curl.
        if args[0] == 'curl':
            args = (*args[:2], '--resolve', 'www.youtube.com:443:9.77.0.13',
                    '--cacert', str(tmp / 'tls.crt'), *args[2:])
        return real_run(*args, **kwargs)

    module.update(CONFIG=tmp/'ocserv.conf', SMART=tmp/'dns-routing.json', STATE=tmp/'source.json',
                  occtl=lambda: rows, run=fixture_run)
    baseline = sp.check_output(['ip', '-4', 'rule'])
    default = sp.check_output(['ip', '-4', 'route', 'show', 'default'])

    @contextmanager
    def routing(users):
        module['cleanup']()
        engine = module['Network']({
            'role': 'source', 'exit_id': EXIT_ID, 'enabled': True, 'ip': '10.244.231.2',
            'endpoint': AL, 'port': 51986, 'peer_key': key(tmp, 'al'), 'users': users,
        }, tmp / 'de.key')
        try:
            engine.start()
            yield engine
        finally:
            engine.close()
        assert b'uyt_source' not in sp.check_output(['nft', 'list', 'tables'])
        assert sp.check_output(['ip', '-4', 'rule']) == baseline
        assert sp.check_output(['ip', '-4', 'route', 'show', 'default']) == default
        assert set(sp.check_output(['wg', 'show', 'interfaces']).split()) == {b'vpns100', b'vpns101'}

    check(one, 'www.youtube.com', VIDEO, DE)
    with exit_gateway(al, tmp), routing(['alpha']) as source_net:
        before = verify(source_net, 'ready', 1)
        check(one, 'www.youtube.com', VIDEO, AL)
        check(one, 'video.googlevideo.com', MEDIA, AL)
        check(two, 'www.youtube.com', VIDEO, DE)
        check(one, 'api.telegram.org', OTHER, DE)
        check(one, 'web.whatsapp.com', OTHER, DE)
        check(one, 'match.game.example', OTHER, DE)
        check(one, 'play.googleapis.com', OTHER, DE)
        check(one, 'youtube.com.other.example', OTHER, DE)
        after = verify(source_net, 'ready', 1)
        for field in ('rx_bytes', 'tx_bytes'):
            assert after[field] > before[field], (field, before, after)
        # A responding WireGuard peer is insufficient if HTTPS is down.
        (tmp / 'outage').touch()
        verify(source_net, 'fallback')
        check(one, 'www.youtube.com', VIDEO, DE)
        (tmp / 'outage').unlink()
        verify(source_net, 'ready', 1)
        check(one, 'www.youtube.com', VIDEO, AL)

        # Drop the encrypted transport without touching user traffic.
        block = ('table ip yt_outage { chain reject_wg { type filter hook input '
                 'priority -210; policy accept; udp dport 51986 drop; }\n}\n')
        sp.run(['ip', 'netns', 'exec', al, 'nft', '-f', '-'], input=block, text=True, check=True)
        verify(source_net, 'fallback')
        check(one, 'www.youtube.com', VIDEO, DE)
        sp.run(['ip', 'netns', 'exec', al, 'nft', 'delete', 'table', 'ip', 'yt_outage'], check=True)
        verify(source_net, 'ready', 1)
        check(one, 'www.youtube.com', VIDEO, AL)
    check(one, 'www.youtube.com', VIDEO, DE)
    # Restart both engines with the source using the ordinary VPN resolver.
    (tmp / 'dns-routing.json').write_text('{"enabled":false}')
    with exit_gateway(al, tmp), routing(['alpha', 'bravo']) as source_net:
        verify(source_net, 'ready', 2)
        for client in (one, two):
            check(client, 'music.youtube.com', VIDEO, AL)
            check(client, 'www.instagram.com', OTHER, DE)
        # The same address appears in an unrelated DNS answer. New traffic
        # for that address must return to the ordinary route.
        check(one, 'shared.example', VIDEO, DE)
    (tmp / 'dns-routing.json').write_text('{"enabled":true,"default_upstreams":["9.77.0.11"]}')
    check(two, 'video.googlevideo.com', MEDIA, DE)


if __name__ == '__main__':
    role, directory, *args = sys.argv[1:]
    ns = sp.check_output(['ip', 'netns', 'identify'], text=True).strip()
    if not ns.startswith('uyt-'):
        sys.exit('Disposable YouTube namespace required.')
    if role == 'probe':
        probe(*args)
    else:
        {'source': source, 'exit': exit_worker, 'web': web, 'smart': smart}[role](Path(directory), *args)
