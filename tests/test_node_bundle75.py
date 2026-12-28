"""Synthetic, non-executable files. Never use a host engine or service."""
import fcntl
import gzip
import hashlib
import importlib.util
import os
from pathlib import Path
import stat
import subprocess
import tarfile
from types import SimpleNamespace
from unittest.mock import Mock

import pytest


SERIES = ('22.04', '24.04', '26.04')
ROOT = Path(__file__).resolve().parents[1]
BUILDS = ('stock', 'oneconnect', 'sleep', 'mobile', 'mobile-recovery', 'mobile-adaptive')


@pytest.fixture
def private_files():
    # Match the node agent's unit even on workers with group-writable defaults.
    previous = os.umask(0o077)
    try:
        yield
    finally:
        os.umask(previous)


@pytest.fixture
def bundle(tmp_path, private_files, request):
    spec = importlib.util.spec_from_file_location('node_bundle', ROOT / 'scripts/node-bundle.py')
    b = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(b)
    b.OWNER = os.geteuid()
    b.platform = SimpleNamespace(machine=lambda: 'x86_64',
                                 freedesktop_os_release=lambda: {'ID': 'ubuntu', 'VERSION_ID': getattr(request, 'param', '24.04')})
    b.subprocess = SimpleNamespace(run=Mock())
    prep = b.PREPARE.read_text()
    assert 'digest=' + b.SOURCE_HASH in prep.splitlines()
    assert b.BUILDS == BUILDS
    b.source = tmp_path / 'upstream.tar.xz'
    b.source.write_bytes(b'upstream placeholder')
    b.PREPARE = tmp_path / 'prepare.sh'
    b.PREPARE.write_text(prep.replace(b.SOURCE_HASH, hashlib.sha256(b.source.read_bytes()).hexdigest()))
    b.SOURCE_HASH = hashlib.sha256(b.source.read_bytes()).hexdigest()
    b.BASE = b.inputs = tmp_path / 'inputs'
    for i, build in enumerate(BUILDS):
        root = b.BASE / b.prefix(build)
        manifest = ''
        for name in b.FILES:
            path = root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            contents = b'\x7fELF\x02\x01' + bytes(12) + b'\x3e\x00' + (build + name).encode()
            if name == 'sbin/ocserv-worker':
                contents += b'\0'.join(list(b.MARKERS.values())[:i])
                if i:
                    contents += b'DTLS timer fired'
                if build == 'mobile-adaptive':
                    contents += b'iOS adaptive video checks v77'
            if name == 'libexec/ocserv-fw':
                contents = b'#!/bin/sh\nexit 1\n'
            path.write_bytes(contents)
            manifest += f'{hashlib.sha256(contents).hexdigest()}  {name}\n'
        (root / 'SHA256SUMS').write_text(manifest)
    b.archive = tmp_path / 'engines.tar.gz'
    b.pack(b.archive, b.source)
    assert stat.S_IMODE(b.archive.stat().st_mode) == 0o644
    assert [call.args[0] for call in b.subprocess.run.call_args_list] == [
        ['/bin/bash', str(b.PREPARE), *([] if label == 'stock' else ['--' + label]), '--verify']
        for label in BUILDS]
    b.subprocess.run = Mock(side_effect=AssertionError('No execution while staging'))
    b.BASE = tmp_path / 'staging'
    return b


@pytest.mark.parametrize('bundle', SERIES, indirect=True)
@pytest.mark.parametrize('build', BUILDS)
def test_complete_source_and_stage_only_requested_build(bundle, build):
    b = bundle
    with tarfile.open(b.archive) as tar:
        assert len(tar.getmembers()) == 4 + 6 * len(BUILDS)
        assert tar.extractfile(b.SOURCE).read() == b.source.read_bytes()
        assert tar.extractfile(b.SCRIPT).read() == b.PREPARE.read_bytes()
        notice = tar.extractfile('NOTICE').read()
        assert b'GPL' in notice and f'Ubuntu {b.ubuntu_series()} amd64'.encode() in notice
        assert b'GNU GENERAL PUBLIC LICENSE' in tar.extractfile('COPYING').read()
    selected = b.stage(build, b.archive)
    assert list(b.BASE.iterdir()) == [selected] and selected.name == b.prefix(build)
    assert {str(p.relative_to(selected)) for p in selected.rglob('*')} == (
        set(b.FILES) | {'bin', 'sbin', 'libexec', 'SHA256SUMS'})
    for path in [b.BASE, selected, *selected.rglob('*')]:
        mode = 0o644 if path.name == 'SHA256SUMS' else 0o755
        assert stat.S_IMODE(path.stat().st_mode) == mode
        if path.is_file():
            assert path.read_bytes() == (b.inputs / path.relative_to(b.BASE)).read_bytes()
    with pytest.raises(ValueError):
        b.stage(build, b.archive)
    assert list(b.BASE.iterdir()) == [selected]
    b.subprocess.run.assert_not_called()


@pytest.mark.parametrize('bad', ['source', 'manifest', 'variant', 'mismatch', 'verify', 'output'])
def test_pack_rejects_unverified_artifacts(bundle, bad):
    b = bundle
    b.BASE = b.inputs
    b.subprocess.run = Mock()
    output = b.BASE.parent / 'output.tar.gz'
    worker = b.BASE / '1.6.1-mobile' / 'sbin/ocserv-worker'
    if bad == 'source':
        b.source.write_bytes(b'wrong input')
    elif bad == 'manifest':
        (worker.parent.parent / 'SHA256SUMS').write_text('bad')
    elif bad == 'variant':
        worker.write_bytes(worker.read_bytes().replace(b'mobile CSTP', b'other CSTP'))
    elif bad == 'mismatch':
        b.PREPARE.write_bytes(b'bad script')
    elif bad == 'verify':
        b.subprocess.run.side_effect = ValueError('verification failed')
    else:
        output.write_bytes(b'original')
    with pytest.raises((ValueError, FileExistsError)):
        b.pack(output, b.source)
    if bad == 'output':
        assert output.read_bytes() == b'original'
    else:
        assert not output.exists()


@pytest.mark.parametrize('bad', [
    'absolute', 'escape', 'duplicate', 'symlink', 'hardlink', 'pax', 'special', 'too_large',
    'truncated', 'compressed', 'expanded', 'trailing', 'corrupt', 'manifest', 'wrong_arch', 'upstream',
])
def test_invalid_archive_never_promoted(bundle, bad):
    b = bundle
    raw = bytearray(gzip.decompress(b.archive.read_bytes()))
    with tarfile.open(b.archive) as archive:
        item = archive.getmember('1.6.1-mobile-adaptive/sbin/ocserv')
        sums = archive.getmember('1.6.1-mobile-adaptive/SHA256SUMS')
        upstream = archive.getmember(b.SOURCE)
    if bad in ('absolute', 'escape', 'duplicate'):
        item.name = {'absolute': '/untrusted', 'escape': '../untrusted', 'duplicate': '1.6.1/sbin/ocserv'}[bad]
    if bad in ('symlink', 'hardlink', 'pax', 'special'):
        item.type = {'symlink': tarfile.SYMTYPE, 'hardlink': tarfile.LNKTYPE, 'pax': tarfile.XHDTYPE,
                     'special': tarfile.FIFOTYPE}[bad]
    if bad == 'too_large':
        item.size = b.MAX_EXPANDED
    raw[item.offset:item.offset_data] = item.tobuf(tarfile.USTAR_FORMAT)
    if bad == 'compressed':
        b.MAX_ARCHIVE = 16
    elif bad == 'expanded':
        b.MAX_EXPANDED = item.offset
    elif bad == 'manifest':
        raw[sums.offset_data] ^= 1
    elif bad == 'wrong_arch':
        raw[item.offset_data + 18] ^= 1
    elif bad == 'trailing':
        raw.extend(b'extra')
    elif bad == 'upstream':
        raw[upstream.offset_data] ^= 1
    compressed = gzip.compress(raw)
    if bad == 'truncated':
        compressed = compressed[:-5]
    elif bad == 'corrupt':
        compressed = b'not gzip'
    b.archive.write_bytes(compressed)
    with pytest.raises(ValueError):
        b.stage('stock', b.archive)
    assert not (b.BASE / '1.6.1').exists()
    assert not b.BASE.exists() or not list(b.BASE.iterdir())
    assert not (b.BASE.parent / 'untrusted').exists()


@pytest.mark.parametrize('bad', [
    'os', 'cpu', 'build', 'base_link', 'target_link', 'archive_link', 'archive_mode', 'base_mode', 'locked',
])
def test_untrusted_or_incompatible_destination(bundle, bad):
    b = bundle
    build = 'stock'
    b.BASE.mkdir()
    lock = None
    if bad == 'os':
        b.platform.freedesktop_os_release = lambda: {'ID': 'ubuntu', 'VERSION_ID': '20.04'}
    elif bad == 'cpu':
        b.platform.machine = lambda: 'aarch64'
    elif bad == 'build':
        build = '../other'
    elif bad == 'base_link':
        b.BASE.rmdir()
        b.BASE.symlink_to(b.inputs)
    elif bad == 'target_link':
        (b.BASE / '1.6.1').symlink_to(b.BASE / 'missing')
    elif bad == 'archive_link':
        source = b.archive.rename(b.archive.with_name('other.tar.gz'))
        b.archive.symlink_to(source)
    elif bad == 'archive_mode':
        b.archive.chmod(0o666)
    elif bad == 'base_mode':
        b.BASE.chmod(0o777)
    else:
        lock = os.open(b.BASE, os.O_DIRECTORY)
        fcntl.flock(lock, fcntl.LOCK_EX)
    before = set(b.BASE.rglob('*'))
    try:
        with pytest.raises((ValueError, OSError)):
            b.stage(build, b.archive)
    finally:
        if lock is not None:
            os.close(lock)
    assert before == set(b.BASE.rglob('*'))


@pytest.mark.parametrize('bundle,other', [(a, b) for a in SERIES for b in SERIES if a != b], indirect=['bundle'])
def test_cross_release_bundle_rejected_before_publication(bundle, other):
    b = bundle
    b.platform.freedesktop_os_release = lambda: {'ID': 'ubuntu', 'VERSION_ID': other}
    with pytest.raises(ValueError):
        b.stage('mobile-adaptive', b.archive)
    assert not list(b.BASE.iterdir())


def test_jammy_builder_preserves_script_and_stdin(tmp_path):
    # Simulate the transport across systemd 249, never start a system unit.
    script = (ROOT / 'scripts/prepare-ocserv-161.sh').read_text()
    launch = script[script.index('encoded=$('):script.index('\nbundle "$work/tree"')]
    assert '--expand-environment' not in launch
    assert 'DynamicUser=yes' in launch and 'PrivateNetwork=yes' in launch
    assert 'tarfile.data_filter' in script
    source = tmp_path / 'fixture'
    source.write_bytes(b'upstream input\0')
    prefix = '/opt/userrtm-ocserv/1.6.1-mobile-adaptive'
    shim = r'''
set -euo pipefail
work=$1
source_file=$2
prefix=$3
builder='value=literal; printf "%s|" "$value" "$0" "$1"; cat'
systemd-run() {
    [[ $* != *'$'* ]]
    while [[ $1 != /usr/bin/python3 ]]; do shift; done
    "$@"
}
'''
    subprocess.run(['bash', '-c', shim + launch, 'test', tmp_path, source, prefix], check=True)
    assert (tmp_path / 'programs.tar').read_bytes() == b'literal|build|' + prefix.encode() + b'|' + source.read_bytes()


def test_jammy_license_links_materialized_without_symlinks(tmp_path):
    import io
    import sys
    script = (ROOT / 'scripts/prepare-ocserv-161.sh').read_text()
    code = script.split("python3 -I -c '\nimport sys, tarfile", 1)[1].split("\n'\ncd src/", 1)[0]
    code = 'import sys, tarfile' + code
    root = 'ocserv-1.6.1/src/ccan/'
    for i, link in enumerate(('../licenses/CC0', '../../outside')):
        target = tmp_path / str(i)
        target.mkdir()
        stream = io.BytesIO()
        with tarfile.open(fileobj=stream, mode='w:xz') as ar:
            for name in ('example/test', 'licenses/CC0'):
                entry = tarfile.TarInfo(root + name)
                entry.size = 4
                ar.addfile(entry, io.BytesIO(b'text'))
            entry = tarfile.TarInfo(root + 'example/LICENSE')
            entry.type, entry.linkname = tarfile.SYMTYPE, link
            ar.addfile(entry)
        run = subprocess.run([sys.executable, '-I', '-c', code], cwd=target, input=stream.getvalue())
        assert (run.returncode == 0) == (i == 0)
        license_file = target / 'src' / root / 'example/LICENSE'
        assert not license_file.is_symlink()
        if not i:
            assert license_file.read_bytes() == b'text'
