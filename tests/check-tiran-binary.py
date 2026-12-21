"""Exercise the pinned AdGuard Home binary as a non-root user on loopback.

Run from the repository root.  Only the verified binary download needs the
network.  DNS answers and the on-disk filter are supplied by this fixture.
"""
from contextlib import contextmanager, ExitStack
from http.cookiejar import CookieJar
import json
import os
from pathlib import Path
import runpy
import secrets
import socket
import socketserver
import subprocess
import tempfile
import threading
import time
from urllib.error import HTTPError
from urllib.request import build_opener, HTTPCookieProcessor, ProxyHandler, Request

HOST = '127.0.0.1'
BLOCKED = 'seeded-list.tiran.test'
CUSTOM = 'custom-rule.tiran.test'
ANSWER = '9.77.0.9'


class Upstream(socketserver.BaseRequestHandler):
    """Answer all A questions positively. Only AdGuard can produce a block."""

    def handle(self):
        packet, sock = self.request
        end = packet.index(b'\0', 12) + 5
        question = packet[12:end]
        self.server.questions.add(question.lower())
        header = packet[:2] + bytes.fromhex('81800001000100000000')
        answer = bytes.fromhex('c00c000100010000001e0004') + socket.inet_aton(ANSWER)
        sock.sendto(header + question + answer, self.client_address)


def question(host):
    return b''.join(bytes([len(s)]) + s.encode('ascii') for s in host.split('.')) + b'\0\0\1\0\1'


@contextmanager
def running(module, argv, port):
    with subprocess.Popen(argv) as daemon:
        try:
            deadline = time.monotonic() + 15
            while time.monotonic() < deadline:
                if daemon.poll() is not None:
                    raise RuntimeError(f'AdGuard Home exited with code {daemon.returncode}')
                if module['dns_check'](HOST, port):
                    break
                time.sleep(0.15)
            else:
                raise RuntimeError('AdGuard Home failed the production DNS checks')
            yield
        finally:
            daemon.terminate()
            try:
                daemon.wait(timeout=5)
            except subprocess.TimeoutExpired:
                daemon.kill()


def admin(address, password):
    """Use a fresh session on each boot. Do not send local requests to a proxy."""
    cookies = CookieJar()
    opener = build_opener(ProxyHandler({}), HTTPCookieProcessor(cookies))
    base = f'http://{address}/control/'

    def api(path, payload=None):
        body = json.dumps(payload).encode() if payload is not None else None
        request = Request(base + path, data=body, headers={'Content-Type': 'application/json'})
        with opener.open(request, timeout=4) as response:
            assert response.geturl() == request.full_url and response.status == 200
            if payload is None:
                return json.load(response)

    try:
        with opener.open(base + 'profile', timeout=4) as response:
            assert response.geturl().endswith('/login.html')
    except HTTPError as exc:
        assert exc.code in (401, 403)
    api('login', {'name': 'local', 'password': password})
    assert len(cookies) and api('profile')['name'] == 'local'
    return api


def check(module, work, upstream):
    binary, conf = work / 'AdGuardHome', work / 'AdGuardHome.yaml'
    binary.write_bytes(module['binary']())
    binary.chmod(0o700)
    cfg = module['settings']('10.244.231.2')
    password = secrets.token_urlsafe(24)
    cfg['users'] = [{'name': 'local', 'password': module['password_hash'](password)}]
    resolver = f'{HOST}:{upstream.server_address[1]}'
    with ExitStack() as stack:
        # Reserve two distinct TCP ports and check UDP availability on DNS.
        http, dns = (stack.enter_context(socket.socket()) for _ in range(2))
        http.bind((HOST, 0))
        dns.bind((HOST, 0))
        port = dns.getsockname()[1]
        stack.enter_context(socket.socket(type=socket.SOCK_DGRAM)).bind((HOST, port))
        cfg['http']['address'] = f'{HOST}:{http.getsockname()[1]}'
        cfg['dns'].update(bind_hosts=[HOST], allowed_clients=[HOST], port=port,
                          upstream_dns=[resolver], bootstrap_dns=[resolver], fallback_dns=[])
        cfg.setdefault('filtering', {})['filters_update_interval'] = 0
        seed = work / 'data/filters/1.txt'
        (work / 'data').mkdir(mode=0o700)
        seed.parent.mkdir(mode=0o700)
        seed.write_text(f'! Title: isolated test list\n||{BLOCKED}^\n')
        seed.chmod(0o600)
        conf.write_text(json.dumps(cfg))
        conf.chmod(0o600)

    argv = [binary, '--no-check-update', '--web-addr', cfg['http']['address'], '-w', work, '-c', conf]
    subprocess.run([*argv, '--check-config'], check=True, timeout=15)
    rule = f'||{CUSTOM}^'
    for restart in (False, True):
        with running(module, argv, port):
            module['WEB_PORT'] = int(cfg['http']['address'].split(':')[1])
            assert module['login_required']()
            api = admin(cfg['http']['address'], password)
            rules = api('filtering/status')['user_rules']
            if not restart:
                assert rule not in rules
                assert module['answers'](HOST, port, CUSTOM) == {ANSWER}
                api('filtering/set_rules', {'rules': [*rules, rule]})
                rules = api('filtering/status')['user_rules']
            assert rule in rules and set(cfg['user_rules']).issubset(rules)
            # AdGuard can rebuild the filtering engine asynchronously.
            deadline = time.monotonic() + 5
            while module['answers'](HOST, port, CUSTOM) != {'0.0.0.0'}:
                if time.monotonic() >= deadline:
                    raise RuntimeError('Custom DNS block did not become active')
                time.sleep(.1)
            for tcp in (False, True):
                assert module['answers'](HOST, port, CUSTOM, tcp) == {'0.0.0.0'}
                assert module['answers'](HOST, port, BLOCKED, tcp) == {'0.0.0.0'}
                assert module['answers'](HOST, port, 'www.youtube.com', tcp) == {ANSWER}
            assert question(BLOCKED) not in upstream.questions
            assert question('www.youtube.com') in upstream.questions
    print('AdGuard Home passed login, persisted custom rules, UDP/TCP, rewrite, filter and upstream checks')


def main():
    if os.geteuid() == 0:
        raise SystemExit('Run this test as a non-root user')
    module = runpy.run_path('scripts/tiran-dns.py')['settings'].__globals__
    with tempfile.TemporaryDirectory() as tmp, socketserver.UDPServer((HOST, 0), Upstream) as upstream:
        upstream.questions = set()
        thread = threading.Thread(target=upstream.serve_forever, daemon=True)
        thread.start()
        try:
            check(module, Path(tmp), upstream)
        finally:
            upstream.shutdown()
            thread.join()


if __name__ == '__main__':
    main()
