"""Verify tunnel access survives software changes without calling host services."""
import json
from unittest.mock import patch

import pytest

import update_panel as updater
from test_update_safety import ROOT, installation


def managed_users(*, empty=False):
    domain = 'first.example.test'
    path = updater.STATUS.with_name('users.json')
    metadata = json.loads(path.read_bytes())
    metadata['tunnel_policy'] = {'managed': [domain], 'default': ''}
    if not empty:
        metadata['users']['alice']['tunnel'] = domain
    path.write_text(json.dumps(metadata))
    return path


@pytest.mark.parametrize('operation', ['manual', 'offline'])
@pytest.mark.parametrize('empty', [False, True])
def test_legacy_recovery_refused_without_writes_or_service_changes(installation, operation, empty):
    env = installation
    env.cli('--local', str(ROOT))
    snapshot, = updater.list_snapshots()
    users = managed_users(empty=empty)
    paths = [*updater.FILES.values(), updater.CONFIG, users, updater.recovery_marker()]
    before = {path: path.read_bytes() for path in paths}
    env.commands.clear()
    with pytest.raises(RuntimeError, match='active tunnel policy'):
        if operation == 'manual':
            env.cli('--rollback', snapshot['id'])
        else:
            env.cli('--recover')
    assert not env.commands
    assert updater.list_snapshots() == [snapshot]
    assert {path: path.read_bytes() for path in paths} == before


@pytest.mark.parametrize('file', ['helper/ocserv-panel-helper', 'helper/panel-traffic', 'update_panel.py'])
def test_partial_snapshot_cannot_remove_access_checks_for_an_assigned_user(installation, file):
    installation.cli('--local', str(ROOT))
    users = managed_users()
    metadata = json.loads(users.read_bytes())
    del metadata['tunnel_policy']
    users.write_text(json.dumps(metadata))
    target = updater.FILES[file]
    original = target.read_bytes()
    previous = original.replace(b'TUNNEL_POLICY_VERSION = 1\n', b'')
    assert previous != original
    candidates = [None, (previous, 0o755, (0, 0))]
    if file.startswith('helper/'):
        candidates.append((original, 0o644, (0, 0)))
    for candidate in candidates:
        with pytest.raises(RuntimeError, match='active tunnel policy'):
            updater.apply_release({target: candidate})
        assert target.read_bytes() == original


def test_compatible_rollback_keeps_admission_config_and_auto_recovers_on_failed_health(installation):
    env = installation
    env.cli('--local', str(ROOT))
    users = managed_users()
    before = users.read_bytes()
    _, archive = updater.software_backup([updater.CONFIG])
    snapshot_id = archive.name.removesuffix('.tar.gz').split('-')[-1]
    current = updater.CONFIG.read_bytes() + f'connect-script = {updater.HOOK}\n'.encode()
    updater.CONFIG.write_bytes(current)
    app = updater.FILES['app.py']
    saved = app.read_bytes()
    modified = saved + b'\n# fixture upgrade\n'
    app.write_bytes(modified)
    with patch.object(updater, 'wait_for_panel', side_effect=[RuntimeError('test outage'), None]):
        with pytest.raises(RuntimeError, match='test outage'):
            env.cli('--rollback', snapshot_id)
    assert app.read_bytes() == modified
    env.cli('--rollback', snapshot_id)
    assert app.read_bytes() == saved
    assert updater.CONFIG.read_bytes() == current
    assert users.read_bytes() == before


def test_no_tunnel_policy_preserves_legacy_recovery(installation):
    users = updater.STATUS.with_name('users.json')
    users.unlink()
    assert updater.check_tunnel_compatibility({}) is False
    users.with_name('tunnel.json').write_text('{"gateways": {"manual.example.test": {}}}')
    assert updater.check_tunnel_compatibility({}) is False
    users.write_text('{"users": {}, "tunnel_policy": {"managed": [], "default": ""}}')
    assert updater.check_tunnel_compatibility({}) is False


@pytest.mark.parametrize('registry', [
    {'gateways': {'manual.example.test': {}, 'auto.example.test': {'hub_address': '10.78.0.2'}}},
    {'domain': 'auto.example.test', 'hub_address': '10.78.0.2'},
])
def test_missing_hub_metadata_cannot_bypass_rollback_protection(installation, registry):
    installation.cli('--local', str(ROOT))
    snapshot, = updater.list_snapshots()
    users = updater.STATUS.with_name('users.json')
    users.unlink()
    users.with_name('tunnel.json').write_text(json.dumps(registry))
    installation.commands.clear()
    for args in [('--rollback', snapshot['id']), ('--recover',)]:
        with pytest.raises(RuntimeError, match='active tunnel policy'):
            installation.cli(*args)
    assert not installation.commands
    assert not users.exists()
    assert updater.list_snapshots() == [snapshot]
    assert updater.check_tunnel_compatibility({}) is True


@pytest.mark.parametrize('registry', [[], {'gateways': []}, {'gateways': {'auto.example.test': None}}])
def test_missing_users_and_unreadable_gateway_records_block_rollback(installation, registry):
    users = updater.STATUS.with_name('users.json')
    users.unlink()
    users.with_name('tunnel.json').write_text(json.dumps(registry))
    with pytest.raises(ValueError, match='Cannot verify WireGuard gateways'):
        updater.apply_release({})
    assert not installation.commands


def test_missing_config_cannot_be_replaced_by_a_legacy_snapshot_without_hooks(installation):
    installation.cli('--local', str(ROOT))
    managed_users()
    updater.CONFIG.unlink()
    with pytest.raises(RuntimeError, match='active tunnel policy'):
        updater.apply_release({updater.CONFIG: (b'tcp-port = 443\n', 0o600, (0, 0))})
    assert not updater.CONFIG.exists()


@pytest.mark.parametrize('file', ['helper/ocserv-panel-helper', 'update_panel.py'])
@pytest.mark.parametrize('all_tunnels', [False, True])
def test_single_only_release_cannot_rollback_multi_accounts(installation, file, all_tunnels):
    installation.cli('--local', str(ROOT))
    users = managed_users()
    target = updater.FILES[file]
    original = target.read_bytes()
    previous = original.replace(b'MULTI_TUNNEL_ACCESS = 1\n', b'')
    assert original != previous
    staged = {target: (previous, 0o755, (0, 0))}
    assert updater.check_tunnel_compatibility(staged) is True
    metadata = json.loads(users.read_bytes())
    domains = metadata['tunnel_policy']['managed']
    domains.append('second.example.test')
    alice = metadata['users']['alice']
    if all_tunnels:
        alice.update(tunnel='*', tunnel_all=True)
    else:
        alice.update(tunnels=domains)
    users.write_text(json.dumps(metadata))
    before = users.read_bytes()
    assert updater.check_tunnel_compatibility({}) is True
    installation.commands.clear()
    with pytest.raises(RuntimeError, match='multi-tunnel'):
        updater.apply_release(staged)
    assert not installation.commands
    assert users.read_bytes() == before
    assert target.read_bytes() == original
