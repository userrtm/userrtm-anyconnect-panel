"""K3: large customer sets and safety limits, without touching host services."""
import json
import os
import zipfile
from types import SimpleNamespace

import pytest

from test_backup_recovery import stopped
from test_restore_integration import installed, seed


def test_large_backup_round_trip_includes_every_customer_limit(installed):
    h = installed
    seed(h, 'alice')
    names = [f'user{i}' for i in range(5000)]
    with h.PASSWD.open('a') as f:
        f.writelines(f'{name}:*:fixture\n' for name in names)
    meta = h.load_meta()
    for name in names:
        meta['users'][name] = {'max_same_clients': 2}
        (h.USER_CONFIG_DIR / name).write_bytes(b'max-same-clients = 2\n')
    h.META.write_text(json.dumps(meta))
    path, content = h.create_backup(live=True)
    with zipfile.ZipFile(path) as archive:
        assert archive.testzip() is None
        assert sum(name.startswith('root/' + h.BACKUP_LIMIT_PREFIX) for name in archive.namelist()) == 5001
    for name in names:
        (h.USER_CONFIG_DIR / name).unlink()
    h.META.write_text('{"users":{"alice":{"max_same_clients":10}}}')
    h.PASSWD.write_text('alice:*:test-alice\n')
    h.run = stopped
    assert h.apply_backup_archive(content)['restored']
    assert h.load_meta() == meta
    assert set(h.users_list()) == set(names) | {'alice'}
    assert all((h.USER_CONFIG_DIR / name).read_bytes() == b'max-same-clients = 2\n' for name in names)


@pytest.mark.parametrize('corrupt', [False, True])
@pytest.mark.parametrize('limit', ['count', 'file', 'expanded', 'zip'])
def test_safety_snapshot_capacity_checked_before_service_stop(installed, monkeypatch, corrupt, limit):
    h = installed
    seed(h, 'alice')
    path, incoming = h.create_backup()
    files, _ = h.backup_sources()
    if limit == 'count':
        monkeypatch.setattr(h, 'BACKUP_GENERAL_FILES', len(files) - 1)
    elif limit == 'file':
        monkeypatch.setattr(h, 'BACKUP_FILE_BYTES', 65536)
    elif limit == 'expanded':
        monkeypatch.setattr(h, 'BACKUP_EXPANDED_BYTES', 65536)
    else:
        monkeypatch.setattr(h, 'BACKUP_ZIP_BYTES', len(incoming) + 4096)
    extra = h.META.with_name('other-local-data')
    extra.write_bytes(os.urandom(65536 if limit == 'expanded' else 65537))
    if corrupt:
        h.META.write_bytes(b'bad metadata')
    original = h.META.read_bytes()

    def stage_only(args, **kw):
        assert args[:2] == ['ocserv', '-t'], 'capacity failure must precede all service operations'
        return SimpleNamespace(returncode=0)

    h.run = stage_only
    with pytest.raises(h.BackupCapacityError):
        h.apply_backup_archive(incoming)
    assert h.META.read_bytes() == original
    assert list(h.BACKUP_DIR.iterdir()) == [path] and path.read_bytes() == incoming


def test_reader_and_writer_apply_same_limits_to_exact_customer_paths(installed, monkeypatch):
    h = installed
    seed(h, 'alice')
    files, links = h.backup_sources()
    monkeypatch.setattr(h, 'BACKUP_GENERAL_FILES', len(files) - 1)
    for invalid in ['subdir/login', 'a' * 33, 'login.tmp']:
        with pytest.raises(h.BackupCapacityError):
            h.pack_backup({**files, h.BACKUP_LIMIT_PREFIX + invalid: (b'', 0o600, 0, 0)}, links)
    files[h.BACKUP_LIMIT_PREFIX + 'valid_login'] = (b'', 0o600, 0, 0)
    archives = []
    for options in ({}, {'migration': True}, {'quarantine': True}):
        archives.append((h.pack_backup(files, links, **options), options))
    monkeypatch.setattr(h, 'BACKUP_CUSTOMER_FILES', 1)
    for content, options in archives:
        with pytest.raises(h.BackupCapacityError):
            h.validate_backup_archive(content, **options)
        with pytest.raises(h.BackupCapacityError):
            h.pack_backup(files, links, **options)


def test_restore_worker_reports_capacity_without_exposing_customer_details(installed, monkeypatch):
    h = installed
    seed(h, 'alice')
    _, incoming = h.create_backup()
    upload = h.BACKUP_DIR / 'restore-upload-1234567890abcdef.zip'
    upload.write_bytes(incoming)
    h.sys.argv = ['helper', '--restore-file', str(upload)]
    monkeypatch.setattr(h, 'BACKUP_FILE_BYTES', 65536)
    h.META.with_name('sensitive-local-file').write_bytes(b'x' * 65537)
    calls = []

    def run(args, **kw):
        calls.append(args[:2])
        return SimpleNamespace(returncode=0)

    h.run = run
    with pytest.raises(RuntimeError, match='capacity limit'):
        h.main()
    status = json.loads(h.RESTORE_STATUS.read_text())
    assert status['phase'] == 'failed' and status['error_code'] == 'restore_capacity'
    assert status['id'] == '1234567890abcdef' and not upload.exists()
    assert calls == [['ocserv', '-t']]
    assert 'alice' not in str(status) and 'sensitive-local-file' not in str(status)


def test_large_manifest_allowance_is_bounded_by_actual_customer_entries(installed):
    h = installed
    budget = h.BackupBudget()
    with pytest.raises(h.BackupCapacityError):
        budget.check_manifest(8 * 1024**2 + 1)
    for i in range(100_000):
        budget.add(h.BACKUP_LIMIT_PREFIX + str(i), 22)
    budget.check_manifest(20 * 1024**2)
    with pytest.raises(h.BackupCapacityError):
        budget.check_manifest(32 * 1024**2)
    with pytest.raises(h.BackupCapacityError):
        budget.add(h.BACKUP_LIMIT_PREFIX + 'one_more', 22)
