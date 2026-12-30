"""Cross-release tests for the verified installer and the on-disk updater.
Use synthetic customers, local archives, real flock and simulated host commands.
"""
import runpy
import subprocess
from types import SimpleNamespace

import pytest

import update_panel as u
from test_ac30_g7_transition import diagnose_interrupted_first_upgrade
from test_session_admission import gated, fleet, installed, hook
from test_update_integrity95 import boot, crash_on, verified_candidate
from test_update_safety import CANDIDATE, ROOT, installation
from test_yt_upgrade import install_candidate, prior_updater


# Exact legacy generated script. Never overwrite an administrator's variation.
LEGACY_SYNC = b'''#!/usr/bin/env bash
set -Eeuo pipefail
LINEAGE="${1:?Usage: ocserv-panel-sync-cert /etc/letsencrypt/live/<domain>}"
[[ -r "$LINEAGE/fullchain.pem" && -r "$LINEAGE/privkey.pem" ]] || {
  echo "Certificate or private key is unavailable in $LINEAGE" >&2
  exit 1
}
install -o root -g ocserv-panel -m 0640 "$LINEAGE/fullchain.pem" /etc/ocserv-panel/tls/fullchain.pem
install -o root -g ocserv-panel -m 0640 "$LINEAGE/privkey.pem" /etc/ocserv-panel/tls/privkey.pem
'''


def installer_script(name):
    source = (ROOT / 'scripts/install-core.sh').read_text()
    return (source.split("<<'" + name + "'\n", 1)[1].split('\n' + name + '\n', 1)[0] + '\n').encode()


@pytest.mark.parametrize('previous', ['1.8.87', '1.8.94'])
def test_installed_retry_after_interrupted_upgrade(installation, previous):
    diagnose_interrupted_first_upgrade(installation, previous, 'installed')


def test_updater_is_first_and_version_is_last(installation):
    _, before = prior_updater('1.8.87', 'v1.8.87')
    crash_on(installation, 'update_panel.py', '--local', str(ROOT))
    changed = {name for name, path in u.FILES.items() if path.read_bytes() != before[path]}
    assert changed == {'update_panel.py'}
    assert u.FILES['update_panel.py'].read_bytes() == (ROOT / 'update_panel.py').read_bytes()
    boot()
    assert all(path.read_bytes() == data for path, data in before.items())


@pytest.mark.parametrize('previous', ['1.8.87', '1.8.94'])
def test_verified_installer_allows_admission_during_first_backup(installation, gated, monkeypatch, previous):
    # The installer runs the incoming update_panel.py --local, even on a host
    # whose original --online command locked customers for all compression.
    _, before = prior_updater(previous, 'v' + previous)
    h, local, *_ = gated
    (h.USER_CONFIG_DIR / 'alice').write_text('max-same-clients = 1\n')
    monkeypatch.setattr(u, 'CONFIG_LOCK', h.CONFIG_LOCK)

    def load(path, *args, **kwargs):
        if str(path).endswith('ocserv-panel-helper'):
            assert str(path) == str(ROOT / 'helper/ocserv-panel-helper')
            return vars(h)
        return runpy.run_path(path, *args, **kwargs)

    monkeypatch.setattr(u, 'runpy', SimpleNamespace(run_path=load))
    pack = h.pack_backup
    observed = []

    def recording_pack(*args, **kwargs):
        assert u.FILES['update_panel.py'].read_bytes() == before[u.FILES['update_panel.py']]
        observed.append(hook(local, 896))
        assert not hook(local, 897)  # admission still enforces the occupied device slot
        return pack(*args, **kwargs)

    h.pack_backup = recording_pack
    assert hook(local, 895) and hook(local, 895, event='disconnect')
    installation.cli('--local', str(ROOT))
    assert observed == [True] and hook(local, 896, event='disconnect')
    assert hook(local, 897) and hook(local, 897, event='disconnect')
    assert u.read_status()['phase'] == 'installed'
    assert all(path.read_bytes() == (ROOT / name).read_bytes() for name, path in u.FILES.items())
    installation.cli('--recover')
    assert all(path.read_bytes() == data for path, data in before.items())


@pytest.mark.parametrize('entry', ['--online', '--local'])
def test_service_addons_installed_and_rolled_back(installation, monkeypatch, entry):
    verified_candidate(monkeypatch)
    guard, sync = u.dns_guard_path(), u.cert_sync_path()
    sync.write_bytes(LEGACY_SYNC)
    sync.chmod(0o750)
    installation.cli(*([entry] if entry == '--online' else [entry, str(ROOT)]))
    assert guard.read_bytes() == installer_script('GUARD')
    assert guard.stat().st_mode & 0o777 == 0o644
    assert sync.read_bytes() == installer_script('SYNC_CERT')
    assert sync.stat().st_mode & 0o777 == 0o750
    subprocess.run(['bash', '-n', str(sync)], check=True)
    assert ('systemctl', 'daemon-reload') in installation.commands
    assert not any(c[0] == 'systemctl' and c[1] in ('start', 'restart', 'enable', 'kill')
                   and c[-1] != 'ocserv-panel.service' for c in installation.commands)
    installation.commands.clear()
    installation.cli('--online')
    assert u.read_status()['phase'] == 'current' and not installation.commands
    installation.cli('--recover')
    assert not guard.exists() and sync.read_bytes() == LEGACY_SYNC
    assert ('systemctl', 'daemon-reload') in installation.commands


def test_online_completes_service_migration_left_by_an_older_updater(installation, monkeypatch):
    legacy, _ = prior_updater('1.8.87', 'v1.8.87')
    sync = u.cert_sync_path()
    sync.write_bytes(LEGACY_SYNC)
    install_candidate(legacy)
    assert u.FILES['VERSION'].read_text().strip() == CANDIDATE
    assert not u.dns_guard_path().exists() and sync.read_bytes() == LEGACY_SYNC
    verified_candidate(monkeypatch)
    installation.cli('--online')
    assert u.read_status()['phase'] == 'installed'
    assert u.dns_guard_path().read_bytes() == installer_script('GUARD')
    assert sync.read_bytes() == installer_script('SYNC_CERT')
    installation.cli('--online')
    assert u.read_status()['phase'] == 'current'


def test_interrupted_service_migration_reverts_both_files_at_boot(installation):
    guard, sync = u.dns_guard_path(), u.cert_sync_path()
    sync.write_bytes(LEGACY_SYNC)
    crash_on(installation, 'VERSION', '--local', str(ROOT))
    assert guard.read_bytes() == installer_script('GUARD')
    assert sync.read_bytes() == installer_script('SYNC_CERT')
    boot()
    assert not guard.exists() and sync.read_bytes() == LEGACY_SYNC
    assert all(p.read_bytes() == data for p, data in installation.original.items())


def test_custom_service_addons_not_replaced(installation):
    guard, sync = u.dns_guard_path(), u.cert_sync_path()
    guard.parent.mkdir()
    guard.write_bytes(b'# custom guard\n')
    sync.write_bytes(LEGACY_SYNC + b'# modified by owner\n')
    installation.cli('--local', str(ROOT))
    assert guard.read_bytes() == b'# custom guard\n'
    assert sync.read_bytes() == LEGACY_SYNC + b'# modified by owner\n'


def test_symlinked_guard_parent_cannot_redirect_install(installation):
    outside = installation.root / 'outside'
    outside.mkdir()
    u.dns_guard_path().parent.symlink_to(outside, target_is_directory=True)
    with pytest.raises(ValueError, match='Unsafe service file directory'):
        installation.cli('--local', str(ROOT))
    assert not list(outside.iterdir())
    assert all(p.read_bytes() == data for p, data in installation.original.items())
