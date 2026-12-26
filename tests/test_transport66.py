"""Use private fixture files only. No root calls, VPN clients or live services."""
import fcntl
import json
import os
from pathlib import Path
import runpy
import stat
import zipfile
from types import SimpleNamespace

import pytest

from test_restore_integration import installed, seed

SCRIPT = Path(__file__).resolve().parents[1] / 'scripts/client-transport.py'
BASE = b'# my comment\nmax-same-clients = 2\ndns = 192.0.2.1\n'


@pytest.fixture
def cli():
    return runpy.run_path(str(SCRIPT))['transport_file'].__globals__


@pytest.mark.parametrize('data', [BASE, BASE.rstrip(), BASE.replace(b'\n', b'\r\n'),
                                 b'# no-udp = false\nmax-same-clients=10 # custom\n'])
def test_toggle_is_exact_idempotent_and_preserves_mode(cli, tmp_path, data):
    edit, path = cli['transport_file'], tmp_path / 'alice'
    path.write_bytes(data)
    path.chmod(0o640)
    old = path.stat()
    assert edit(path, 'status') == edit(path, 'auto') == 'auto'
    assert path.stat().st_ino == old.st_ino
    assert edit(path, 'tcp') == 'tcp'
    first = path.stat()
    assert first.st_ino != old.st_ino and first.st_gid == old.st_gid and first.st_uid == old.st_uid
    assert stat.S_IMODE(first.st_mode) == 0o640
    assert edit(path, 'tcp') == edit(path, 'status') == 'tcp'
    assert path.stat().st_ino == first.st_ino and path.read_bytes() == cli['BLOCK'] + data
    assert edit(path, 'auto') == 'auto' and path.read_bytes() == data
    assert list(tmp_path.iterdir()) == [path]


@pytest.mark.parametrize('data', [b'', BASE*2, BASE+b'No-UDP=true\n', BASE+b'  no-udp = false',
                                 BASE+b'\0', BASE+b'# END UserrTM client transport\n',
                                 b'max-same-clients=0', b'max-same-clients=11'])
def test_reject_custom_and_ambiguous_limits_without_touching(cli, tmp_path, data):
    path = tmp_path / 'alice'
    path.write_bytes(data)
    for mode in ('tcp', 'auto', 'status'):
        with pytest.raises(ValueError):
            cli['transport_file'](path, mode)
    assert path.read_bytes() == data


@pytest.mark.parametrize('unsafe', ['symlink', 'hardlink', 'directory', 'mode', 'fifo', 'parent'])
def test_unsafe_targets_are_rejected(cli, tmp_path, unsafe):
    original = tmp_path / 'bob'
    original.write_bytes(BASE)
    path = tmp_path / 'alice'
    if unsafe == 'symlink':
        path.symlink_to(original)
    elif unsafe == 'hardlink':
        os.link(original, path)
    elif unsafe == 'directory':
        path.mkdir()
    elif unsafe == 'fifo':
        os.mkfifo(path)
    elif unsafe == 'parent':
        path.symlink_to(tmp_path, target_is_directory=True)
        path /= 'bob'
    else:
        path.write_bytes(BASE)
        path.chmod(0o666)
    with pytest.raises(ValueError):
        cli['transport_file'](path, 'tcp')
    assert original.read_bytes() == BASE


def test_replace_failure_is_atomic(cli, tmp_path):
    path = tmp_path / 'alice'
    path.write_bytes(BASE)
    cli['os'] = SimpleNamespace(**vars(os))
    def fail(*args):
        raise OSError('fixture')
    cli['os'].replace = fail
    with pytest.raises(OSError):
        cli['transport_file'](path, 'tcp')
    assert path.read_bytes() == BASE and list(tmp_path.iterdir()) == [path]


def test_toggle_never_exceeds_rollback_size_bound(cli, tmp_path):
    path = tmp_path / 'alice'
    data = (BASE + b'#').ljust(1024 * 1024, b'a')
    path.write_bytes(data)
    with pytest.raises(ValueError):
        cli['transport_file'](path, 'tcp')
    assert path.read_bytes() == data


def test_panel_limit_edit_and_backup_keep_private_preference(cli, installed):
    h = installed
    seed(h, 'alice')
    path = h.USER_CONFIG_DIR / 'alice'
    path.write_bytes(BASE)
    h.PASSWD.write_text('alice:*:fixture\n')
    h.save_meta({'users': {'alice': dict(status='active', max_same_clients=3)}})
    cli['transport_file'](path, 'tcp')
    h.set_connection_limit('alice', 3, preserve_settings=True)
    assert cli['transport_file'](path, 'status', expected_limit=3) == 'tcp'
    archive, _ = h.create_backup()
    with zipfile.ZipFile(archive) as bundle:
        assert bundle.read('root/' + h.BACKUP_LIMIT_PREFIX + 'alice') == path.read_bytes()
    assert cli['transport_file'](path, 'auto') == 'auto'
    assert path.read_bytes() == b'# my comment\ndns = 192.0.2.1\nmax-same-clients = 3\n'


def test_lock_identity_and_account_whitelist_in_private_tree(cli, tmp_path):
    for key in ('META', 'CONFIG', 'PASSWD', 'CUSTOMER_LOCK', 'DIRECTORY'):
        cli[key] = tmp_path / key
    config = cli['DIRECTORY']
    config.mkdir()
    (config / 'alice').write_bytes(BASE)
    (config / 'bob').write_bytes(BASE)
    cli['CONFIG'].write_text(f'config-per-user = {config}/\n')
    cli['CUSTOMER_LOCK'].touch()
    cli['PASSWD'].write_text('alice:*:test\nbob:*:test\n')
    cli['META'].write_text(json.dumps({'users': {'alice': {'max_same_clients': 2}}}))
    action = cli['account_mode']
    # Simulate the root entry gate only. Real file safety tests above run as the test owner.
    cli['os'] = SimpleNamespace(**vars(os))
    cli['os'].geteuid = lambda: 0
    cli['protected'] = lambda path, directory=False: path.lstat()
    with cli['CUSTOMER_LOCK'].open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        with pytest.raises(BlockingIOError):
            action('alice', 'tcp')
    for name in ('bob', '../alice', '.', 'a\n'):
        with pytest.raises((KeyError, ValueError)):
            action(name, 'tcp')
    assert action('alice', 'tcp') == action('alice', 'status') == 'tcp'
    assert (config / 'bob').read_bytes() == BASE
    assert action('alice', 'auto') == 'auto' and (config / 'alice').read_bytes() == BASE
    cli['META'].write_text(json.dumps({'users': {'alice': {'max_same_clients': 4}}}))
    with pytest.raises(ValueError):
        action('alice', 'tcp')
