"""Online updates with the original legacy CLI and the incoming backup helper."""
import fcntl
import os
import sqlite3
import zipfile
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace

import pytest

import update_panel as u
from test_restore_integration import seed
from test_session_admission import fleet, gated, hook, installed
from test_update_integrity95 import boot, crash_on
from test_update_safety import ROOT, installation
from test_yt_upgrade import install_candidate, prior_updater


def assert_held(path, competing=fcntl.LOCK_SH):
    with Path(path).open('a') as other, pytest.raises(BlockingIOError):
        fcntl.flock(other, competing | fcntl.LOCK_NB)


@pytest.mark.parametrize('previous', ['1.8.87', '1.8.93'])
def test_original_online_updater_pins_data_without_blocking_admission(
        installation, gated, previous, tmp_path):
    legacy, before = prior_updater(previous, 'v' + previous)
    h, local, (east, _), _ = gated
    (h.USER_CONFIG_DIR / 'alice').write_text('max-same-clients = 1\n')
    original = h.META.read_bytes()
    legacy['CONFIG_LOCK'] = h.CONFIG_LOCK
    old_run = legacy['runpy'].run_path

    def load(path, *args, **kwargs):
        if str(path).endswith('ocserv-panel-helper'):
            assert Path(path).read_bytes() == (ROOT / 'helper/ocserv-panel-helper').read_bytes()
            return vars(h)
        return old_run(path, *args, **kwargs)

    legacy['runpy'] = SimpleNamespace(run_path=load)
    drain = h.settle_traffic_for_backup
    capture, copy, pack = h.backup_sources, h.backup_database_bytes, h.pack_backup
    seen = []

    def while_draining():
        assert_held(h.CONFIG_LOCK)
        with Path(h.CUSTOMER_LOCK).open('a') as check:
            fcntl.flock(check, fcntl.LOCK_EX | fcntl.LOCK_NB)
        seen.append('drain')
        drain()

    def while_reading(**kwargs):
        assert_held(h.CONFIG_LOCK)
        assert_held(h.CUSTOMER_LOCK, fcntl.LOCK_EX)
        seen.append('capture')
        return capture(**kwargs)

    def while_copying(path, **kwargs):
        if path == h.PANEL_DATABASE:
            assert_held(h.CONFIG_LOCK)
            assert hook(east.traffic, 800)
            assert not hook(local, 801)
            with closing(sqlite3.connect(path, timeout=0.1)) as writer:
                writer.execute("UPDATE admins SET password_hash='changed'")
                writer.commit()
            seen.append('copy')
        return copy(path, **kwargs)

    def while_packing(*args, **kwargs):
        assert_held(h.CONFIG_LOCK)
        assert hook(east.traffic, 800, event='disconnect')
        assert hook(local, 802)
        assert not hook(east.traffic, 803)
        seen.append('pack')
        return pack(*args, **kwargs)

    h.settle_traffic_for_backup = while_draining
    h.backup_sources, h.backup_database_bytes, h.pack_backup = while_reading, while_copying, while_packing
    install_candidate(legacy)
    assert seen == ['drain', 'capture', 'copy', 'pack']
    assert u.read_status()['phase'] == 'installed'
    assert all(path.read_bytes() == (ROOT / name).read_bytes() for name, path in u.FILES.items())
    archive, = h.BACKUP_DIR.glob('userrtm-panel-pre-update-*.zip')
    snapshot = tmp_path / 'saved.db'
    with zipfile.ZipFile(archive) as bundle:
        assert bundle.testzip() is None
        assert bundle.read('root/' + h.BACKUP_META) == original
        snapshot.write_bytes(bundle.read('root/' + h.BACKUP_PANEL_DB))
    with closing(sqlite3.connect(snapshot)) as saved, closing(sqlite3.connect(h.PANEL_DATABASE)) as live:
        assert saved.execute('SELECT password_hash FROM admins').fetchone() == ('hash',)
        assert live.execute('SELECT password_hash FROM admins').fetchone() == ('changed',)
    assert hook(local, 802, event='disconnect')
    installation.cli('--recover')
    assert all(p.read_bytes() == data for p, data in before.items())


@pytest.mark.parametrize('kind', ['closed', 'replaced', 'other-thread', 'other-process'])
def test_legacy_update_cannot_consume_an_unrelated_lock(installed, kind):
    h = installed
    seed(h, 'alice')
    path = h.BACKUP_DIR / 'userrtm-panel-pre-update-1234567890123456789.zip'
    with h.CUSTOMER_LOCK.open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if kind == 'closed':
            lock.close()
        if kind == 'replaced':
            moved = h.CUSTOMER_LOCK.rename(h.CUSTOMER_LOCK.with_suffix('.saved'))
            Path(h.CUSTOMER_LOCK).touch()
        if kind == 'other-thread':
            with ThreadPoolExecutor(max_workers=1) as pool, pytest.raises(RuntimeError, match='customer lock'):
                pool.submit(h.create_backup, path).result(timeout=5)
        elif kind == 'other-process':
            pid = os.fork()
            if not pid:
                try:
                    h.create_backup(path)
                except RuntimeError as err:
                    os._exit(0 if 'customer lock' in str(err) else 1)
                finally:
                    os._exit(2)
            assert os.waitstatus_to_exitcode(os.waitpid(pid, 0)[1]) == 0
        else:
            with pytest.raises(RuntimeError, match='customer lock'):
                h.create_backup(path)
        if not lock.closed:
            assert_held(moved if kind == 'replaced' else h.CUSTOMER_LOCK)
        assert not path.exists()


@pytest.mark.parametrize('target', ['restore', 'external', 'lookalike'])
def test_only_reserved_destination_can_release_the_callers_lock(installed, target, tmp_path):
    h = installed
    seed(h, 'alice')
    path = dict(restore=None, external=tmp_path / 'userrtm-panel-pre-update-1234567890123456789.zip',
                lookalike=h.BACKUP_DIR / 'userrtm-panel-pre-update-temp.zip')[target]
    with h.CUSTOMER_LOCK.open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        assert h.create_backup(path)[0].is_file()
        assert_held(h.CUSTOMER_LOCK)


@pytest.mark.parametrize('point', ['update_panel.py', 'app.py', 'VERSION'])
def test_interrupted_1895_upgrade_restores_complete_1895_and_retries(installation, point):
    _, before = prior_updater('1.8.95', 'v1.8.95')
    assert before[u.FILES['VERSION']] != (ROOT / 'VERSION').read_bytes()
    crash_on(installation, point, '--local', str(ROOT))
    assert u.read_status()['phase'] == 'interrupted'
    boot()
    assert u.read_status()['phase'] == 'rolled_back'
    assert all(p.read_bytes() == data for p, data in before.items())
    installation.cli('--local', str(ROOT))
    assert u.read_status()['phase'] == 'installed'
    assert all(p.read_bytes() == (ROOT / n).read_bytes() for n, p in u.FILES.items())
    installation.cli('--recover')
    assert all(p.read_bytes() == data for p, data in before.items())
    assert all((installation.root / n).read_bytes() == data for n, data in installation.retained.items())
