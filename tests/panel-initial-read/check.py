"""One disposable local panel. No external targets, installed services or persistent settings."""
from contextlib import closing
import os
from pathlib import Path
import re
import runpy
import secrets
import shutil
import signal
import socket
import sqlite3
import ssl
import subprocess
import sys
import tempfile
import time

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
VERSION = (REPO / 'VERSION').read_text().strip()
PROBE = runpy.run_path(str(REPO / 'scripts/tunnel-hub.py'))['panel_probe']


def fixture(d):
    assert not Path('/etc/ocserv-panel').exists(), 'Only run on an isolated clean machine'
    for name in ('app.py', 'update_panel.py', 'VERSION'):
        shutil.copy(REPO / name, d)
    shutil.copytree(REPO / 'templates', d / 'templates')
    with closing(sqlite3.connect(d / 'fixture.db')) as db:
        db.execute('CREATE TABLE admins (username TEXT PRIMARY KEY, password_hash TEXT NOT NULL)')
        db.execute("INSERT INTO admins VALUES ('fixture', 'unused')")
        db.commit()
    subprocess.run(['openssl', 'req', '-x509', '-newkey', 'rsa:2048', '-noenc', '-days', '1',
                    '-subj', '/CN=localhost', '-addext', 'subjectAltName=DNS:localhost',
                    '-keyout', str(d / 'key.pem'), '-out', str(d / 'cert.pem')],
                   check=True, capture_output=True)


def workers(log):
    text = log.read_text()
    # Use the boot records. A terminated worker may never log an exit.
    return set(re.findall(r'Booting worker with pid: (\d+)', text)[-2:])


def wait_until(process, predicate, limit=8):
    deadline = time.monotonic() + limit
    while time.monotonic() < deadline:
        assert process.poll() is None, 'Unexpected server exit'
        if predicate():
            return
        time.sleep(.05)
    raise AssertionError('Local worker state did not converge')


def exercise(d, process, addr, log):
    cert = (d / 'cert.pem').read_text()
    target = ('fixture', [], addr[1], 'localhost', VERSION, cert)
    ctx = ssl.create_default_context(cadata=cert)

    def https():
        return ctx.wrap_socket(socket.create_connection(addr, timeout=6), server_hostname='localhost')

    def check(label, expected='ok'):
        start = time.monotonic()
        result = PROBE(target)
        seconds = time.monotonic() - start
        print(f'{label} | {result} | {seconds:.3f}s')
        assert result == expected, label
        return seconds

    def reload_config():
        before = workers(log)
        process.send_signal(signal.SIGHUP)
        wait_until(process, lambda: len(workers(log)) == 2 and workers(log).isdisjoint(before))
        check('After reload')

    wait_until(process, lambda: len(workers(log)) == 2)
    check('Stock health')
    with https(), https():
        check('Stock with two idle HTTPS connections', 'timeout')
        wait_until(process, lambda: log.read_text().count('Booting worker') >= 4, limit=36)
    check('Stock after worker replacement')
    baseline = log.read_text()
    assert baseline.count('WORKER TIMEOUT') == 2
    for frame in ('in read_into', 'in chunk', 'in recv', 'in handle_abort'):
        assert baseline.count(frame) >= 2, frame
    print('Stock | 2 worker timeouts during initial SSL read')

    config = d / 'gunicorn.conf.py'
    shutil.copy(HERE / config.name, config)
    reload_config()
    steady = workers(log)
    start_log = len(log.read_text())
    for i in range(3):
        with https() as one, https() as two:
            assert 2.0 < check(f'Guard idle HTTPS pair {i+1}') < 3.0
            assert one.recv(1) == two.recv(1) == b''
    with socket.create_connection(addr, timeout=6), https():
        assert 2.0 < check('Guard idle TCP and idle HTTPS') < 3.0

    # A legitimate page and an intentionally empty form token test the real
    # Flask response and body read. No authentication or database write.
    with https() as client:
        time.sleep(1.0)
        client.sendall(b'GET /login HTTP/1.1\r\nHost: localhost\r\nConnection: close\r\n\r\n')
        with client.makefile('rb') as stream:
            page = stream.read()
        assert page.startswith(b'HTTP/1.1 200 ') and b'<form' in page
    print('Guard | delayed normal login page OK')
    with https() as client:
        client.sendall(b'POST /login HTTP/1.1\r\nHost: localhost\r\nConnection: close\r\n'
                       b'Content-Type: application/x-www-form-urlencoded\r\nContent-Length: 5\r\n\r\n')
        time.sleep(3.35)
        client.sendall(b'csrf=')
        with client.makefile('rb') as stream:
            result = stream.read()
        assert result.startswith(b'HTTP/1.1 303 ') and b'/login?retry=1' in result
    print('Guard | 3.35s delayed POST body processed, original CSRF rejection retained')
    longest = max(check(f'Normal {i+1}') for i in range(12))
    assert steady == workers(log)
    print(f'Guard | 12/12 normal | max {longest:.3f}s | same workers')
    reload_config()
    with https(), https():
        assert 2.0 < check('Guard after reload') < 3.0
    guarded = log.read_text()[start_log:]
    assert 'WORKER TIMEOUT' not in guarded and 'Traceback' not in guarded and '[ERROR]' not in guarded
    print('Guard | 0 worker timeouts, 0 exceptions')
    config.unlink()
    reload_config()
    with https(), https():
        check('Rollback with idle pair', 'timeout')
    check('Rollback normal')
    print('PASS | original behavior restored, same master')


def main():
    with tempfile.TemporaryDirectory() as work:
        d = Path(work)
        fixture(d)
        log = d / 'server.log'
        env = {'PATH': os.environ['PATH'], 'PANEL_SECRET_KEY': secrets.token_urlsafe(32),
               'PANEL_DB': str(d / 'fixture.db'), 'HOME': str(d)}
        with socket.socket() as listener, log.open('wb') as output:
            listener.bind(('127.0.0.1', 0))
            listener.listen(16)
            addr = listener.getsockname()
            fd = listener.fileno()
            cmd = [sys.executable, '-m', 'gunicorn', '--no-control-socket', '--workers', '2',
                   '--bind', f'fd://{fd}', '--certfile', str(d / 'cert.pem'),
                   '--keyfile', str(d / 'key.pem'), 'app:app']
            process = subprocess.Popen(cmd, cwd=d, pass_fds=(fd,), env=env,
                                       stdout=output, stderr=output)
            listener.close()
            try:
                exercise(d, process, addr, log)
            finally:
                if process.poll() is None:
                    process.terminate()
                    process.wait(12)


if __name__ == '__main__':
    main()
