"""Production entry point on disposable loopback listeners and a private DB."""
from contextlib import contextmanager, ExitStack
import os
from pathlib import Path
import re
import runpy
import signal
import socket
import sqlite3
import ssl
import subprocess
import sys
import time

import pytest
from werkzeug.serving import make_ssl_devcert

ROOT = Path(__file__).resolve().parents[1]
VERSION = (ROOT / 'VERSION').read_text().strip()
probe = runpy.run_path(str(ROOT / 'scripts/tunnel-hub.py'))['panel_probe']


def booted(log):
    return re.findall(r'Booting worker with pid: (\d+)', log.read_text())


def wait_for_boot(process, log, workers):
    end = time.monotonic() + 10
    while time.monotonic() < end:
        if len(booted(log)) == workers:
            return
        assert process.poll() is None, log.read_text()
        time.sleep(.05)
    pytest.fail(log.read_text())


@contextmanager
def serve(base, workers, listeners=1):
    pytest.importorskip('gunicorn')
    cert, key = make_ssl_devcert(str(base / 'loop'), host='localhost')
    ctx = ssl.create_default_context(cafile=cert)
    db = base / 'web.sqlite'
    with sqlite3.connect(db) as con:
        con.execute('CREATE TABLE admins (username TEXT PRIMARY KEY, password_hash TEXT)')
        con.execute("INSERT INTO admins VALUES ('admin', 'temporary')")
    con.close()
    env = dict(os.environ, PANEL_DB=str(db), PANEL_SECRET_KEY='disposable-session')
    log = base / 'events'
    with ExitStack() as stack:
        binds, fds, targets = [], [], []
        for _ in range(listeners):
            sock = stack.enter_context(socket.socket())
            sock.bind(('127.0.0.1', 0))
            sock.listen(512)
            fds.append(sock.fileno())
            binds.extend(['--bind', f'fd://{sock.fileno()}'])
            targets.append(('', [], sock.getsockname()[1], 'localhost', VERSION, Path(cert).read_text()))
        with log.open('wb') as out:
            process = subprocess.Popen(
                [sys.executable, '-m', 'gunicorn', '--no-control-socket', '--workers', str(workers),
                 *binds, '--certfile', cert, '--keyfile', key, 'app:app'],
                env=env, cwd=ROOT, pass_fds=fds, stdout=out, stderr=out)
    try:
        wait_for_boot(process, log, workers)
        for target in targets:
            assert probe(target) == 'ok', log.read_text()
        yield ctx, targets, log, process
    finally:
        if process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
                raise


def client(ctx, target):
    tcp = socket.create_connection(('127.0.0.1', target[2]), timeout=6)
    return ctx.wrap_socket(tcp, server_hostname='localhost') if ctx else tcp


@pytest.mark.parametrize('kind,workers', [('tcp', 2), ('tls', 2), ('partial', 1), ('partial', 2)])
def test_headers_do_not_occupy_workers_until_master_timeout(tmp_path, kind, workers):
    with serve(tmp_path, workers, 2) as (ctx, targets, log, process):
        before = booted(log)
        with ExitStack() as stack:
            for _ in range(workers):
                s = stack.enter_context(client(None if kind == 'tcp' else ctx, targets[0]))
                if kind == 'partial':
                    s.sendall(b'GET /login HTTP/1.1\r\nHost: local')
            if kind == 'partial':
                time.sleep(.65)
                s.sendall(b'host')
            start = time.monotonic()
            result = probe(targets[1])
            elapsed = time.monotonic() - start
            print(f'{kind} workers={workers} health={result} seconds={elapsed:.3f}')
            assert result == 'ok', log.read_text()
            assert elapsed < 2.5
        for target in targets:
            assert probe(target) == 'ok'
        assert booted(log) == before
        assert 'WORKER TIMEOUT' not in log.read_text() and 'Traceback' not in log.read_text()


def test_reload_delayed_login_fragment_and_longer_form_body(tmp_path):
    with serve(tmp_path, 2) as (ctx, (target,), log, process):
        process.send_signal(signal.SIGHUP)
        wait_for_boot(process, log, 4)
        with client(ctx, target) as s:
            s.sendall(b'GET /login HTTP/1.1\r\nHost: ')
            time.sleep(1.65)
            s.sendall(b'localhost\r\nConnection: close\r\n\r\n')
            with s.makefile('rb') as reply:
                page = reply.read()
            assert page.startswith(b'HTTP/1.1 200 ') and b'<form' in page
        with client(ctx, target) as s:
            s.sendall(b'POST /login HTTP/1.1\r\nHost: localhost\r\nConnection: close\r\n'
                      b'Content-Type: application/x-www-form-urlencoded\r\nContent-Length: 5\r\n\r\n')
            time.sleep(6.35)
            s.sendall(b'csrf=')
            with s.makefile('rb') as reply:
                page = reply.read()
            assert page.startswith(b'HTTP/1.1 303 ') and b'/login?retry=1' in page
        with client(ctx, target), client(ctx, target):
            assert probe(target) == 'ok'
        assert len(booted(log)) == 4 and 'Traceback' not in log.read_text()


def test_same_port_parallel_idle_and_normal_traffic(tmp_path):
    with serve(tmp_path, 2) as (ctx, (target,), log, process), ExitStack() as stack:
        # Simulate several phones preconnecting before sending HTTP.
        for _ in range(6):
            stack.enter_context(client(None, target))
        start = time.monotonic()
        result = probe(target)
        print('same port, 6 idle', result, round(time.monotonic() - start, 3))
        assert result == 'ok'
        for _ in range(4):
            stack.enter_context(client(ctx, target)).sendall(b'GET /login HTTP/1.1\r\n')
        assert probe(target) == 'ok'
        assert len(booted(log)) == 2


def test_initial_headers_have_a_total_deadline_and_client_eof_is_local(tmp_path):
    with serve(tmp_path, 1) as (ctx, (target,), log, process):
        with client(ctx, target) as slow:
            slow.sendall(b'GET /login HTTP/1.1\r\n')
            time.sleep(3)
            slow.sendall(b'Host: localhost\r\n')
            assert probe(target) == 'ok'
            slow.settimeout(4.5)
            assert slow.recv(1) == b''
        # A browser can leave before the TLS handshake or before the headers.
        for _ in range(10):
            client(None, target).close()
            client(ctx, target).close()
        assert probe(target) == 'ok'
        assert len(booted(log)) == 1 and 'Traceback' not in log.read_text()


def test_preserve_native_header_limits_and_body_read_ahead(tmp_path):
    with serve(tmp_path, 1) as (ctx, (target,), log, process):
        # Exceed the readiness buffer with several *valid* fields. Parsing
        # and the limit on a single field remain Gunicorn's responsibility.
        fields = b''.join(b'X-Field-%d: ' % i + b'a' * 7000 + b'\r\n' for i in range(10))
        for headers, status in [(fields, 200), (b'X-Field: ' + b'a' * 10000 + b'\r\n', 431)]:
            with client(ctx, target) as s:
                s.sendall(b'GET /_local_health HTTP/1.1\r\nHost: localhost\r\n' + headers + b'\r\n')
                with s.makefile('rb') as reply:
                    assert int(reply.readline().split()[1]) == status
                    reply.read()
        # A complete request body in the first TLS read must not be discarded.
        with client(ctx, target) as s:
            s.sendall(b'POST /login HTTP/1.1\r\nHost: localhost\r\nConnection: close\r\n'
                      b'Content-Type: application/x-www-form-urlencoded\r\nContent-Length: 5\r\n\r\ncsrf=')
            with s.makefile('rb') as reply:
                page = reply.read()
            assert page.startswith(b'HTTP/1.1 303 ') and b'/login?retry=1' in page
        assert len(booted(log)) == 1 and 'Traceback' not in log.read_text()
