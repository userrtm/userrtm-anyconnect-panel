"""Exercise the combined build without staging any system files."""
import hashlib
from pathlib import Path
import subprocess
import sys

import pytest


BUILD = (Path(__file__).resolve().parents[1] / 'scripts/prepare-ocserv-161.sh').read_text()
PARSER = BUILD.split('[[ $EUID == 0 ]]', 1)[0]
PATCH = BUILD.split("<<'SLEEP808'\n", 1)[1].split('\nSLEEP808\n', 1)[0]
VERIFY = BUILD[BUILD.index('verify() {'):BUILD.index('\nsecure_dir /opt')]
NEW = b'X-CSTP-TCP-Keepalive: false\r\n'
OLD = b'X-CSTP-TCP-Keepalive: true\r\n'
AUTH = b'Clavister OneConnect/'


@pytest.mark.parametrize('args', [[], ['--verify'], ['--source', __file__]])
def test_sleep_uses_an_independent_prefix(args):
    prefix = subprocess.check_output(['bash', '-c', PARSER + 'printf "%s" "$prefix"',
                                      'test', '--sleep', *args], text=True)
    assert prefix == '/opt/userrtm-ocserv/1.6.1-sleep'


@pytest.mark.parametrize('args', [
    ['--sleep', '--oneconnect'], ['--oneconnect', '--sleep'], ['--sleep', '--verify', '--source'],
])
def test_conflicting_modes_rejected(args):
    assert subprocess.run(['bash', '-c', PARSER, 'test', *args], capture_output=True).returncode == 2


def test_sleep_requires_exact_oneconnect_auth_and_vpn_source(tmp_path):
    src = tmp_path / 'src'
    src.mkdir()
    (src / 'worker-auth.c').write_bytes(b'changed auth')
    vpn = src / 'worker-vpn.c'
    vpn.write_bytes(OLD)
    result = subprocess.run([sys.executable, '-I', '-c', PATCH], cwd=tmp_path, capture_output=True)
    assert result.returncode != 0 and b'OneConnect' in result.stderr
    assert vpn.read_bytes() == OLD
    # Substitute only the auth digest so the second source check is exercised independently.
    probe = PATCH.replace('8c3146d02c940c25c98f1d6efe207cb7d3276883c12b6749e51618e7f12879d7',
                          hashlib.sha256(b'changed auth').hexdigest())
    result = subprocess.run([sys.executable, '-I', '-c', probe], cwd=tmp_path, capture_output=True)
    assert result.returncode != 0 and b'worker-vpn.c' in result.stderr
    assert vpn.read_bytes() == OLD
    probe = probe.replace('82d671b4e914824c572a158a0df7eddc89f602cfb386addd0171e3038a9903a3',
                          hashlib.sha256(OLD).hexdigest())
    result = subprocess.run([sys.executable, '-I', '-c', probe], cwd=tmp_path, capture_output=True)
    assert result.returncode != 0 and b'#808' in result.stderr
    assert vpn.read_bytes() == OLD
    probe = probe.replace('b78ca07cf0cefed8354902e489a70c9f7e2771e442808a8ef675609d1db08d2e',
                          hashlib.sha256(NEW).hexdigest())
    subprocess.run([sys.executable, '-I', '-c', probe], cwd=tmp_path, check=True)
    assert vpn.read_bytes() == NEW


@pytest.mark.parametrize('worker,valid', [
    (AUTH + NEW, True), (AUTH + OLD, False), (AUTH, False), (NEW, False),
    (AUTH + OLD + NEW, False), (AUTH + NEW + OLD, False), (AUTH + NEW.rstrip(), False),
])
def test_sleep_worker_needs_both_fixes(tmp_path, worker, valid):
    # The bundle integrity checks are exercised separately in test_prepare_ocserv65.
    path = tmp_path / 'sbin'
    path.mkdir()
    (path / 'ocserv-worker').write_bytes(b'\x7fELF\x00' + worker)
    daemon = path / 'ocserv'
    daemon.write_text('#!/bin/sh\necho "OpenConnect VPN Server 1.6.1"\n')
    daemon.chmod(0o700)
    code = PARSER + '\nbundle() { :; }\n' + VERIFY + '\nverify "$PWD"'
    proc = subprocess.run(['bash', '-c', code, 'test', '--sleep', '--verify'],
                          cwd=tmp_path, capture_output=True)
    assert (proc.returncode == 0) == valid, proc.stderr
