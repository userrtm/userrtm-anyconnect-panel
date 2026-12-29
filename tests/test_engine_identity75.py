"""Private fake service namespace. No host systemd or executable is invoked."""
import hashlib
import os
from pathlib import Path
import subprocess
from types import SimpleNamespace

import pytest

from test_restore_integration import load_module


VARIANTS = ('stock', 'oneconnect', 'sleep', 'mobile', 'mobile-recovery', 'mobile-adaptive')
MARKERS = (b'Clavister OneConnect/', b'X-CSTP-TCP-Keepalive: false\r\n',
           b'mobile CSTP grace and DTLS fallback active', b'iOS DTLS downlink checks active',
           b'iOS adaptive DTLS size checks active')
SHOW = ['/usr/bin/systemctl', 'show', '-p', 'ActiveState', '-p', 'MainPID',
        '-p', 'InvocationID', 'ocserv.service']


def sums(binary):
    root = binary.parent.parent
    names = ('bin/occtl', 'bin/ocpasswd', 'sbin/ocserv', 'sbin/ocserv-worker', 'libexec/ocserv-fw')
    (root / 'SHA256SUMS').write_text(''.join(
        hashlib.sha256((root / name).read_bytes() if name.startswith('sbin/') else b'aux').hexdigest()
        + '  ' + name + '\n' for name in names))


def fake_elf(path, code):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b'\x7fELF' + code)
    path.chmod(0o755)
    return path


def point(view, path):
    view.parent.mkdir(parents=True, exist_ok=True)
    view.unlink(missing_ok=True)
    view.symlink_to(path)


def host(tmp_path, build):
    h = load_module('identity_helper', 'helper/ocserv-panel-helper')
    untrusted = set()

    class RootPath(type(Path())):
        def lstat(self):
            entry = super().lstat()
            return SimpleNamespace(st_uid=int(self in untrusted), **{
                key: getattr(entry, key) for key in ('st_mode', 'st_nlink', 'st_size', 'st_dev', 'st_ino', 'st_ctime_ns')})

    root = h._ENGINE_ROOT = RootPath(tmp_path / 'host')
    system = fake_elf(root / 'usr/sbin/ocserv', b'system')
    system_worker = fake_elf(system.with_name('ocserv-worker'), b'system worker')
    binary, worker = system, system_worker
    version = '1.3.0'
    if build != 'system':
        version = '1.6.1'
        folder = version if build == 'stock' else version + '-' + build
        binary = fake_elf(root / 'opt/userrtm-ocserv' / folder / 'sbin/ocserv', b'upstream')
        worker = fake_elf(binary.with_name('ocserv-worker'), b' '.join(MARKERS[:VARIANTS.index(build)]))
        sums(binary)
    proc = root / 'proc/123'
    exe = proc / 'exe'
    view = proc / 'root/usr/sbin/ocserv'
    mounted = view.with_name('ocserv-worker')
    point(exe, binary)
    point(view, binary)
    point(mounted, worker)
    compiled = proc / 'root' / worker.relative_to(root)
    if build != 'system':
        point(compiled, worker)
    # A local CLI may select a different 1.6.1 variant than systemd.
    point(root / 'usr/local/sbin/ocserv', system)
    state = SimpleNamespace(h=h, binary=binary, worker=worker, system=system, system_worker=system_worker,
                            proc=proc, exe=exe, view=view, mounted=mounted, compiled=compiled, bad=untrusted, calls=[],
                            show='ActiveState=active\nMainPID=123\nInvocationID=' + 'a'*32 + '\n',
                            version=version, output=f'OpenConnect VPN Server {version}\nGnuTLS 3.8.0\n', code=0,
                            change=lambda: None)

    def command(args, *, timeout):
        state.calls.append(args)
        assert timeout <= 1
        if args == SHOW:
            return SimpleNamespace(returncode=0, stdout=state.show, stderr='')
        assert args == [str(binary), '--version']
        state.change()
        return SimpleNamespace(returncode=state.code, stdout='', stderr=state.output)

    h.run = command
    return state


@pytest.mark.parametrize('variant', ('system', *VARIANTS))
def test_identifies_actual_service_and_its_worker(tmp_path, variant):
    s = host(tmp_path, variant)
    hashes = b''.join(hashlib.sha256(path.read_bytes()).digest() for path in (s.binary, s.worker))
    expected = {'version': s.version, 'build': variant, 'digest': hashlib.sha256(hashes).hexdigest()}
    assert s.h.running_ocserv_engine() == expected
    assert s.calls == [SHOW, [str(s.binary), '--version'], SHOW]


def test_same_version_and_daemon_can_hide_a_different_worker(tmp_path):
    a = host(tmp_path / 'a', 'mobile')
    b = host(tmp_path / 'b', 'mobile-recovery')
    assert a.binary.read_bytes() == b.binary.read_bytes()
    assert a.h.running_ocserv_engine()['digest'] != b.h.running_ocserv_engine()['digest']


@pytest.mark.parametrize('variant', ('system', *VARIANTS))
def test_vhost_check_uses_the_mounted_daemon_instead_of_the_cli(tmp_path, variant):
    s = host(tmp_path, variant)
    binary, pid, invocation, stamp = s.h.active_config_daemon()
    assert binary == str(s.binary) and pid == '123' and invocation == 'a' * 32
    assert stamp == s.h._engine_stamp(s.binary.lstat())
    assert s.calls == [SHOW, SHOW]
    s.bad.add(s.binary)
    with pytest.raises(ValueError):
        s.h.active_config_daemon()


def test_vhost_check_rejects_replaced_daemon(tmp_path):
    s = host(tmp_path, 'stock')
    point(s.view, s.system)
    with pytest.raises(ValueError):
        s.h.active_config_daemon()
    point(s.exe, fake_elf(s.proc / 'replacement', b'replacement'))
    with pytest.raises(ValueError):
        s.h.active_config_daemon()


def test_optional_packaged_worker_and_build_with_private_worker(tmp_path):
    s = host(tmp_path / 'a', 'system')
    s.worker.unlink()
    s.mounted.unlink()
    s.output = 'ocserv 1.3.0-1ubuntu1'
    assert s.h.running_ocserv_engine() == {'version': '1.3.0', 'build': 'system', 'digest': None}
    s = host(tmp_path / 'b', 'sleep')
    s.system_worker.unlink()
    s.mounted.unlink()
    assert s.h.running_ocserv_engine()['build'] == 'sleep'
    s.compiled.unlink()
    assert s.h.running_ocserv_engine() is None


@pytest.mark.parametrize('fault', [
    'inactive', 'no-pid', 'bad-invocation', 'duplicate', 'deleted', 'moved', 'unknown',
    'mount', 'other-worker', 'compiled-worker', 'missing-worker', 'other-build', 'incomplete', 'wrong-digest',
    'truncated', 'untrusted', 'unsafe-parent', 'untrusted-worker', 'untrusted-manifest',
    'writable-worker', 'symbolic', 'ambiguous', 'fifo', 'oversize', 'bad-elf', 'legacy-keepalive',
])
def test_never_runs_an_unverified_candidate(tmp_path, fault):
    s = host(tmp_path, 'mobile-recovery')
    meta = s.binary.parent.parent / 'SHA256SUMS'
    if fault == 'inactive':
        s.show = s.show.replace('=active', '=activating')
    elif fault == 'no-pid':
        s.show = s.show.replace('PID=123', 'PID=0')
    elif fault == 'bad-invocation':
        s.show = s.show.replace('a'*32, '??')
    elif fault == 'duplicate':
        s.show += 'MainPID=123\n'
    elif fault == 'deleted':
        s.binary.unlink()
    elif fault == 'moved':
        old = s.binary.rename(s.binary.with_name('previous'))
        point(s.exe, old)
        fake_elf(s.binary, b'new package')
    elif fault == 'unknown':
        other = fake_elf(s.binary.with_name('unrecognized'), b'other')
        point(s.exe, other)
        point(s.view, other)
    elif fault == 'mount':
        point(s.view, s.system)
    elif fault == 'other-worker':
        point(s.mounted, s.system_worker)
    elif fault == 'compiled-worker':
        point(s.compiled, s.system_worker)
    elif fault == 'missing-worker':
        s.mounted.unlink()
    elif fault == 'other-build':
        fake_elf(s.worker, b''.join(MARKERS))
        sums(s.binary)
    elif fault == 'incomplete':
        fake_elf(s.worker, MARKERS[3])
        sums(s.binary)
    elif fault == 'legacy-keepalive':
        fake_elf(s.worker, s.worker.read_bytes() + b'X-CSTP-TCP-Keepalive: true')
        sums(s.binary)
    elif fault == 'wrong-digest':
        fake_elf(s.worker, s.worker.read_bytes() + b'changed')
    elif fault == 'truncated':
        meta.write_text('broken')
    elif fault == 'untrusted':
        s.bad.add(s.binary)
    elif fault == 'unsafe-parent':
        s.binary.parent.chmod(0o775)
    elif fault == 'untrusted-worker':
        s.bad.add(s.worker)
    elif fault == 'untrusted-manifest':
        s.bad.add(meta)
    elif fault == 'writable-worker':
        s.worker.chmod(0o777)
    elif fault == 'symbolic':
        old = s.binary.rename(s.binary.with_name('real'))
        point(s.binary, old)
    elif fault == 'ambiguous':
        point(s.h._ENGINE_ROOT / 'opt/userrtm-ocserv/1.6.1/sbin/ocserv', s.binary)
    elif fault == 'fifo':
        s.worker.unlink()
        os.mkfifo(s.worker)
    elif fault == 'oversize':
        with s.worker.open('r+b') as handle:
            handle.truncate(32 * 1024 * 1024 + 1)
    elif fault == 'bad-elf':
        s.binary.write_bytes(b'#!/bin/sh')
    assert s.h.running_ocserv_engine() is None
    assert all(call == SHOW for call in s.calls)


@pytest.mark.parametrize('change', ['pid', 'invocation', 'binary', 'worker', 'manifest', 'view', 'mount', 'compiled'])
def test_replacement_during_measurement_is_not_accepted(tmp_path, change):
    s = host(tmp_path, 'oneconnect')

    def swap():
        if change == 'pid':
            s.show = s.show.replace('123', '234')
        elif change == 'invocation':
            s.show = s.show.replace('a'*32, 'b'*32)
        elif change in ('binary', 'worker'):
            path = getattr(s, change)
            fake_elf(path.with_name('new'), path.read_bytes()[4:]).replace(path)
        elif change == 'manifest':
            (s.binary.parent.parent / 'SHA256SUMS').unlink()
        elif change == 'view':
            point(s.view, s.system)
        elif change == 'compiled':
            point(s.compiled, s.system_worker)
        else:
            point(s.mounted, s.system_worker)

    s.change = swap
    assert s.h.running_ocserv_engine() is None


@pytest.mark.parametrize('reply', ['GnuTLS 1.6.1', 'ocserv 1.3.0', 'ocserv 1.6.1<script>',
                                  'ocserv 1.6.1\nocserv 1.6.1', 'ocserv 1.6.1.1', 'ocserv 1.6.1\n'+'X'*16384],
                         ids=['wrong-program', 'wrong-version', 'html', 'duplicate', 'suffix', 'huge'])
def test_unexpected_report_never_reaches_display(tmp_path, reply):
    s = host(tmp_path, 'stock')
    s.output = reply
    assert s.h.running_ocserv_engine() is None


def test_optional_failure_does_not_change_service(tmp_path):
    s = host(tmp_path, 'stock')
    s.code = 1
    assert s.h.running_ocserv_engine() is None

    def timeout(*args, **kwargs):
        raise subprocess.TimeoutExpired('systemctl', 1)

    s.h.run = timeout
    assert s.h.running_ocserv_engine() is None
    s.h.run = lambda *a, **k: pytest.fail('host command with no candidate')
    s.bad.add(s.system)
    assert s.h.running_ocserv_engine() is None
    s.system.unlink()
    assert s.h.running_ocserv_engine() is None
