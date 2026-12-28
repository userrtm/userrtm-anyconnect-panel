"""Exercise the bundle boundary without root, a network connection or a live daemon."""
import io
import os
from pathlib import Path
import re
import subprocess
import sys
import tarfile

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / 'scripts/prepare-ocserv-161.sh'
SOURCE = SCRIPT.read_text()
FILES = ('bin/occtl', 'bin/ocpasswd', 'sbin/ocserv', 'sbin/ocserv-worker', 'libexec/ocserv-fw')


def bundle(path, *args):
    code = SOURCE.split("<<'PY'\n", 1)[1].split('\nPY\n', 1)[0]
    # Only the expected owner changes in a non-root test directory.
    code = code.replace('info.st_uid == 0', f'info.st_uid == {os.geteuid()}')
    return subprocess.run([sys.executable, '-I', '-', str(path), *map(str, args)],
                          text=True, input=code, capture_output=True)


def archive(path, fault=None):
    with tarfile.open(path, 'w') as package:
        for name in FILES:
            if name == 'sbin/ocserv-worker' and fault == 'missing':
                continue
            obj = tarfile.TarInfo(name)
            content = b'#!/bin/sh' if name == 'libexec/ocserv-fw' else b'\x7fELFcontents'
            if name == 'bin/occtl' and fault == 'link':
                obj.type = tarfile.SYMTYPE
                obj.linkname = '/bin/sh'
                content = b''
            if name == 'bin/ocpasswd' and fault == 'script':
                content = b'#!/bin/sh'
            obj.size = len(content)
            obj.mode = 0o6777
            package.addfile(obj, io.BytesIO(content))
        if fault == 'escape':
            package.addfile(tarfile.TarInfo('../out'))


def test_preparation_keeps_ci_pin_and_is_offline_during_build():
    digest = re.search('^digest=([a-f0-9]{64})$', SOURCE, flags=re.MULTILINE)[1]
    assert f'1.6.1) digest={digest}' in (ROOT / 'tests/build-ocserv.sh').read_text()
    assert SOURCE.index('sha256sum --strict -c') < SOURCE.index('systemd-run --quiet')
    for setting in ('DynamicUser=yes', 'PrivateNetwork=yes', '--wrap-mode=nodownload',
                    '--sysconfdir=/etc', '--localstatedir=/var', 'DESTDIR=', 'PrivateTmp=yes'):
        assert setting in SOURCE
    deps = subprocess.check_output(['bash', str(SCRIPT), '--dependencies'], text=True).split()
    assert {'libsystemd-dev', 'libseccomp-dev', 'libpam0g-dev'} <= set(deps)
    assert subprocess.run(['bash', str(SCRIPT), '--bad-argument'], capture_output=True).returncode == 2


@pytest.mark.parametrize('fault', ['missing', 'link', 'escape', 'script'])
def test_untrusted_output_rejected(tmp_path, fault):
    source = tmp_path / 'release.tar'
    archive(source, fault)
    assert bundle(tmp_path / 'tree', source).returncode != 0
    assert not (tmp_path / 'out').exists()


@pytest.mark.parametrize('fault', ['content', 'mode', 'extra', 'dir-link'])
def test_bundle_verification(tmp_path, fault):
    source = tmp_path / 'release.tar'
    archive(source)
    target = tmp_path / 'tree'
    result = bundle(target, source)
    assert result.returncode == 0, result.stderr
    assert bundle(target).returncode == 0
    if fault == 'content':
        (target / 'sbin/ocserv-worker').write_bytes(b'\x7fELFother')
    elif fault == 'mode':
        (target / 'bin/ocpasswd').chmod(0o4777)
    elif fault == 'extra':
        (target / 'bin/extra').touch()
    else:
        (target / 'sbin').rename(tmp_path / 'sbin')
        (target / 'sbin').symlink_to(tmp_path / 'sbin')
    assert bundle(target).returncode != 0


@pytest.mark.parametrize('system,release,arch,supported', [
    ('ubuntu', '22.04', 'x86_64', True), ('ubuntu', '24.04', 'x86_64', True),
    ('ubuntu', '26.04', 'x86_64', True), ('ubuntu', '26.04', 'aarch64', False),
    ('ubuntu', '26.10', 'x86_64', False), ('debian', '26.04', 'x86_64', False),
])
def test_preparation_host_check_before_staging(system, release, arch, supported, monkeypatch):
    import platform
    monkeypatch.setattr(platform, 'freedesktop_os_release', lambda: {'ID': system, 'VERSION_ID': release})
    monkeypatch.setattr(platform, 'machine', lambda: arch)
    assert SOURCE.index("<<'PLATFORM'") < SOURCE.index('secure_dir /opt')
    guard = SOURCE.split("<<'PLATFORM'\n", 1)[1].split('\nPLATFORM\n', 1)[0]
    if supported:
        exec(guard, {})
    else:
        with pytest.raises(SystemExit):
            exec(guard, {})


def test_all_mirrors_require_the_same_source_digest(tmp_path):
    fragment = SOURCE[SOURCE.index('    fetch() {'):SOURCE.index('# Only stdin and stdout')]
    launch = """set -eu
version=1.6.1
source_file=$1
digest=$2
die() { exit 71; }
curl() {
    [[ $* == *"https://distfiles.alpinelinux.org/"* ]] || return 1
    printf fixture > "$source_file"
}
if false; then :; else
"""
    import hashlib
    for digest, expected in ((hashlib.sha256(b'fixture').hexdigest(), 0), ('0' * 64, 71)):
        result = subprocess.run(['bash', '-c', launch + fragment, 'test', tmp_path / 'source', digest],
                                capture_output=True)
        assert result.returncode == expected, result.stderr


def test_old_jammy_python_refused_before_download_only_when_building():
    # The GA Python 3.10.4 tarfile module lacks the backported filter.
    token = "python3 -I -c 'import tarfile, sys; sys.exit("
    assert SOURCE.index('verify "$prefix"') < SOURCE.index(token) < SOURCE.index('source_file=$work/')
    snippet = SOURCE[SOURCE.index(token):].split("'", 2)[1]
    for action, expected in (('lambda: None', 0), ('None', 1)):
        script = f'import tarfile; tarfile.data_filter = {action}; {snippet}'
        assert subprocess.run([sys.executable, '-I', '-c', script]).returncode == expected
