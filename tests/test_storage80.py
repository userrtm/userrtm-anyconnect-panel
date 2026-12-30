"""Rollback retention never sweeps other files, and is off until configured."""
import json
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
import update_panel as u
from test_update_safety import ROOT, installation
from test_telegram_api import BASE, HEADERS, admin


def copies(env, total=5):
    env.cli('--local', str(ROOT))
    original = u.CONFIG.with_name(json.loads(u.recovery_marker().read_bytes())['file'])
    files = [original]
    for _ in range(total - 1):
        files.append(u.software_backup([u.CONFIG])[1])
    return files


def test_retention_opt_in_and_verified_rollback_protected(installation):
    env = installation
    paths = copies(env, 6)
    customer, = env.backups.glob('userrtm-panel-pre-update-*.zip')
    old = customer.read_bytes()
    u.prune_software_archives()
    assert u.snapshot_storage()['snapshot_count'] == 6
    env.cli('--snapshot-keep', '3')
    assert u.snapshot_storage()['keep'] == 3 and all(p.exists() for p in paths)
    immutable = u.CONFIG.with_name('userrtm-panel-update-backup-1000000000.tar.gz')
    immutable.write_bytes(b'unknown data')
    immutable.chmod(0o600)
    symlink = immutable.with_name(immutable.name.replace('1000000000', '1000000001'))
    symlink.symlink_to(paths[-1])
    u.prune_software_archives()
    assert [p.exists() for p in paths] == [True, False, False, True, True, True]
    assert customer.read_bytes() == old and immutable.read_bytes() == b'unknown data' and symlink.is_symlink()
    assert u.snapshot_storage()['snapshot_bytes'] == sum(p.stat().st_size for p in paths if p.exists()) + 12
    env.cli('--recover')
    assert (u.APP / 'VERSION').read_text().strip() == '1.8.30'


def test_automatic_prune_only_after_success(installation):
    env = installation
    paths = copies(env)
    env.cli('--snapshot-keep', '3')
    db = 'var/lib/ocserv-panel/panel.db'
    data = env.retained[db]
    env.retained[db] = b'broken'
    with pytest.raises(ValueError):
        env.cli('--local', str(ROOT))
    assert all(p.exists() for p in paths)
    env.retained[db] = data
    (u.APP / 'app.py').write_bytes(b'# prior copy')
    env.cli('--local', str(ROOT))
    # A same-version repair must not designate the damaged copy as the
    # offline fallback. Retain the three newest snapshots and the known-good
    # one, consistent with test_retention_opt_in_and_verified_rollback_protected.
    assert len(u.list_snapshots()) == 4
    assert [p.exists() for p in paths] == [True, False, False, True, True]
    assert u.CONFIG.with_name(json.loads(u.recovery_marker().read_bytes())['file']) == paths[0]
    env.cli('--recover')
    assert all(path.read_bytes() == data for path, data in env.original.items())


def test_malformed_or_unverified_policy_never_prunes(installation):
    env = installation
    paths = copies(env)
    for raw in ('{}', 'null', '[]', '1', 'invalid', '{"keep":true}', '{"keep":-1}', '{"keep":1}'):
        u.retention_file().write_text(raw)
        u.retention_file().chmod(0o600)
        assert u.snapshot_retention() == 0
    env.cli('--snapshot-keep','3')
    paths[0].write_bytes(b'changed')
    u.prune_software_archives()
    assert all(p.exists() for p in paths)


@pytest.mark.parametrize('free,warning', [(99, True), (100, False), (20, True)])
def test_disk_warning(installation, monkeypatch, free, warning):
    gb = 1024**3
    monkeypatch.setattr(u.shutil, 'disk_usage', lambda path: SimpleNamespace(total=1000*gb,free=free*gb,used=(1000-free)*gb))
    assert u.snapshot_storage()['warning'] is warning


@pytest.mark.parametrize('keep',[None,True,False,4,-3,31,'5',3.0,{},[]])
def test_api_rejects_bad_keep(admin, monkeypatch, keep):
    panel, client = admin
    helper = Mock()
    monkeypatch.setattr(panel,'helper',helper)
    assert client.post('/api/versions/storage', json={'keep':keep}, base_url=BASE, headers=HEADERS).status_code == 400
    helper.assert_not_called()
