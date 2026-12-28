"""Portable, independently encrypted backup. Never start a VPN or invoke a real worker."""
import base64
import hashlib
import io
import json
import os
import sqlite3
import time
import zipfile
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey

from test_restore_integration import installed, seed

SECRET = 'fixture recovery passphrase 80'
NODE = 'e' * 24


def key_pair():
    key = X25519PrivateKey.generate()
    encoding = serialization.Encoding.Raw
    private = key.private_bytes(encoding, serialization.PrivateFormat.Raw, serialization.NoEncryption())
    public = key.public_key().public_bytes(encoding, serialization.PublicFormat.Raw)
    return base64.b64encode(private).decode(), base64.b64encode(public).decode()


def op(h, action, archive=None, **options):
    req = {'op': 'migration_' + action, 'passphrase': SECRET}
    if archive is not None:
        req['archive_b64'] = base64.b64encode(archive).decode()
    return h.locked_action(dict(req, **options))


@pytest.fixture
def source(installed):
    h = installed
    seed(h, 'alice')
    h.TRAFFIC = '/usr/local/sbin/ocserv-panel-traffic'
    h.CONFIG.write_text(h.CONFIG.read_text() + 'connect-script = ' + h.TRAFFIC + '\n')
    h.gateway_private, public = key_pair()
    h.wg = h.Path('/') / h.MIGRATION_WG
    h.wg.parent.mkdir(mode=0o700)
    h.wg.write_text('[Interface]\nPrivateKey = ' + h.gateway_private + '\nAddress = 10.78.0.1/24\nListenPort = 51821\n')
    h.wg.chmod(0o600)
    h.HUB_CONFIG.write_text(json.dumps({'endpoint': 'vpn.example.test:51821', 'tcp_port': 443,
                                        'udp_port': 443, 'public_key': public}))
    h.save_tunnels({'gateways': {'a.example.test': {
        'hub_address': '10.78.0.2', 'hub_key': key_pair()[1],
        'applied': {'target': 'local', 'domain': 'a.example.test'},
    }}, 'legacy': ''})
    h.save_nodes({'active': NODE, 'standby': '', 'nodes': {NODE: {
        'name': 'Node fixture', 'host': 'node.example.test', 'token_digest': '1' * 64, 'port': 443,
        'last_seen': 123, 'engine_job': {'phase': 'waiting'},
    }}})
    meta = h.load_meta()
    meta['users']['alice'].update(profile_token='A' * 43, setup_token='B' * 43,
                                  expires_at=2187654321, note='fixture note')
    h.save_meta(meta)
    h.NETWORK.write_text(json.dumps({'subscription_base_url': 'https://vpn.example.test'}))
    h.TELEGRAM_BACKUP.write_text('{"token":"never transfer"}')
    h.META.with_name("api-token").write_text("only for this host")
    with closing(sqlite3.connect(h.META.with_name('traffic.db'))) as db:
        db.execute('CREATE TABLE usage (username TEXT PRIMARY KEY, up INTEGER, down INTEGER)')
        db.execute("INSERT INTO usage VALUES ('alice', 12345, 65432)")
        db.commit()
    h.jobs = []
    h.inventory = []

    def run(args, **kw):
        if args[0] == 'occtl':
            return SimpleNamespace(returncode=0, stdout=json.dumps(h.inventory))
        if args[:2] == ['systemctl', 'is-active']:
            return SimpleNamespace(returncode=3, stdout='inactive')
        if args[0] == 'systemd-run':
            h.jobs.append(args)
        else:
            assert args[:2] == ['ocserv', '-t']
        return SimpleNamespace(returncode=0, stdout='', stderr='')

    h.run = run
    return h


@pytest.fixture
def fast(source):
    # Limit the cost of the mutation matrix. Happy path uses the real KDF.
    source.backup_master_key = lambda phrase, salt: hashlib.sha256(phrase.encode() + salt).digest()
    return source


def fresh(h):
    for path in (h.HUB_CONFIG, h.wg, h.TUNNEL, h.NODES, h.USER_CONFIG_DIR / 'alice', h.META.with_name('traffic.db')):
        path.unlink()
    h.PASSWD.write_text('')
    h.META.write_text('{"users":{}}')
    h.SECRET_KEY.write_text('fresh-host-secret')
    h.TELEGRAM_BACKUP.write_text('{"token":"destination-token"}')
    h.META.with_name("api-token").write_text("destination-key")
    h.NETWORK.write_text('{}')
    with closing(sqlite3.connect(h.PANEL_DATABASE)) as db:
        db.execute("UPDATE admins SET username = 'destination'")
        db.commit()


def package(h):
    result = op(h, 'export')
    assert result['name'].endswith('.ugbackup')
    archive = base64.b64decode(result['archive_b64'], validate=True)
    assert archive.startswith(h.MIGRATION_MAGIC)
    assert h.gateway_private.encode() not in archive
    assert not list(h.BACKUP_DIR.glob('*.ugbackup'))
    return archive


def queue(h, archive):
    summary = op(h, 'preview', archive)
    assert summary['ready'] and not summary['blockers']
    result = op(h, 'restore', archive, token=summary['token'], confirm=True)
    h.sys.argv = h.jobs[-1][-3:]
    stage = Path(h.sys.argv[-1])
    assert SECRET not in repr(h.jobs) and h.gateway_private not in repr(h.jobs)
    assert stage.suffix == '.migration' and stage.stat().st_mode & 0o777 == 0o600
    assert not zipfile.is_zipfile(stage)
    return result, stage


def test_transfer_encrypted_dry_run_and_recover_exact_identity(source, capsys):
    h = source
    accounts = h.load_meta()
    tunnel = h.load_tunnels()
    old_wg = h.wg.read_bytes()
    secret = h.SECRET_KEY.read_text()
    archive = package(h)
    assert not zipfile.is_zipfile(io.BytesIO(archive))
    fresh(h)
    before = h.PANEL_DATABASE.read_bytes()
    summary = op(h, 'preview', archive)
    assert summary['ready'] and len(summary['token']) == 64 and summary['hub']
    assert all(summary[field] == 1 for field in ('users', 'limits', 'usage_rows', 'nodes', 'tunnels'))
    assert summary['bytes'] > 0 and summary['files'] >= 10
    assert 'alice' not in repr(summary) and h.gateway_private not in repr(summary)
    assert h.PANEL_DATABASE.read_bytes() == before and not h.wg.exists() and not h.jobs
    job, stage = queue(h, archive)
    h.main()
    assert h.gateway_private not in capsys.readouterr().out
    status = json.loads(h.RESTORE_STATUS.read_text())
    assert status['id'] == job['restore_id'] and status['phase'] == 'restored'
    assert not stage.exists() and (h.BACKUP_DIR / status['safety_backup']).is_file()
    assert h.wg.read_bytes() == old_wg and h.wg.stat().st_mode & 0o777 == 0o600
    assert h.load_tunnels() == tunnel and h.load_meta() == accounts
    assert h.load_nodes()['nodes'][NODE]['usage_pending']
    assert 'engine_job' not in h.load_nodes()['nodes'][NODE]
    assert (h.USER_CONFIG_DIR / 'alice').read_text() == 'max-same-clients = 10\n'
    assert h.SECRET_KEY.read_text() == secret
    assert 'destination-token' in h.TELEGRAM_BACKUP.read_text()
    assert h.META.with_name("api-token").read_text() == 'destination-key'
    with closing(sqlite3.connect(h.META.with_name('traffic.db'))) as db:
        assert db.execute('SELECT * FROM usage').fetchall() == [('alice', 12345, 65432)]
    with closing(sqlite3.connect(h.PANEL_DATABASE)) as db:
        assert db.execute('SELECT username FROM admins').fetchall() == [('alice',)]


def test_legacy_and_telegram_restore_cannot_import_identity(fast):
    h = fast
    encrypted = package(h)
    raw = h.migration_open(encrypted, SECRET)
    with pytest.raises(ValueError):
        h.validate_backup_archive(raw)
    with pytest.raises(ValueError):
        h.open_backup_upload(encrypted, SECRET, encrypted=True)
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        assert archive.read('root/' + h.MIGRATION_WG) == h.wg.read_bytes()
        assert 'root/etc/ocserv-panel/api-token' not in archive.namelist()
        assert 'root/etc/ocserv-panel/telegram-backup.json' not in archive.namelist()
    with zipfile.ZipFile(io.BytesIO(h.create_backup()[1])) as archive:
        assert 'root/' + h.MIGRATION_WG not in archive.namelist()


@pytest.mark.parametrize('bad', ['password', 'tamper', 'truncate', 'plain'])
def test_tampering_and_missing_passphrase_never_start_worker(fast, bad):
    h = fast
    archive = package(h)
    damaged = {'password': archive, 'tamper': archive[:-1] + bytes([archive[-1] ^ 1]),
               'truncate': archive[:-4], 'plain': h.migration_open(archive, SECRET)}[bad]
    with pytest.raises(ValueError, match='^migration_invalid$'):
        op(h, 'preview', damaged, passphrase='' if bad == 'password' else SECRET)
    assert not h.jobs


@pytest.mark.parametrize('bad', ['wg', 'link', 'hook', 'mode', 'hub', 'identity', 'peer', 'ocserv_hook', 'cert'])
def test_unsafe_or_incomplete_export_rejected(fast, bad):
    h = fast
    if bad == 'wg':
        h.wg.unlink()
    elif bad == 'link':
        moved = h.wg.rename(h.wg.with_name('private'))
        h.wg.symlink_to(moved)
    elif bad == 'hook':
        h.wg.write_text(h.wg.read_text() + 'PostUp = false\n')
    elif bad == 'mode':
        h.wg.chmod(0o644)
    elif bad == 'hub':
        h.HUB_CONFIG.unlink()
    elif bad == 'identity':
        h.wg.write_text(h.wg.read_text().replace(h.gateway_private, key_pair()[0]))
    elif bad == 'peer':
        registry = h.load_tunnels()
        registry['gateways']['a.example.test']['hub_address'] = '127.0.0.1'
        h.save_tunnels(registry)
    elif bad == 'ocserv_hook':
        h.CONFIG.write_text('connect-script = /tmp/not-managed\n')
    elif bad == 'cert':
        h.CONFIG.write_text('server-cert = /etc/letsencrypt/live/a.test/fullchain.pem\n')
    with pytest.raises(ValueError, match='^migration_unavailable$'):
        package(h)


def test_preview_is_usable_on_source_but_only_empty_target_can_import(fast):
    h = fast
    archive = package(h)
    h.inventory = [{'State': 'connected'}]
    before = h.wg.read_bytes()
    summary = op(h, 'preview', archive)
    assert not summary['ready'] and not summary['token']
    assert set(summary['blockers']) == {'not_empty', 'hub_conflict', 'sessions'}
    assert h.wg.read_bytes() == before and not h.jobs
    fresh(h)
    h.inventory = None
    assert op(h, 'preview', archive)['blockers'] == ['unknown_sessions']


@pytest.mark.parametrize('invalid', ['different', 'stale', 'confirm', 'changed', 'token'])
def test_approval_is_short_lived_and_bound_to_archive_and_empty_target(fast, invalid):
    h = fast
    archive = package(h)
    other = package(h)
    fresh(h)
    token = op(h, 'preview', archive)['token']
    if invalid == 'stale':
        token = h.migration_token(archive, int(time.time()) - 601)
    if invalid == 'changed':
        h.inventory = [{'State': 'auth'}]
    if invalid == 'token':
        token = '0' * 64
    with pytest.raises(ValueError, match='^migration_stale$'):
        op(h, 'restore', other if invalid == 'different' else archive, token=token, confirm=invalid != 'confirm')
    assert not h.jobs


@pytest.mark.parametrize('failure', ['after_write', 'new_session'])
def test_late_failure_reverts_files_and_late_session_prevents_restore(fast, failure):
    h = fast
    archive = package(h)
    fresh(h)
    _, stage = queue(h, archive)
    if failure == 'after_write':
        previous = h.validate_live_backup_data

        def check(root, *, preflight=False):
            if not preflight:
                assert h.wg.exists()
                raise RuntimeError('fixture failure after migration')
            return previous(root, preflight=True)
        h.validate_live_backup_data = check
    else:
        h.inventory = [{'State': 'connected'}]
    with pytest.raises(RuntimeError):
        h.main()
    assert not stage.exists() and not h.wg.exists() and not h.HUB_CONFIG.exists()
    assert h.SECRET_KEY.read_text() == 'fresh-host-secret'
    assert h.users_list() == {} and h.load_meta()['users'] == {}
    status = json.loads(h.RESTORE_STATUS.read_text())
    assert status['error_code'] == ('restore_rolled_back' if failure == 'after_write' else 'restore_failed')


@pytest.mark.parametrize('socket', ['/run/ocserv.socket', '/run/ocserv-socket', 'run/ocserv-socket'])
def test_ubuntu_socket_paths_and_standard_auth(fast, socket):
    h = fast
    h.CONFIG.write_text(h.CONFIG.read_text() + 'auth = "plain[passwd=/etc/ocserv/ocpasswd]"\n'
                        'run-as-user = ocserv\nrun-as-group = ocserv\n'
                        'chroot-dir = /var/lib/ocserv\nca-cert = /etc/ssl/certs/ssl-cert-snakeoil.pem\n'
                        f'socket-file = {socket}\npid-file = /run/ocserv.pid\n')
    assert package(h)
    h.CONFIG.write_text('socket-file = /tmp/unmanaged\n')
    with pytest.raises(ValueError, match='migration_unavailable'):
        package(h)


def test_no_hub_and_orphan_ledger(fast):
    h = fast
    h.HUB_CONFIG.unlink()
    h.TUNNEL.unlink()
    h.wg.unlink()
    archive = package(h)
    h.HUB_CONFIG.touch()
    h.TUNNEL.touch()
    h.wg.touch()
    fresh(h)
    assert not op(h, 'preview', archive)['hub']
    with closing(sqlite3.connect(h.META.with_name('traffic.db'))) as db:
        db.execute('CREATE TABLE usage (username TEXT PRIMARY KEY, up INTEGER, down INTEGER)')
        assert op(h, 'preview', archive)['ready']
        db.execute("INSERT INTO usage VALUES ('former', 1, 2)")
        db.commit()
        assert op(h, 'preview', archive)['blockers'] == ['not_empty']


def test_active_account_without_password_cannot_be_silently_disabled(fast):
    h = fast
    h.PASSWD.write_text('')
    with pytest.raises(ValueError, match='migration_unavailable'):
        package(h)


def test_emergency_rollback_on_hub_error_ignores_legacy_runtime(fast):
    h = fast
    archive = package(h)
    fresh(h)
    h.wg.parent.rmdir()
    h.wg.parent.symlink_to(h.CONFIG.parent)
    with pytest.raises(ValueError, match='migration_invalid'):
        op(h, 'preview', archive)
    assert not h.jobs


def test_transfer_keeps_existing_certificate_and_never_adopts_renewal_hooks(fast, tmp_path):
    from werkzeug.serving import make_ssl_devcert
    h = fast
    origin = h.Path('/etc/letsencrypt/live/a.test')
    origin.mkdir(parents=True)
    scripts = origin.parent.parent / 'renewal-hooks/deploy'
    scripts.mkdir(parents=True)
    (scripts / 'any').write_text('must never enter archive')
    cert, key = make_ssl_devcert(str(tmp_path / 'fixture'), host='a.test')
    (origin / 'privkey.pem').write_bytes(Path(key).read_bytes())
    (origin / 'fullchain.pem').write_bytes(Path(cert).read_bytes())
    h.CONFIG.write_text(h.CONFIG.read_text() + 'server-cert = /etc/letsencrypt/live/a.test/fullchain.pem\n'
                        'server-key = /etc/letsencrypt/live/a.test/privkey.pem\n')
    archive = package(h)
    raw = h.migration_open(archive, SECRET)
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        assert not any('renewal-hooks' in name for name in z.namelist())
    fresh(h)
    (origin / 'privkey.pem').unlink()
    with pytest.raises(ValueError, match='migration_invalid'):
        op(h, 'preview', archive)
    dest_cert, dest_key = make_ssl_devcert(str(tmp_path / 'destination'), host='a.test')
    (origin / 'privkey.pem').write_bytes(Path(dest_key).read_bytes())
    with pytest.raises(ValueError, match='migration_invalid'):
        op(h, 'preview', archive)
    (origin / 'fullchain.pem').write_bytes(Path(dest_cert).read_bytes())
    queue(h, archive)
    h.main()
    assert (origin / 'privkey.pem').read_bytes() == Path(dest_key).read_bytes()
    assert (origin / 'fullchain.pem').read_bytes() == Path(dest_cert).read_bytes()
