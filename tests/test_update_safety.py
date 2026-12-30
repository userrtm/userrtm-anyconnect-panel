"""Exercise the actual updater against an isolated installation, with no system services."""
import io
import itertools
import json
import os
import runpy
import sqlite3
import sys
import subprocess
import tarfile
import threading
import time
import zipfile
from pathlib import Path
from subprocess import CompletedProcess
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from werkzeug.serving import make_server, make_ssl_devcert

import update_panel as updater

ROOT = Path(__file__).resolve().parents[1]
CANDIDATE = (ROOT / 'VERSION').read_text().strip()
REAL_HEALTH = updater.wait_for_panel


@pytest.fixture
def installation(tmp_path, monkeypatch):
    # For release verification, export the clean main commit and set this path.
    # A shallow CI checkout still runs every test with a prior-version fixture.
    base = Path(os.environ.get('USERRTM_PRIOR_RELEASE', ROOT))
    if base != ROOT:
        assert (base / 'VERSION').read_text().strip() == '1.8.30'
    for name in ('APP', 'CONFIG', 'STATUS', 'PRIVATE_RECOVERY', 'UNIT', 'PANEL_UNIT', 'MTU_UNIT', 'RECOVERY_UNIT', 'CERT_HOOK',
                 'DNS_ROUTER_UNIT', 'BACKUP_UNIT', 'BACKUP_TIMER', 'PANEL_SPEED_ACCESS', 'CONFIG_LOCK'):
        value = tmp_path / getattr(updater, name).relative_to('/')
        value.parent.mkdir(parents=True, exist_ok=True)
        monkeypatch.setattr(updater, name, value)
    files = {name: tmp_path / target.relative_to('/') for name, target in updater.FILES.items()}
    monkeypatch.setattr(updater, 'FILES', files)
    for name, target in files.items():
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes((base / name).read_bytes())
        if name.startswith(('helper/', 'scripts/')):
            target.chmod(0o755)
    if base == ROOT:
        files['VERSION'].write_text('1.8.30\n')
        files['helper/ocserv-panel-helper'].write_bytes(b'# Prior helper without encrypted delivery.\n')
        files['app.py'].write_bytes(files['app.py'].read_bytes() + b'\n# prior release\n')
    (updater.APP / 'requirements.txt').write_bytes((base / 'requirements.txt').read_bytes())
    updater.CONFIG.write_text('tcp-port = 443\nudp-port = 443\nmtu = 1290\nserver-cert = /custom/cert.pem\n'
                              'server-key = /custom/key.pem\ndns = 9.9.9.9\nroute = default\n')
    updater.PANEL_UNIT.write_text('ExecStart=gunicorn --bind 0.0.0.0:8443\n')
    updater.BACKUP_UNIT.write_text('legacy unit\n')
    updater.CERT_HOOK.write_text('# custom renewal hook\n')
    db = tmp_path / 'panel.db'
    with sqlite3.connect(db) as con:
        con.execute('CREATE TABLE admins(username TEXT, password_hash TEXT)')
        con.execute('INSERT INTO admins VALUES (?, ?)', ('test', 'test-hash'))
    con.close()
    monkeypatch.setenv('PANEL_DB', str(db))
    monkeypatch.setenv('PANEL_SECRET_KEY', 'local-test')
    retained = {
        'etc/ocserv/ocpasswd': b'alice::test-hash\n',
        'etc/ocserv-panel/users.json': b'{"users":{"alice":{"status":"active","max_same_clients":10}}}',
        'etc/ocserv/config-per-user/alice': b'max-same-clients = 10\n',
        'etc/ocserv-panel/secret_key': b'test-secret',
        'etc/ocserv-panel/tls/fullchain.pem': b'existing certificate',
        'etc/ocserv-panel/tls/privkey.pem': b'existing key',
        'var/lib/ocserv-panel/panel.db': db.read_bytes(),
        'etc/ocserv/ocserv.conf': updater.CONFIG.read_bytes(),
    }
    for name, data in retained.items():
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    original_run_path = runpy.run_path
    backups = tmp_path / 'backups'

    def load(path, *args, **kwargs):
        module = original_run_path(path, *args, **kwargs)
        if str(path).endswith('ocserv-panel-helper'):
            payload = {name: (value, 0o600, 0, 0) for name, value in retained.items()}
            lock_path = type(module['CUSTOMER_LOCK'])(tmp_path / 'users.lock')
            changes = dict(BACKUP_DIR=backups, CUSTOMER_LOCK=lock_path,
                           TELEGRAM_BACKUP=updater.STATUS.with_name('telegram-backup.json'),
                           backup_sources=lambda *, deferred=None: (payload, {}))
            module.update(changes)
            module['create_backup'].__globals__.update(changes)
        return module

    monkeypatch.setattr(runpy, 'run_path', load)
    monkeypatch.setattr(os, 'fchown', lambda *_: None)
    commands = []
    active = {'ocserv-panel.service'}

    def command(*args, **kwargs):
        commands.append(args)
        code = 3 if args[:2] == ('systemctl', 'is-active') and args[-1] not in active else 0
        result = CompletedProcess(args, code, stdout='', stderr='')
        if kwargs.get('check', True):
            result.check_returncode()
        return result

    monkeypatch.setattr(updater, 'command', command)
    monkeypatch.setattr(updater, 'wait_for_panel', lambda version: None)

    def cli(*args):
        with patch.object(sys, 'argv', ['update_panel.py', *args]), patch.object(os, 'geteuid', return_value=0):
            updater.main()

    return SimpleNamespace(cli=cli, commands=commands, active=active, retained=retained, root=tmp_path,
                           backups=backups, original={p: p.read_bytes() for p in files.values()})


def test_update_and_manual_rollback_preserve_customers_tls_ports_and_disabled_services(installation):
    env = installation
    env.cli('--local', str(ROOT))
    assert json.loads(updater.STATUS.read_text())['phase'] == 'installed'
    assert all(path.read_bytes() == (ROOT / name).read_bytes() for name, path in updater.FILES.items())
    backup, = env.backups.glob('userrtm-panel-pre-update-*.zip')
    assert backup.stat().st_mode & 0o777 == 0o600
    with zipfile.ZipFile(backup) as z:
        assert z.testzip() is None
        for name, expected in env.retained.items():
            assert z.read('root/' + name) == expected
    snapshot, = updater.list_snapshots()
    assert snapshot['version'] == '1.8.30'
    assert updater.BACKUP_TIMER.is_file()
    # Even an unchanged file later overwritten by another update must be recoverable.
    updater.FILES['static/style.css'].write_bytes(b'changed later')
    env.cli('--rollback', snapshot['id'])
    assert json.loads(updater.STATUS.read_text())['phase'] == 'rolled_back'
    assert not updater.BACKUP_TIMER.exists()
    assert updater.BACKUP_UNIT.read_text() == 'legacy unit\n'
    assert updater.CERT_HOOK.read_text() == '# custom renewal hook\n'
    assert updater.PANEL_UNIT.read_text().endswith(':8443\n')
    for name, expected in env.retained.items():
        assert (env.root / name).read_bytes() == expected
    for target, original in env.original.items():
        assert target.read_bytes() == original
    assert not any(cmd[1] == 'enable' or cmd[1] in ('start', 'restart') and cmd[-1] != 'ocserv-panel.service'
                   for cmd in env.commands if cmd[0] == 'systemctl')


def test_failed_backup_prevents_application_writes(installation):
    env = installation
    env.retained['var/lib/ocserv-panel/panel.db'] = b'broken'
    with pytest.raises(ValueError, match='SQLite'):
        env.cli('--local', str(ROOT))
    assert all(p.read_bytes() == data for p, data in env.original.items())
    assert not env.commands
    assert not updater.list_snapshots()


def test_stopped_panel_remains_stopped_even_on_rollback(installation):
    env = installation
    env.active.clear()
    with patch.object(updater, 'wait_for_panel') as health:
        env.cli('--local', str(ROOT))
        env.cli('--rollback', updater.list_snapshots()[0]['id'])
        health.assert_not_called()
    assert not any(c[0] == 'systemctl' and c[1] in ('restart', 'enable', 'start') for c in env.commands)


def test_failed_manual_rollback_recovers_candidate_and_checks_health(installation):
    env = installation
    env.cli('--local', str(ROOT))
    snapshot, = updater.list_snapshots()
    with patch.object(updater, 'wait_for_panel', side_effect=[RuntimeError('test failure'), None]) as health:
        with pytest.raises(RuntimeError, match='test failure'):
            env.cli('--rollback', snapshot['id'])
    assert [call.args[0] for call in health.call_args_list] == ['1.8.30', CANDIDATE]
    assert all(path.read_bytes() == (ROOT / name).read_bytes() for name, path in updater.FILES.items())
    assert updater.BACKUP_TIMER.is_file()


def test_partial_write_failure_removes_added_files_and_restores_prior_files(installation):
    env = installation
    apply = updater.apply_file
    failed = False

    def interrupt(target, state):
        nonlocal failed
        if not failed and target == updater.BACKUP_TIMER:
            failed = True
            raise OSError('injected disk error')
        apply(target, state)

    with patch.object(updater, 'apply_file', side_effect=interrupt):
        with pytest.raises(OSError, match='injected disk error'):
            env.cli('--local', str(ROOT))
    assert all(p.read_bytes() == data for p, data in env.original.items())
    assert not updater.DNS_ROUTER_UNIT.exists()
    assert updater.BACKUP_UNIT.read_text() == 'legacy unit\n'


def test_snapshot_cannot_write_through_symlink(installation):
    env = installation
    env.cli('--local', str(ROOT))
    snapshot, = updater.list_snapshots()
    path = updater.FILES['static/style.css']
    path.unlink()
    path.symlink_to(updater.CONFIG)
    with pytest.raises(ValueError, match='regular file'):
        env.cli('--rollback', snapshot['id'])
    assert path.is_symlink()
    assert updater.CONFIG.read_bytes() == env.retained['etc/ocserv/ocserv.conf']


@pytest.mark.parametrize('bad_health', [False, True])
def test_https_health_on_real_panel_and_recovery(installation, bad_health):
    env = installation
    cert, key = make_ssl_devcert(str(env.root / 'test'), host='vpn.example.test')
    visited = []

    def serve(environ, start_response):
        # Use the actual currently installed Flask health endpoint and SQLite database.
        application = runpy.run_path(str(updater.APP / 'app.py'))
        visited.append(application['PANEL_VERSION'])
        if bad_health and application['PANEL_VERSION'] == CANDIDATE:
            application['local_health'].__globals__['DB_PATH'] = env.root / 'missing.db'
        return application['app'](environ, start_response)

    server = make_server('127.0.0.1', 0, serve, ssl_context=(cert, key))
    updater.PANEL_UNIT.write_text(f'ExecStart=gunicorn --bind 0.0.0.0:{server.server_port} --certfile {cert}\n')
    thread = threading.Thread(target=server.serve_forever, kwargs={'poll_interval': 0.02}, daemon=True)
    thread.start()
    try:
        # Keep retries short on an intentionally broken DB, without mocking TLS or HTTP.
        clock = SimpleNamespace(time_ns=time.time_ns, time=time.time, sleep=lambda _: None,
                                monotonic=itertools.count(step=13).__next__)
        with patch.object(updater, 'wait_for_panel', REAL_HEALTH), patch.object(updater, 'time', clock):
            if bad_health:
                with pytest.raises(RuntimeError, match='did not start'):
                    env.cli('--local', str(ROOT))
                assert visited == [CANDIDATE, '1.8.30']
                assert all(p.read_bytes() == data for p, data in env.original.items())
            else:
                env.cli('--local', str(ROOT))
                assert visited == [CANDIDATE]
    finally:
        server.shutdown()
        thread.join(timeout=3)
        server.server_close()


def test_online_candidate_verifies_archive_and_takes_data_backup(installation):
    env = installation
    revision = 'd' * 40
    body = io.BytesIO()
    with tarfile.open(fileobj=body, mode='w:gz') as archive:
        for name in [*updater.FILES, 'requirements.txt']:
            archive.add(ROOT / name, arcname='release/' + name)
    body.seek(0)
    body.geturl = lambda: f'https://codeload.github.com/{updater.REPO}/tar.gz/{revision}'
    with patch.object(updater, 'update_candidate', return_value=(CANDIDATE, revision)), \
            patch.object(updater, 'urlopen', return_value=body):
        env.cli('--online')
    assert json.loads(updater.STATUS.read_text())['phase'] == 'installed'
    assert len(list(env.backups.glob('userrtm-panel-pre-update-*.zip'))) == 1
    assert updater.list_snapshots()[0]['version'] == '1.8.30'


def test_certificate_renewal_does_not_activate_stopped_services(installation, monkeypatch):
    env = installation
    env.active.clear()
    lineage = env.root / 'live' / 'vpn.example.test'
    updater.CONFIG.write_text(f'server-cert = {lineage}/fullchain.pem\n')
    monkeypatch.setattr(updater, 'CERT_DIR', lineage.parent)
    monkeypatch.setenv('RENEWED_LINEAGE', str(lineage))
    updater.renew_certificate('vpn.example.test')
    assert ('/usr/local/sbin/ocserv-panel-sync-cert', str(lineage)) in env.commands
    assert all(c[1] == 'is-active' for c in env.commands if c[0] == 'systemctl')


def test_bootstrap_retains_per_domain_tls_and_routes(installation):
    config = updater.CONFIG
    vhost = '[vhost:gateway.example.test]\nserver-cert = /gateway/fullchain.pem\nserver-key = /gateway/privkey.pem\nroute = 10.1.0.0/16\n'
    config.write_text('auth = "pam"\ntcp-port = 443\n' + vhost)
    script = (ROOT / 'scripts/install-core.sh').read_text().split("<<'PY'\n", 1)[1].split('\nPY\n', 1)[0]
    with patch.object(sys, 'argv', ['-', str(config), 'vpn.example.test',
                                   str(ROOT / 'update_panel.py'), str(ROOT / 'helper/panel-traffic')]):
        exec(compile(script, 'install-core-migration', 'exec'), {})
    result = config.read_text()
    assert result.endswith(vhost)
    assert 'tcp-port = 443\n' in result and 'udp-port = 443\n' in result
    assert 'server-cert = /etc/letsencrypt/live/vpn.example.test/fullchain.pem' in result


def test_unmodified_v1830_refuses_transition_before_writes(installation):
    env = installation
    base = os.environ.get('USERRTM_PRIOR_RELEASE')

    def legacy_bytes(name):
        if base:
            return (Path(base) / name).read_bytes()
        result = subprocess.run(['git', 'show', '7506692a3d64b147fa294481edfe0ca17d64b238:' + name],
                                cwd=ROOT, capture_output=True)
        if result.returncode:
            pytest.skip('Set USERRTM_PRIOR_RELEASE to the original v1.8.30 tree in a shallow checkout.')
        return result.stdout

    legacy = {}
    exec(compile(legacy_bytes('update_panel.py'), 'v1.8.30/update_panel.py', 'exec'), legacy)
    (updater.APP / 'requirements.txt').write_bytes(legacy_bytes('requirements.txt'))
    legacy.update(APP=updater.APP, CONFIG=updater.CONFIG, FILES=updater.FILES,
                  command=lambda *_a, **_kw: pytest.fail('A legacy system operation was attempted.'),
                  replace_file=lambda *_a, **_kw: pytest.fail('A legacy file write was attempted.'))
    with pytest.raises(RuntimeError, match='server-side upgrade'):
        legacy['upgrade'](ROOT)
    assert not updater.list_snapshots()
    assert all(p.read_bytes() == data for p, data in env.original.items())
    assert updater.CONFIG.read_bytes() == env.retained['etc/ocserv/ocserv.conf']
    env.cli('--local', str(ROOT))
    assert json.loads(updater.STATUS.read_text())['phase'] == 'installed'


def test_installed_settings_survive_upgrade_and_boot_guard(installation):
    env = installation
    env.active.update(['ocserv.service', 'ocserv-nat.service'])
    custom = {
        updater.CONFIG: updater.CONFIG.read_bytes() + b'[vhost:ingress.example.test]\nmtu = 1280\n',
        updater.DNS_ROUTER_UNIT: b'[Service]\nRestartSec=10\n',
        updater.BACKUP_TIMER: b'[Timer]\nOnBootSec=15min\n',
        env.root / 'etc/wireguard/userrtm-hub.conf': b'[Interface]\nPrivateKey = test-only\n',
        env.root / 'etc/ocserv-panel/dns-routing.json': b'{"enabled":true,"default_upstreams":["9.9.9.9"]}',
    }
    for path, data in custom.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    env.cli('--local', str(ROOT))
    env.cli('--mtu-guard')
    assert all(path.read_bytes() == data for path, data in custom.items())
    assert not any(c[0] == 'systemctl' and c[1] in ('restart', 'enable', 'start', 'kill')
                   and c[-1] != 'ocserv-panel.service' for c in env.commands)


def test_failed_crypto_check_leaves_all_software_in_place(installation):
    env = installation
    with patch.object(updater, 'check_crypto', side_effect=RuntimeError('scrypt unavailable')):
        with pytest.raises(RuntimeError, match='scrypt'):
            env.cli('--local', str(ROOT))
    assert all(p.read_bytes() == data for p, data in env.original.items())
    assert not env.commands and not env.backups.exists()
    assert not updater.list_snapshots()


@pytest.mark.parametrize('previously_active', [True, False])
def test_offline_recovery_after_loss_of_panel_files(installation, previously_active):
    env = installation
    if not previously_active:
        env.active.clear()
    env.cli('--local', str(ROOT))
    env.commands.clear()
    env.active.clear()  # No panel process available at recovery time.
    for name in ('app.py', 'update_panel.py', 'VERSION'):
        updater.FILES[name].unlink()
    users = env.root / 'etc/ocserv-panel/users.json'
    users.write_bytes(b'{"users":{"alice":{},"newuser":{}}}')
    tool = updater.FILES['helper/ocserv-panel-helper'].with_name('userrtm-panel-recover')
    assert tool.stat().st_mode & 0o777 == 0o700
    # Load the separate executable with only its host paths and system calls redirected.
    isolated = runpy.run_path(str(tool))['main']
    path_names = [name for name, value in vars(updater).items() if isinstance(value, Path)]
    health = []
    isolated.__globals__.update({name: getattr(updater, name) for name in path_names})
    isolated.__globals__.update(FILES=updater.FILES, command=updater.command, wait_for_panel=health.append,
                                urlopen=lambda *_a, **_kw: pytest.fail('Recovery must work offline'))
    with patch.object(sys, 'argv', [str(tool), '--recover']), patch.object(os, 'geteuid', return_value=0):
        isolated()
    assert json.loads(updater.STATUS.read_text())['phase'] == 'rolled_back'
    assert all(p.read_bytes() == data for p, data in env.original.items())
    assert 'newuser' in json.loads(users.read_text())['users']
    assert health == (['1.8.30'] if previously_active else [])
    assert (('systemctl', 'restart', 'ocserv-panel.service') in env.commands) is previously_active


def test_recovery_rejects_modified_archive_even_if_tar_members_are_intact(installation):
    env = installation
    env.cli('--local', str(ROOT))
    marker = json.loads(updater.recovery_marker().read_bytes())
    with updater.CONFIG.with_name(marker['file']).open('ab') as archive:
        archive.write(b'changed')
    env.commands.clear()
    with pytest.raises(ValueError, match='verified update record'):
        env.cli('--recover')
    assert not env.commands
    assert (updater.APP / 'VERSION').read_text().strip() == CANDIDATE


@pytest.mark.parametrize('pid', ['0', '417', ''])
def test_retired_vhosts_removed_only_on_cold_start(installation, pid):
    prefix = updater.CONFIG.read_text() + '# BEGIN UserrTM ingress vhosts\n[vhost:active.example.test]\nmtu = 1280\n'
    retired = ('# BEGIN UserrTM retired ingress vhosts\n[vhost:old.example.test]\nauth = "pam"\n\n'
               '[vhost:older.example.test]\nmtu = 1280\n# END UserrTM retired ingress vhosts\n')
    suffix = '# END UserrTM ingress vhosts\n[vhost:custom.example.test]\nmtu = 1350\n'
    updater.CONFIG.write_text(prefix + retired + suffix)
    with patch.object(updater, 'command', return_value=CompletedProcess([], 0, stdout=pid)) as command:
        installation.cli('--mtu-guard')
    assert updater.CONFIG.read_text() == prefix + ('' if pid == '0' else retired) + suffix
    assert not any(c.args[1] in ('kill', 'reload', 'restart') for c in command.call_args_list)
    assert sum(c.args[0] == 'ocserv' for c in command.call_args_list) == (2 if pid == '0' else 0)


@pytest.mark.parametrize('downgrade', ['manual', 'offline'])
def test_legacy_telegram_never_sends_plaintext_on_downgrade(installation, downgrade):
    env = installation
    path = updater.STATUS.with_name('telegram-backup.json')
    token = '123456:' + 'X' * 32
    path.write_text(json.dumps({'token': token, 'chat_id': '123', 'interval_hours': '5'}))
    env.cli('--local', str(ROOT))
    migrated = json.loads(path.read_bytes())
    assert migrated == {'bot_token': token, 'chat_id': '123', 'interval_hours': '5'}
    secret = 'fixture-non-exportable-key'
    migrated['encryption'] = {'key': secret}
    path.write_text(json.dumps(migrated))
    if downgrade == 'manual':
        env.cli('--rollback', updater.list_snapshots()[0]['id'])
    else:
        env.cli('--recover')
    hold = updater.PRIVATE_RECOVERY / 'telegram-settings.json'
    assert path.is_dir() and not list(path.iterdir())
    assert json.loads(hold.read_bytes()) == migrated
    assert (hold.stat().st_mode & 0o777, hold.parent.stat().st_mode & 0o777) == (0o600, 0o700)
    assert not hold.is_relative_to(path.parent)
    for archive in updater.CONFIG.parent.glob('*.tar.gz'):
        with tarfile.open(archive) as snapshot:
            for entry in snapshot:
                assert secret.encode() not in snapshot.extractfile(entry).read()
    if os.environ.get('USERRTM_PRIOR_RELEASE'):
        legacy = runpy.run_path(str(updater.FILES['helper/ocserv-panel-helper']))['send_panel_backup'].__globals__
        legacy.update(CONFIG=updater.CONFIG, TELEGRAM_BACKUP=path, TELEGRAM_BACKUP_UNIT=updater.BACKUP_UNIT,
                      TELEGRAM_BACKUP_TIMER=updater.BACKUP_UNIT, NAT='test-nat', BACKUP_DIR=env.backups,
                      run=lambda *_a, **_kw: CompletedProcess([], 0, stdout='', stderr=''),
                      telegram_send_document=lambda *_: pytest.fail('A plaintext send was attempted.'))
        assert legacy['maintenance_state']()['telegram_backup']['configured'] is False
        with pytest.raises(RuntimeError):
            legacy['send_panel_backup']()
        with pytest.raises(RuntimeError):
            legacy['queue_panel_backup']()
        with pytest.raises(IsADirectoryError):
            legacy['configure_telegram_backup'](token, '456', '5')
    env.cli('--local', str(ROOT))
    assert json.loads(path.read_bytes()) == migrated
    assert not hold.exists()


def test_failed_initial_transition_cannot_resume_old_plaintext_schedule(installation):
    env = installation
    path = updater.STATUS.with_name('telegram-backup.json')
    path.write_text(json.dumps({'token': 'old', 'chat_id': '1', 'interval_hours': '10'}))
    with patch.object(updater, 'wait_for_panel', side_effect=[RuntimeError('test outage'), None]):
        with pytest.raises(RuntimeError, match='test outage'):
            env.cli('--local', str(ROOT))
    assert path.is_dir()
    assert not list(path.iterdir())
    assert (updater.APP / 'VERSION').read_text().strip() == '1.8.30'
    env.cli('--local', str(ROOT))
    assert json.loads(path.read_bytes())['bot_token'] == 'old'


def test_legacy_config_snapshot_cannot_drop_live_vhosts(installation):
    env = installation
    env.active.add('ocserv.service')
    _, archive = updater.software_backup([updater.CONFIG])
    current = updater.CONFIG.read_bytes() + b'[vhost:new.example.test]\nmtu = 1290\n'
    updater.CONFIG.write_bytes(current)
    env.cli('--rollback', archive.name.removesuffix('.tar.gz').split('-')[-1])
    assert updater.CONFIG.read_bytes() == current
    assert not any(c[:2] == ('systemctl', 'kill') for c in env.commands)


def test_failed_settings_write_keeps_credentials_outside_legacy_helper(installation):
    env = installation
    path = updater.STATUS.with_name('telegram-backup.json')
    path.write_text(json.dumps({'token': 'preserve-me', 'chat_id': '1', 'interval_hours': '5'}))
    replace = updater.replace_file

    def disk_full(target, *args):
        if target == path:
            raise OSError('injected disk error')
        return replace(target, *args)

    with patch.object(updater, 'replace_file', side_effect=disk_full):
        with pytest.raises(OSError, match='injected disk error'):
            env.cli('--local', str(ROOT))
    assert path.is_dir() and not list(path.iterdir())
    assert (updater.APP / 'VERSION').read_text().strip() == '1.8.30'
    env.cli('--local', str(ROOT))
    assert json.loads(path.read_bytes())['bot_token'] == 'preserve-me'
