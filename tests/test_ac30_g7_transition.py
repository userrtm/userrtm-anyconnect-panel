"""G7: couple archive capacity to real child-process crashes on disposable installations.

The ordinary test needs no Git history. For a release check set AC30_G7_PRIOR to
1.8.87 or 1.8.94 and supply that local tag or USERRTM_PRIOR_1887 / USERRTM_PRIOR_1894.
Run cross-version diagnostics with pytest -o 'python_functions=diagnose_* measure_* stable_*'
on this file. The mixed-updater case uses the actual disk contents. The admission
case runs the original updater against the incoming release's helper.
"""
import json
import os
import runpy
import sys
import time
import zipfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest

import update_panel as u
from test_session_admission import fleet, gated, hook, installed
from test_update_integrity95 import boot, crash_on
from test_update_safety import CANDIDATE, ROOT, installation
from test_yt_upgrade import install_candidate, prior_updater


def offline_recover():
    """Execute the actual standalone tool saved by prepare_recovery, even after downgrade."""
    path = u.FILES['helper/ocserv-panel-helper'].with_name('userrtm-panel-recover')
    main = runpy.run_path(str(path))['main']
    main.__globals__.update({k: p for k, p in vars(u).items() if isinstance(p, Path)})
    main.__globals__.update(FILES=u.FILES, command=u.command, wait_for_panel=u.wait_for_panel,
                            urlopen=lambda *_a, **_kw: pytest.fail('Recovery attempted network I/O'))
    with patch.object(sys, 'argv', [str(path), '--recover']), patch.object(os, 'geteuid', return_value=0):
        main()


def test_retry_at_archive_limit_preserves_pre_crash_backup_and_later_data(installation):
    env = installation
    prior = os.environ.get('AC30_G7_PRIOR')
    before = prior_updater(prior, 'v' + prior)[1] if prior else env.original
    env.active.update(['ocserv.service', 'ocserv-nat.service'])
    # The fixture injects env.retained as the helper's virtual file tree. Alice's
    # device limit is in the separate customer budget. All other entries count.
    limit = runpy.run_path(str(ROOT / 'helper/ocserv-panel-helper'))['BACKUP_GENERAL_FILES']
    for i in range(limit - len(env.retained) + 1):
        env.retained[f'etc/ocserv-panel/test-{i}'] = b'fixture'
    crash_on(env, 'app.py', '--local', str(ROOT))
    archive, = env.backups.glob('*.zip')
    saved = archive.read_bytes()
    with zipfile.ZipFile(archive) as z:
        assert len(z.infolist()) == limit + 2  # Customer limit and manifest.
        assert z.testzip() is None
        assert z.read('root/etc/ocserv-panel/users.json') == env.retained['etc/ocserv-panel/users.json']
    marker = u.recovery_marker().read_bytes()
    snapshot = u.CONFIG.with_name(json.loads(marker)['file'])
    original = snapshot.read_bytes()

    # One new data file after the crash puts the next backup over capacity.
    # Recovery must complete offline before that second capture is attempted.
    extra = 'etc/ocserv-panel/after-crash'
    env.retained[extra] = b'later data'
    (env.root / extra).write_bytes(env.retained[extra])
    with pytest.raises(ValueError, match='too many files'):
        env.cli('--local', str(ROOT))
    assert u.read_status()['phase'] == 'failed' and not u.pending_marker().exists()
    assert all(p.read_bytes() == data for p, data in before.items())
    assert u.recovery_marker().read_bytes() == marker and snapshot.read_bytes() == original
    assert list(env.backups.glob('*.zip')) == [archive] and archive.read_bytes() == saved
    assert (env.root / extra).read_bytes() == env.retained[extra]
    assert not any(c[0] == 'systemctl' and c[1] in ('stop', 'restart', 'kill', 'reload')
                   and c[-1] in ('ocserv.service', 'ocserv-nat.service') for c in env.commands)


@pytest.mark.parametrize('previous', ['1.8.87', '1.8.94'])
@pytest.mark.parametrize('retry', ['boot', 'candidate', 'installed'])
def diagnose_interrupted_first_upgrade(installation, previous, retry):
    """Distinguish a current installer retry from the on-disk updater still in use."""
    env = installation
    _, before = prior_updater(previous, 'v' + previous)
    crash_on(env, 'app.py', '--local', str(ROOT))
    assert u.FILES['app.py'].read_bytes() == (ROOT / 'app.py').read_bytes()
    assert u.FILES['VERSION'].read_text().strip() == previous
    if retry == 'boot':
        boot()
    else:
        if retry == 'candidate':
            env.cli('--local', str(ROOT))
        else:
            # Load whichever CLI survived the crash. A stale updater in this
            # position must still fail the end-to-end rollback checks below.
            installed = runpy.run_path(str(u.FILES['update_panel.py']))['main'].__globals__
            installed.update({k: p for k, p in vars(u).items() if isinstance(p, Path)})
            installed.update(FILES=u.FILES, command=u.command, wait_for_panel=u.wait_for_panel)
            install_candidate(installed)
        assert u.read_status()['phase'] == 'installed'
        assert all(p.read_bytes() == (ROOT / name).read_bytes() for name, p in u.FILES.items())
        stale = u.pending_marker().exists()
        if stale:
            boot()
            assert all(p.read_bytes() == data for p, data in before.items())
        offline_recover()
        mixed = [name for name, p in u.FILES.items() if p.read_bytes() != before[p]]
        assert (stale, mixed) == (False, []), 'Stale transaction or mixed offline rollback'
    assert all(p.read_bytes() == data for p, data in before.items())
    assert all((env.root / name).read_bytes() == data for name, data in env.retained.items())
    assert not u.pending_marker().exists()


@pytest.mark.parametrize('previous', ['1.8.87', '1.8.94'])
def diagnose_legacy_version_first_repaired_by_new_installer(installation, previous):
    """The older updater publishes VERSION first. Confirm the new installer repairs it."""
    old, before = prior_updater(previous, 'v' + previous)
    pid = os.fork()
    if not pid:
        try:
            apply = old['apply_file']

            def interrupt(target, state):
                apply(target, state)
                if target == u.FILES['VERSION']:
                    os._exit(95)

            old['apply_file'] = interrupt
            install_candidate(old)
        finally:
            os._exit(96)
    assert os.waitstatus_to_exitcode(os.waitpid(pid, 0)[1]) == 95
    assert u.FILES['VERSION'].read_text().strip() == CANDIDATE
    assert u.FILES['update_panel.py'].read_bytes() == before[u.FILES['update_panel.py']]
    install_candidate(old)
    assert u.read_status()['phase'] == 'current'
    assert u.FILES['app.py'].read_bytes() != (ROOT / 'app.py').read_bytes()
    installation.cli('--local', str(ROOT))
    assert all(p.read_bytes() == (ROOT / name).read_bytes() for name, p in u.FILES.items())
    offline_recover()
    assert all(p.read_bytes() == data for p, data in before.items())


@pytest.mark.parametrize('version', ['1.8.87', '1.8.94', CANDIDATE])
def measure_first_upgrade_admission(installation, gated, monkeypatch, version):
    """Keep the incoming helper and admission hook fixed while varying the updater."""
    h, local, *_ = gated
    (h.USER_CONFIG_DIR / 'alice').write_text('max-same-clients = 1\n')
    cli = vars(u) if version == CANDIDATE else prior_updater(version, 'v' + version)[0]
    monkeypatch.setitem(cli, 'runpy', SimpleNamespace(run_path=lambda _: vars(h)))
    pack = h.pack_backup
    observed = []

    def during_pack(*args, **kwargs):
        start = time.monotonic()
        observed.append(hook(local, 896))
        print(f'updater={version} admitted={observed[-1]} seconds={time.monotonic() - start:.4f}')
        return pack(*args, **kwargs)

    assert hook(local, 895) and hook(local, 895, event='disconnect')
    h.pack_backup = during_pack
    cli['data_backup'](ROOT / 'helper/ocserv-panel-helper')
    if observed == [True]:
        assert hook(local, 896, event='disconnect')
    assert hook(local, 897)
    assert observed == [True], 'Valid admission blocked during archive packaging'


@pytest.mark.parametrize('route', ['installed-online', 'candidate-local'])
def stable_same_version_repair_then_manual_rollback(installation, route):
    """Repair a legacy tree whose VERSION was already replaced before an interruption."""
    old, before = prior_updater('1.8.95', 'v1.8.95')
    # These are same-version repairs. The regular upgrade matrix separately
    # checks a clean 1.8.95 -> candidate upgrade with its original VERSION.
    version = u.FILES['VERSION']
    version.write_bytes((ROOT / 'VERSION').read_bytes())
    before[version] = version.read_bytes()
    assert before[u.FILES['app.py']] != (ROOT / 'app.py').read_bytes()
    if route == 'candidate-local':
        crash_on(installation, 'app.py', '--local', str(ROOT))
    else:
        pid = os.fork()
        if not pid:
            try:
                apply = old['apply_file']

                def interrupt(target, state):
                    apply(target, state)
                    if target == u.FILES['app.py']:
                        os._exit(95)

                old['apply_file'] = interrupt
                install_candidate(old)
            finally:
                os._exit(96)
        assert os.waitstatus_to_exitcode(os.waitpid(pid, 0)[1]) == 95
    assert u.pending_marker().is_file() and u.read_status()['phase'] == 'interrupted'
    boot()
    assert not u.pending_marker().exists() and u.read_status()['phase'] == 'installed'
    assert all(p.read_bytes() == (ROOT / name).read_bytes() for name, p in u.FILES.items())
    snapshot, = u.list_snapshots()
    assert snapshot['version'] == CANDIDATE
    installation.cli('--rollback', snapshot['id'])
    assert u.read_status()['phase'] == 'rolled_back' and not u.pending_marker().exists()
    assert all(p.read_bytes() == data for p, data in before.items())
    assert all((installation.root / n).read_bytes() == data for n, data in installation.retained.items())
