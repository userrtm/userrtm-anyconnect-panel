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
