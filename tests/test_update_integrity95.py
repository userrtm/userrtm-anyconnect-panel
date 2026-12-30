"""Crash a real child updater. All software, customer data and service commands are local fixtures."""
import json
import os
from pathlib import Path
import runpy
import shutil
import sys
from unittest.mock import patch

import pytest

import update_panel as u
from test_update_safety import CANDIDATE, ROOT, installation


def crash_on(env, name, *args):
    """No exception unwinding or writer cleanup, as on a hard shutdown."""
    pid = os.fork()
    if not pid:
        try:
            apply = u.apply_file

            def interrupt(target, state):
                apply(target, state)
                if target == u.FILES.get(name):
                    os._exit(95)

            u.apply_file = interrupt
            if name == 'health':
                u.wait_for_panel = lambda *_: os._exit(95)
            env.cli(*args)
        finally:
            os._exit(96)

    assert os.waitstatus_to_exitcode(os.waitpid(pid, 0)[1]) == 95
    assert u.pending_marker().is_file()


def boot():
    # The boot path must still work when the installed updater itself was replaced.
    unit, link, tool = u.boot_files()
    assert link.resolve(strict=True) == unit
    assert 'Before=ocserv.service' in unit.read_text()
    assert f'ExecStart=/usr/bin/python3 -I {tool} --resume-boot' in unit.read_text()
    main = runpy.run_path(str(tool))['main']
    main.__globals__.update({k: p for k, p in vars(u).items() if isinstance(p, Path)})
    main.__globals__.update(FILES=u.FILES, command=u.command,
                            urlopen=lambda *_a, **_kw: pytest.fail('Offline recovery used the network'),
                            wait_for_panel=lambda *_: pytest.fail('Boot recovery waited on a later unit'))
    with patch.object(sys, 'argv', [str(tool), '--resume-boot']), patch.object(os, 'geteuid', return_value=0):
        main()


@pytest.mark.parametrize('point', ['app.py', 'update_panel.py', 'VERSION', 'health'])
def test_interrupted_upgrade_restored_before_startup(installation, point):
    env = installation
    env.active.update(['ocserv.service', 'ocserv-nat.service'])
    crash_on(env, point, '--local', str(ROOT))
    assert u.read_status()['phase'] == 'interrupted'
    if point in ('VERSION', 'health'):
        assert all(path.read_bytes() == (ROOT / key).read_bytes() for key, path in u.FILES.items())
    else:
        assert u.FILES['VERSION'].read_bytes() == env.original[u.FILES['VERSION']]
    before = u.pending_marker().read_bytes()
    if point == 'VERSION':
        # A second shutdown during recovery must reuse the first, clean snapshot.
        crash_on(env, 'app.py', '--resume-boot')
        assert u.pending_marker().read_bytes() == before
    boot()
    assert u.read_status()['phase'] == 'rolled_back'
    assert all(path.read_bytes() == data for path, data in env.original.items())
    assert all((env.root / name).read_bytes() == data for name, data in env.retained.items())
    assert not any(path.exists() or path.is_symlink() for path in (*u.boot_files(), u.pending_marker()))
    assert not any(cmd[0] == 'systemctl' and cmd[1] in ('start', 'restart', 'stop', 'kill') for cmd in env.commands)


def test_retry_recovers_before_another_snapshot(installation):
    env = installation
    crash_on(env, 'app.py', '--local', str(ROOT))
    env.cli('--local', str(ROOT))
    assert u.read_status()['phase'] == 'installed'
    assert not u.pending_marker().exists()
    assert all(p.read_bytes() == (ROOT / k).read_bytes() for k, p in u.FILES.items())
    env.cli('--recover')
    assert all(p.read_bytes() == data for p, data in env.original.items())


def test_interrupted_rollback_keeps_the_last_confirmed_version(installation):
    env = installation
    env.cli('--local', str(ROOT))
    snapshot, = u.list_snapshots()
    crash_on(env, 'update_panel.py', '--rollback', snapshot['id'])
    boot()
    assert all(p.read_bytes() == (ROOT / name).read_bytes() for name, p in u.FILES.items())
    assert not u.pending_marker().exists()


@pytest.mark.parametrize('invalid', ['marker', 'snapshot', 'symlink'])
def test_untrusted_recovery_never_replaces_files_or_reports_current(installation, invalid):
    env = installation
    crash_on(env, 'VERSION', '--local', str(ROOT))
    marker = u.pending_marker()
    archive = u.CONFIG.with_name(json.loads(marker.read_bytes())['file'])
    if invalid == 'marker':
        marker.write_bytes(b'{}')
    elif invalid == 'snapshot':
        archive.write_bytes(archive.read_bytes() + b'altered')
    else:
        archive.unlink()
        archive.symlink_to(u.CONFIG)
    before = {p: p.read_bytes() for p in u.FILES.values()}
    with pytest.raises(ValueError):
        boot()
    with pytest.raises(ValueError), patch.object(u, 'update_candidate', side_effect=AssertionError):
        env.cli('--online')
    assert u.read_status()['phase'] == 'failed' and marker.exists()
    assert all(p.read_bytes() == data for p, data in before.items())
    assert not env.commands


def verified_candidate(monkeypatch):
    def fetch(version, revision, destination, **_):
        assert version == CANDIDATE
        for key in [*u.FILES, 'requirements.txt']:
            (destination / key).parent.mkdir(exist_ok=True, parents=True)
            shutil.copyfile(ROOT / key, destination / key)

    monkeypatch.setattr(u, 'update_candidate', lambda: (CANDIDATE, 'd' * 40))
    monkeypatch.setattr(u, 'fetch_release', fetch)


@pytest.mark.parametrize('crash', [False, True])
def test_version_only_update_cannot_be_mistaken_for_current(installation, monkeypatch, crash):
    env = installation
    verified_candidate(monkeypatch)
    # This is the on-disk state left by an older updater killed just after VERSION.
    u.FILES['VERSION'].write_text(CANDIDATE + '\n')
    if crash:
        crash_on(env, 'app.py', '--online')
        boot()
    else:
        env.cli('--online')
    assert u.read_status()['phase'] == 'installed'
    assert all(p.read_bytes() == (ROOT / name).read_bytes() for name, p in u.FILES.items())
    copies = list(env.backups.glob('*.zip'))
    assert len(copies) == 1
    env.commands.clear()
    env.cli('--online')
    assert u.read_status()['phase'] == 'current'
    assert list(env.backups.glob('*.zip')) == copies and not env.commands


def test_recovery_does_not_replace_later_service_configuration(installation):
    env = installation
    crash_on(env, 'VERSION', '--local', str(ROOT))
    u.BACKUP_TIMER.write_bytes(b'[Timer]\nOnBootSec=45min\n')
    with pytest.raises(ValueError, match='Configuration changed'):
        boot()
    assert u.pending_marker().is_file()
    assert u.BACKUP_TIMER.read_bytes().endswith(b'45min\n')
    assert u.read_status()['phase'] == 'failed'
