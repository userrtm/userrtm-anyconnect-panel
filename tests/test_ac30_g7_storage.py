"""Private archive paths, bounded listing, retention and storage warnings on disposable hosts."""
import base64
import io
import json
import os
import tarfile
import zipfile
from types import SimpleNamespace
from unittest.mock import patch

import pytest

import update_panel as u
from test_restore_integration import installed, seed
from test_storage80 import copies
from test_telegram_api import BASE, admin
from test_update_safety import installation


@pytest.fixture
def local(installed):
    seed(installed, 'alice')
    return installed


@pytest.mark.parametrize('operation', ['create', 'stage', 'quarantine'])
def test_linked_directory_never_touched(local, tmp_path, operation):
    h = local
    _, incoming = h.create_backup(tmp_path / 'old.zip')
    if h.BACKUP_DIR.exists():
        h.BACKUP_DIR.rmdir()
    outside = tmp_path / 'unrelated'
    outside.mkdir()
    outside.chmod(0o755)
    h.BACKUP_DIR.symlink_to(outside)
    h.start_backup_worker = lambda *a, **kw: pytest.fail('must not launch restore')
    with pytest.raises((ValueError, OSError, RuntimeError)):
        if operation == 'create':
            h.create_backup()
        elif operation == 'stage':
            h.action(dict(op='restore_panel_backup', archive_b64=base64.b64encode(incoming).decode()))
        else:
            h.quarantine_snapshot()
    assert outside.stat().st_mode & 0o777 == 0o755 and not list(outside.iterdir())


def test_interrupted_software_temp_is_local_only(local):
    h = local
    path = h.CONFIG.with_name('.userrtm-panel-update-backup-1234567890.tar.gz-leftover')
    path.write_bytes(b'local-rollback-only')
    _, data = h.create_backup()
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        assert not any(path.name in name for name in archive.namelist())
    assert path.read_bytes() == b'local-rollback-only'


def history(h):
    h.BACKUP_DIR.mkdir(mode=0o700, exist_ok=True)
    for i in range(30):
        path = h.BACKUP_DIR / f'userrtm-panel-20261015-112233-{i:08x}.zip'
        path.write_bytes(b'fixture')
        path.chmod(0o600)
        os.utime(path, (100+i, 100+i))
    return sorted(h.BACKUP_DIR.iterdir())


def test_separate_destination_does_not_prune_or_overwrite(local, tmp_path):
    h = local
    previous = history(h)
    path, raw = h.create_backup(tmp_path / 'external.zip')
    assert all(p.exists() for p in previous)
    assert path.stat().st_mode & 0o777 == 0o600
    with pytest.raises(FileExistsError):
        h.create_backup(path)
    assert path.read_bytes() == raw


def test_rotation_only_counts_managed_regular_files(local, tmp_path):
    h = local
    previous = history(h)
    target = tmp_path / 'private'
    target.write_bytes(b'unrelated')
    for num, kind in enumerate(('symlink', 'hardlink', 'foreign')):
        item = h.BACKUP_DIR / f'userrtm-panel-20261112-010203-{num:08x}.zip'
        if kind == 'symlink':
            item.symlink_to(target)
        elif kind == 'hardlink':
            os.link(target, item)
        else:
            item.with_name('userrtm-panel-personal.zip').write_bytes(b'manual export')
    path, _ = h.create_backup()
    assert path.exists() and not previous[0].exists() and all(p.exists() for p in previous[1:])
    assert target.read_bytes() == b'unrelated'
    assert h.BACKUP_DIR.stat().st_mode & 0o777 == 0o700


def test_collision_and_disk_full_leave_prior_copy_in_place(local):
    h = local
    previous = history(h)
    with pytest.raises(FileExistsError):
        h.create_backup(previous[-1])
    h.os.fsync = lambda fd: (_ for _ in ()).throw(OSError(28, 'no space'))
    with pytest.raises(OSError):
        h.create_backup()
    assert sorted(h.BACKUP_DIR.iterdir()) == previous
    assert all(p.read_bytes() == b'fixture' for p in previous)


def test_swapped_upload_cannot_be_read_or_removed(local, tmp_path):
    h = local
    good, _ = h.create_backup()
    link = h.BACKUP_DIR / 'restore-upload-1234567890abcdef.zip'
    link.symlink_to(good)
    h.apply_backup_archive = lambda *_: pytest.fail('untrusted path reached restore')
    h.sys.argv = ['helper', '--restore-file', str(link)]
    with pytest.raises(RuntimeError):
        h.main()
    assert good.is_file() and link.is_symlink()


def legacy(index, version=b'1.8.30'):
    path = u.CONFIG.with_name(f'userrtm-panel-update-backup-{index}.tar.gz')
    with tarfile.open(path, 'w:gz') as archive:
        for name in ('VERSION', 'app.py', 'update_panel.py'):
            member = tarfile.TarInfo(str((u.APP / name).relative_to('/')))
            data = version if name == 'VERSION' else b'# earlier software'
            member.size = len(data)
            archive.addfile(member, io.BytesIO(data))
    path.chmod(0o600)
    return path


def test_partial_history_does_not_displace_complete_fallback(installation):
    env = installation
    paths = copies(env, 2)
    older = [legacy(9000000000000000000 + n) for n in range(3)]
    env.cli('--snapshot-keep', '3')
    u.prune_software_archives()
    assert all(p.exists() for p in paths + older)
    assert len(u.list_snapshots()) == 5


def test_listing_stops_at_thirty_private_copies_and_filters_bad_metadata(installation):
    for i in range(80):
        legacy(1000000000 + i)
    legacy(1000000080).chmod(0o644)
    legacy(1000000081, b'not-for-display')
    broken = legacy(1000000082)
    broken.write_bytes(b'damaged')
    with patch.object(tarfile, 'open', wraps=tarfile.open) as op:
        rows = u.list_snapshots()
    assert len(rows) == 30 and op.call_count <= 32
    assert all(r['version'] == '1.8.30' for r in rows)
    assert rows[0]['id'] == '1000000079' and rows[-1]['id'] == '1000000050'
    assert broken.read_bytes() == b'damaged'


def storage(h):
    h.run = lambda *a, **kw: SimpleNamespace(returncode=0, stdout=json.dumps({
        'snapshot_count': 3, 'snapshot_bytes': 456, 'keep': 0, 'warning': False,
        'free_bytes': 9 * 1024**3, 'total_bytes': 10 * 1024**3, 'used_bytes': 1024**3,
    }))
    return h.locked_action({'op': 'snapshot_storage'})


@pytest.mark.parametrize('kind', ['customer', 'file', 'expanded', 'ordinary', 'zip'])
def test_storage_headroom_is_read_only_and_independent_of_disk(local, kind):
    h = local
    path, _ = h.create_backup()
    assert not storage(h)['capacity_warning']
    if kind == 'customer':
        h.BACKUP_CUSTOMER_FILES = 5
        for n in range(3):
            (h.USER_CONFIG_DIR / f'user{n}').touch()
    elif kind == 'file':
        h.BACKUP_FILE_BYTES = h.PANEL_DATABASE.stat().st_size
    elif kind == 'expanded':
        h.BACKUP_EXPANDED_BYTES = h.PANEL_DATABASE.stat().st_size
    elif kind == 'ordinary':
        h.BACKUP_GENERAL_FILES = 5
    else:
        h.BACKUP_ZIP_BYTES = path.stat().st_size
    h.backup_sources = h.pack_backup = lambda *a, **kw: pytest.fail('should not create or read backups')
    result = storage(h)
    assert result['capacity_warning'] and not result['warning']
    assert result['capacity_kind'] == kind and result['capacity_percent'] >= 80
    assert result['local_count'] == 1 and result['local_bytes'] == path.stat().st_size
    assert list(h.BACKUP_DIR.iterdir()) == [path]


def test_low_space_on_separate_backup_mount_and_public_projection(local, admin, monkeypatch):
    h = local
    h.create_backup()
    disk = SimpleNamespace(total=10**9, used=999999999, free=1)
    monkeypatch.setattr(h.shutil, 'disk_usage', lambda path: disk if isinstance(path, int) or path == h.BACKUP_DIR
                        else SimpleNamespace(total=10**9, free=900000000, used=10**8))
    result = storage(h)
    assert result['warning'] and result['free_bytes'] == 1 and not result['capacity_warning']
    panel, client = admin
    monkeypatch.setattr(panel, 'helper', lambda *_: dict(result, secret='private-value'))
    response = client.get('/api/versions/storage', base_url=BASE)
    assert response.status_code == 200 and response.cache_control.no_store
    assert response.json == result
    assert 'alice' not in response.text and 'private-value' not in response.text


def test_stale_customer_staging_is_excluded_but_user_files_remain(local):
    h = local
    leftovers = ('etc/ocserv/.ocpasswd-qv7cw3nb', 'etc/ocserv/.ocpasswd-reset-7vjc70i9/ocpasswd',
                 'etc/ocserv/.bulk-lock-lm4cu2s4/ocpasswd', 'etc/ocserv-panel/.users.yid8shkd',
                 'etc/ocserv-panel/.customer-change-xn8evshz/users.json',
                 'etc/ocserv/config-per-user/.client-limit.5ld52sdh',
                 'var/lib/ocserv-panel/.network.abcd1234', 'etc/ocserv-panel/.nodes.json-abcdef12')
    for name in leftovers:
        path = h.Path('/') / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b'old-test-credential')
    custom = h.META.with_name('.users.example-settings')
    custom.write_bytes(b'keep this file')
    _, data = h.create_backup()
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        assert not any('root/' + name in archive.namelist() for name in leftovers)
        assert archive.read('root/etc/ocserv-panel/.users.example-settings') == custom.read_bytes()
    assert all((h.Path('/') / name).read_bytes() == b'old-test-credential' for name in leftovers)


def test_manual_selection_also_checks_privacy(installation, monkeypatch):
    legacy(1000000000).chmod(0o644)
    monkeypatch.setattr(u, 'apply_release', lambda *_: pytest.fail('must not apply a public snapshot'))
    with pytest.raises(ValueError):
        u.rollback_snapshot('1000000000')


def test_pending_update_defers_opt_in_cleanup(installation):
    env = installation
    paths = copies(env, 5)
    env.cli('--snapshot-keep', '3')
    u.pending_marker().write_bytes(b'pending')
    u.prune_software_archives()
    assert all(p.exists() for p in paths)


def test_legacy_and_sealed_zip_estimates_exclude_envelope(local):
    h = local
    h.BACKUP_DIR.mkdir(mode=0o700)
    legacy_zip = h.BACKUP_DIR / 'userrtm-panel-20261015-112233.zip'
    legacy_zip.write_bytes(b'old fixture')
    legacy_zip.chmod(0o600)
    os.utime(legacy_zip, (1, 1))
    path, blob = h.create_backup(telegram_encryption=(os.urandom(16), os.urandom(32)))
    payload = len(blob) - h.TELEGRAM_HEADER - 16
    h.BACKUP_ZIP_BYTES = payload + 100
    summary = storage(h)
    assert summary['local_count'] == 2 and summary['local_zip_count'] == 1
    assert summary['capacity_kind'] == 'zip' and summary['capacity_remaining'] == 100
    assert path.read_bytes() == blob and legacy_zip.read_bytes() == b'old fixture'


def test_certificate_link_limit_and_unavailable_directory(local):
    h = local
    h.BACKUP_CERT_LINKS = 5
    folder = h.Path('/etc/letsencrypt/live')
    folder.mkdir(parents=True)
    (folder / 'target').write_bytes(b'synthetic')
    for index in range(4):
        (folder / f'cert{index}').symlink_to('target')
    status = storage(h)
    assert status['capacity_kind'] == 'links' and status['capacity_percent'] == 80
    assert status['capacity_warning'] and status['capacity_remaining'] == 1
    h.BACKUP_DIR.symlink_to(folder)
    status = storage(h)
    assert status['capacity_kind'] == 'unknown' and status['capacity_warning']


def test_listing_reuses_only_unchanged_private_metadata(installation, monkeypatch):
    first = legacy(1000000000)
    second = legacy(1000000001)
    original = u.list_snapshots()
    assert len(original) == 2
    with patch.object(tarfile, 'open', wraps=tarfile.open) as op:
        assert u.list_snapshots() == original and op.call_count == 0
    before = first.stat()
    legacy(1000000000, b'1.8.31')
    os.utime(first, ns=(before.st_atime_ns, before.st_mtime_ns))
    second.chmod(0o644)
    with patch.object(tarfile, 'open', wraps=tarfile.open) as op:
        rows = u.list_snapshots()
        assert len(rows) == op.call_count == 1 and rows[0]['version'] == '1.8.31'
    cache = u.CONFIG_LOCK.with_name('ocserv-panel-snapshot-list.json')
    assert cache.stat().st_mode & 0o777 == 0o600
    assert b'app.py' not in cache.read_bytes()
    cache.write_text('{')
    monkeypatch.setattr(u, 'replace_file', lambda *_: (_ for _ in ()).throw(OSError('no space')))
    assert u.list_snapshots() == rows
    first.write_bytes(b'broken')
    assert u.list_snapshots() == []


def test_listing_cache_never_authorizes_a_rollback(installation, monkeypatch):
    path = legacy(1000000001)
    row, = u.list_snapshots()
    path.write_bytes(b'damaged')
    monkeypatch.setattr(u, 'apply_release', lambda *_: pytest.fail('must re-read the archive'))
    with pytest.raises((ValueError, tarfile.TarError)):
        u.rollback_snapshot(row['id'])


def test_updater_readback_rejects_replaced_backup_directory(local, tmp_path, monkeypatch):
    h = local
    copy = h.create_backup

    def swap(path, **kw):
        saved = copy(path, **kw)
        renamed = tmp_path / 'renamed'
        h.BACKUP_DIR.rename(renamed)
        h.BACKUP_DIR.symlink_to(renamed)
        return saved

    h.create_backup = swap
    monkeypatch.setattr(u, 'runpy', SimpleNamespace(run_path=lambda _: vars(h)))
    with pytest.raises((OSError, ValueError, RuntimeError)):
        u.data_backup('fixture-helper')
    assert len(list((tmp_path / 'renamed').glob('*.zip'))) == 1


@pytest.mark.parametrize('bad', ['version', 'permissions', 'incomplete'])
def test_unusable_offline_record_never_triggers_cleanup(installation, bad):
    paths = copies(installation, 5)
    installation.cli('--snapshot-keep', '3')
    record = u.recovery_marker()
    saved = json.loads(record.read_bytes())
    if bad == 'version':
        saved['version'] = '1.2.3'
    elif bad == 'permissions':
        record.chmod(0o644)
    else:
        saved.pop('panel_active')
    record.write_text(json.dumps(saved))
    u.prune_software_archives()
    assert all(p.exists() for p in paths)
