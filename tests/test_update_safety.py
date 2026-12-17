"""Exercise the actual updater against an isolated installation, with no system services."""
import io
import itertools
import json
import os
import runpy
import sqlite3
import sys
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
    for name in ('APP', 'CONFIG', 'STATUS', 'UNIT', 'PANEL_UNIT', 'MTU_UNIT', 'RECOVERY_UNIT', 'CERT_HOOK',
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
            changes = dict(BACKUP_DIR=backups, CUSTOMER_LOCK=tmp_path / 'users.lock',
                           backup_sources=lambda: (payload, {}))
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
