"""Cross-check terminal, panel and agent boundaries on offline fixtures."""
import hashlib
import hmac
import sqlite3
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit

import pytest
from werkzeug.security import generate_password_hash

from test_helper import helper as h

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def tls(tmp_path, monkeypatch):
    cert = tmp_path / 'cert.pem'
    cert.touch()
    key = tmp_path / 'test-secret'
    key.write_bytes(b'local-fixture')
    monkeypatch.setattr(h, 'PANEL_CERTIFICATE', cert)
    monkeypatch.setattr(h, 'SECRET_KEY', key)
    return cert


@pytest.mark.parametrize('name', ['panel.example.test', '192.0.2.1', '[2001:db8::1]'])
def test_local_match_using_real_openssl(tls, monkeypatch, name):
    subprocess.run(['openssl', 'req', '-x509', '-newkey', 'ec', '-pkeyopt',
                    'ec_paramgen_curve:prime256v1', '-nodes', '-days', '1',
                    '-subj', '/CN=panel.example.test', '-addext',
                    'subjectAltName=DNS:panel.example.test,IP:192.0.2.1,IP:2001:db8::1',
                    '-keyout', str(tls.with_suffix('.key')), '-out', str(tls)],
                   capture_output=True, check=True, timeout=5)

    def local(argv, **kwargs):
        assert argv[0] == 'openssl'
        return subprocess.run(argv, capture_output=True, text=True, **kwargs)

    monkeypatch.setattr(h, 'run', local)
    h.verify_subscription_origin('https://' + name + ':8443')


@pytest.mark.parametrize('host', ['uncovered.example.test', '1.1.1.1'])
@pytest.mark.parametrize('verdict', ['does NOT match certificate', '', 'does match certificate extra'])
@pytest.mark.parametrize('valid', [False, True])
def test_exit_zero_alone_requires_verified_remote_probe(tls, monkeypatch, host, verdict, valid):
    calls = []

    def stub(args, **kwargs):
        calls.append(args[0])
        if args[0] == 'openssl':
            kind = 'IP' if host == '1.1.1.1' else 'Hostname'
            return SimpleNamespace(returncode=0, stdout=f'{kind} {host} {verdict}\n')
        if args[0] == 'getent':
            return SimpleNamespace(returncode=0, stdout='1.1.1.1 STREAM fake')
        assert args[0] == 'curl'
        assert '--insecure' not in args and '-k' not in args
        if host != '1.1.1.1':
            assert args[args.index('--resolve') + 1] == f'{host}:8443:1.1.1.1'
        nonce = parse_qs(urlsplit(args[-1]).query)['verify_subscription'][0]
        signature = hmac.new(h.SECRET_KEY.read_bytes(), b'subscription-origin:' + nonce.encode(),
                             hashlib.sha256).hexdigest()
        return SimpleNamespace(returncode=0, stdout=signature if valid else 'wrong')

    monkeypatch.setattr(h, 'run', stub)
    url = f'https://{host}:8443'
    if valid:
        h.verify_subscription_origin(url)
    else:
        with pytest.raises(ValueError, match='Could not verify'):
            h.verify_subscription_origin(url)
    assert calls[-1] == 'curl'


@pytest.mark.parametrize('password', ['short', 'x' * 16, 'abc' * 86, 'old test passphrase'])
def test_menu_rejects_invalid_or_reused_password(tmp_path, password):
    source = (ROOT / 'scripts/any-menu.sh').read_text().split("3<<'PY'\n", 1)[1].split("\nPY\n", 1)[0]
    db = tmp_path / 'admin.db'
    original = generate_password_hash('old test passphrase')
    with sqlite3.connect(db) as con:
        con.execute('CREATE TABLE admins (username TEXT PRIMARY KEY, password_hash TEXT)')
        con.execute('INSERT INTO admins VALUES (?,?)', ('manager', original))
    program = 'import getpass\ngetpass.getpass = input\n' + source
    result = subprocess.run([sys.executable, '-c', program, str(db), 'password'], text=True,
                            input=f'manager\n{password}\n{password}\n', capture_output=True, timeout=10)
    assert result.returncode == 1 and 'Traceback' not in result.stderr
    with sqlite3.connect(db) as con:
        assert con.execute('SELECT password_hash FROM admins').fetchone()[0] == original
