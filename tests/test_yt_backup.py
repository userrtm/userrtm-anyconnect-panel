"""YouTube topology may move with the panel. Machine authorization never moves."""
import base64
import io
import json
import zipfile
from types import SimpleNamespace

import pytest

from test_restore_integration import installed, seed


EXIT = 'e' * 24
CREDENTIAL = b'private runtime credential'


def topology():
    route = {
        'name': 'Tiran', 'endpoint': '8.8.8.8', 'port': 51986,
        'generation': 'a' * 24, 'enabled': True, 'users': {'alice': 'a' * 64},
        'sources': {'main': {'endpoint': '1.1.1.1', 'ip': '10.244.231.2', 'generation': 'b' * 24}},
    }
    return {'revision': 'c' * 32, 'exits': {EXIT: route}}


def stopped(args, **kw):
    if args[:2] == ['systemctl', 'is-active']:
        return SimpleNamespace(returncode=3, stdout='inactive')
    assert args[:2] == ['ocserv', '-t']
    return SimpleNamespace(returncode=0)


def test_encrypted_restore_keeps_routes_disabled_and_revokes_peers(installed):
    h = installed
    seed(h, 'alice')
    settings = topology()
    h.YT_SETTINGS.write_text(json.dumps(settings))
    h.YT_RUNTIME.write_bytes(CREDENTIAL)
    for name in ('.youtube-runtime.json-temp', '.youtube.json-temp'):
        h.META.with_name(name).write_bytes(CREDENTIAL)
    phrase = 'local test backup password'
    key = h.telegram_key({'encryption': h.new_telegram_key(phrase)})
    _, envelope = h.create_backup(telegram_encryption=key)
    archive = h.open_backup_upload(envelope, phrase, encrypted=True)
    with zipfile.ZipFile(io.BytesIO(archive)) as bundle:
        assert json.loads(bundle.read('root/' + h.BACKUP_YOUTUBE)) == settings
        assert 'root/' + h.BACKUP_YT_RUNTIME not in bundle.namelist()
        assert all(CREDENTIAL not in bundle.read(name) for name in bundle.namelist())
    h.run = stopped
    h.YT_SETTINGS.unlink()
    assert h.apply_backup_archive(archive)['restored']
    restored = json.loads(h.YT_SETTINGS.read_text())
    assert restored['revision'] != settings['revision']
    route = restored['exits'][EXIT]
    assert not route['enabled'] and route['users'] == {}
    assert route['generation'] != 'a' * 24
    assert route['sources']['main']['generation'] != 'b' * 24
    assert route['endpoint'] == '8.8.8.8'
    assert route['sources']['main']['endpoint'] == '1.1.1.1'
    assert h.YT_SETTINGS.stat().st_mode & 0o777 == 0o600
    assert not h.YT_RUNTIME.exists()


def test_legacy_restore_drops_local_assignments_and_ignores_forged_credentials(installed):
    h = installed
    seed(h, 'alice')
    files, links = h.backup_sources()
    files[h.BACKUP_YT_RUNTIME] = (b'forged', 0o600, 0, 0)
    files['etc/ocserv-panel/.youtube-runtime.json-temp'] = (b'forged', 0o600, 0, 0)
    archive = h.pack_backup(files, links)
    h.YT_SETTINGS.write_text(json.dumps(topology()))
    h.YT_RUNTIME.write_bytes(CREDENTIAL)
    h.run = stopped
    assert h.apply_backup_archive(archive)['restored']
    assert not h.YT_SETTINGS.exists() and not h.YT_RUNTIME.exists()
    assert not h.META.with_name('.youtube-runtime.json-temp').exists()


def test_restored_panel_rejects_live_agent_and_unused_invitation(installed):
    h = installed
    seed(h, 'alice')
    settings = topology()
    settings['exits'][EXIT]['enabled'] = False
    h.YT_SETTINGS.write_text(json.dumps(settings))
    view = h.locked_action({'op': 'youtube_view'})

    def invite(server):
        body = {'op': 'pair', 'id': EXIT, 'revision': view['revision'], 'server': server}
        return h.locked_action({'op': 'youtube_admin', 'data': body})['pairing']['token']

    key = base64.b64encode(b't' * 32).decode()
    report = {'role': 'exit', 'public_key': key}
    agent_key = h.locked_action({'op': 'youtube_enroll', 'key': invite('exit'), 'report': report})['key']
    sync = {'op': 'youtube_sync', 'key': agent_key, 'report': {
        **report, 'state': 'off', 'version': '1.8.40', 'sessions': 0, 'ping_ms': None,
        'rx_bps': 0, 'tx_bps': 0, 'day_bytes': 0, 'month_bytes': 0}}
    assert h.locked_action(sync)['config']['enabled'] is False
    pending = {'op': 'youtube_enroll', 'key': invite('main'),
               'report': {'role': 'source', 'public_key': base64.b64encode(b's' * 32).decode()}}
    old_runtime = h.YT_RUNTIME.read_bytes()
    _, archive = h.create_backup()
    h.run = stopped
    assert h.apply_backup_archive(archive)['restored']
    assert not h.YT_RUNTIME.exists()
    # Even restoring an old local runtime by hand must not authorize old peers.
    h.YT_RUNTIME.write_bytes(old_runtime)
    assert h.locked_action(sync) is None
    assert h.locked_action(pending) is None
    restored = h.locked_action({'op': 'youtube_view'})
    assert not restored['exits'][0]['paired']
    assert restored['revision'] != view['revision']


def test_failed_restore_preserves_live_authorization_and_topology(installed):
    h = installed
    seed(h, 'alice')
    _, archive = h.create_backup()
    old = json.dumps(topology()).encode()
    h.YT_SETTINGS.write_bytes(old)
    h.YT_RUNTIME.write_bytes(CREDENTIAL)

    def fail_live_check(args, **kw):
        if args == ['ocserv', '-t', '-c', str(h.CONFIG)]:
            assert not h.YT_SETTINGS.exists()
            return SimpleNamespace(returncode=1)
        return stopped(args, **kw)

    h.run = fail_live_check
    with pytest.raises(RuntimeError, match='previous files and service states restored'):
        h.apply_backup_archive(archive)
    assert h.YT_SETTINGS.read_bytes() == old
    assert h.YT_RUNTIME.read_bytes() == CREDENTIAL
    for safety in h.BACKUP_DIR.glob('*.zip'):
        with zipfile.ZipFile(safety) as bundle:
            assert 'root/' + h.BACKUP_YT_RUNTIME not in bundle.namelist()


@pytest.mark.parametrize('bad', [
    {'private_key': 'forbidden'},
    {'endpoint': '127.0.0.1'},
    {'port': True},
    {'enabled': 'yes'},
])
def test_bad_topology_cannot_enter_a_verified_backup(installed, bad):
    h = installed
    seed(h, 'alice')
    settings = topology()
    settings['exits'][EXIT].update(bad)
    h.YT_SETTINGS.write_text(json.dumps(settings))
    with pytest.raises(ValueError):
        h.create_backup()
    assert not list(h.BACKUP_DIR.glob('*.zip'))


def test_unremovable_runtime_aborts_restore_and_rolls_back_topology(installed):
    h = installed
    seed(h, 'alice')
    _, archive = h.create_backup()
    original = json.dumps(topology()).encode()
    h.YT_SETTINGS.write_bytes(original)
    # A directory at a reserved file path must never be deleted recursively.
    h.YT_RUNTIME.mkdir()
    child = h.YT_RUNTIME / 'unexpected'
    child.write_bytes(CREDENTIAL)
    h.run = stopped
    with pytest.raises(RuntimeError, match='previous files and service states restored'):
        h.apply_backup_archive(archive)
    assert h.YT_SETTINGS.read_bytes() == original
    assert child.read_bytes() == CREDENTIAL
    for safety in h.BACKUP_DIR.glob('*.zip'):
        with zipfile.ZipFile(safety) as bundle:
            assert not any(h.BACKUP_YT_RUNTIME in name for name in bundle.namelist())
