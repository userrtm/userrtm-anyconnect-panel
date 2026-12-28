"""The SSH menu and two-port handover using private DBs and stubbed services."""
import json
import os
import pty
import select
import sqlite3
import sys
import time
from pathlib import Path
from unittest.mock import Mock, patch

import pytest
from werkzeug.security import check_password_hash

import update_panel as updater
from test_diagnostics37 import web, BASE
import test_nodes as nodes


ROOT = Path(__file__).resolve().parents[1]


def test_admin_menu_on_interactive_terminal(tmp_path):
    db = tmp_path / 'panel.db'
    secret = tmp_path / 'secret'
    secret.write_text('before')
    with sqlite3.connect(db) as con:
        con.execute('CREATE TABLE admins (username TEXT PRIMARY KEY, password_hash TEXT)')
        con.execute("INSERT INTO admins VALUES ('original', 'old')")
    original = (ROOT / 'scripts/any-menu.sh').read_text()
    menu = tmp_path / 'menu.sh'
    test = original.replace('if [[ $EUID -ne 0 ]]', 'if false').replace(
        '/var/lib/ocserv-panel/panel.db', str(db)).replace('/etc/ocserv-panel/secret_key', str(secret))
    test = test.replace('$APP_DIR/.venv/bin/python', sys.executable).replace(
        "os.chown(p,0,grp.getgrnam('ocserv-panel').gr_gid)", 'pass')
    menu.write_text("systemctl() { echo mock-service \"$@\"; }\nclear() { :; }\n" + test)
    pid, fd = pty.fork()
    if pid == 0:
        os.execv('/bin/bash', ['bash', str(menu)])
    output = b''

    def send(prompt, line):
        nonlocal output
        start = len(output)
        while prompt.encode() not in output[start:]:
            assert select.select([fd], [], [], 6)[0], output[-600:]
            output += os.read(fd, 4096)
        os.write(fd, (line + '\n').encode())

    try:
        send('Seçim: ', '3')
        send('Mevcut yönetici kullanıcı adı: ', 'original')
        send('Yeni yönetici kullanıcı adı: ', 'renamed')
        send('Enter...', '')
        prior = secret.read_text()
        assert prior != 'before'
        send('Seçim: ', '4')
        send('Yönetici kullanıcı adı: ', 'renamed')
        send('Yeni panel şifresi: ', 'temporary-78')
        send('tekrar yaz: ', 'temporary-78')
        send('Enter...', '')
        send('Seçim: ', '0')
        assert os.waitpid(pid, 0)[1] == 0
    finally:
        os.close(fd)
    assert b'temporary-78' not in output and b'EOFError' not in output
    assert output.count(b'mock-service restart ocserv-panel.service') == 2
    assert secret.read_text() != prior and secret.stat().st_mode & 0o777 == 0o640
    with sqlite3.connect(db) as con:
        name, hashed = con.execute('SELECT * FROM admins').fetchone()
    assert name == 'renamed' and check_password_hash(hashed, 'temporary-78')


@pytest.fixture
def panel(tmp_path, monkeypatch):
    for name in ['PANEL_UNIT', 'PANEL_DATA', 'CONFIG_LOCK']:
        monkeypatch.setattr(updater, name, tmp_path / name)
    monkeypatch.setattr(updater, 'PANEL_SETTINGS', tmp_path)
    monkeypatch.setattr(updater, 'APP', ROOT)
    updater.PANEL_UNIT.write_text('ExecStart=gunicorn --bind 0.0.0.0:8443 --certfile x --keyfile y app:app\n')
    updater.PANEL_DATA.write_text('{"custom": 9, "subscription_base_url": "https://sub.example.test:8443"}')
    updater.PANEL_DATA.chmod(0o640)
    monkeypatch.setattr(updater, 'command', Mock(return_value=Mock(stdout='')))
    monkeypatch.setattr(updater, 'wait_for_panel', Mock())
    monkeypatch.setattr(updater, 'verify_port_subscription', Mock())
    monkeypatch.setattr(updater, 'time', Mock(wraps=time))
    updater.time.time.return_value = 1000
    return tmp_path


def choose(*lines):
    with patch('builtins.input', side_effect=lines):
        updater.change_panel_port()


def stage():
    choose('9443', 'BASLAT')
    assert '--bind 0.0.0.0:8443 --bind 0.0.0.0:9443' in updater.PANEL_UNIT.read_text()
    assert ':8443' in updater.PANEL_DATA.read_text()
    updater.time.time.return_value = 1090


def test_cutover_waits_for_each_fresh_authenticated_sync(panel):
    stage()
    node, tunnel = panel / 'nodes.json', panel / 'tunnel.json'
    node.write_text('{"nodes":{"n":{"last_seen":1090,"panel_listener":9443}}}')
    for state in [{}, {'last_seen': 1090, 'panel_listener': 8443},
                  {'last_seen': 1000, 'panel_listener': 9443}, {'last_seen': 1020, 'panel_listener': 9443},
                  {'last_seen': 1090, 'panel_listener': 9443, 'replacement': {'expires_at': 1140}}]:
        tunnel.write_text(json.dumps({'gateways': {'g': state}}))
        with pytest.raises(RuntimeError, match='gateways/g'):
            choose('BITIR')
        assert updater.PANEL_UNIT.read_text().count('--bind') == 2
    tunnel.write_text('{"gateways":{"g":{"last_seen":1090,"panel_listener":9443}}}')
    choose('BITIR', 'TASI')
    assert '--bind 0.0.0.0:9443' in updater.PANEL_UNIT.read_text()
    assert '8443' not in updater.PANEL_UNIT.read_text()
    updater.verify_port_subscription.assert_called_once()
    assert json.loads(updater.PANEL_DATA.read_text()) == {'custom':9,'subscription_base_url':'https://sub.example.test:9443'}
    assert updater.PANEL_DATA.stat().st_mode & 0o777 == 0o640
    assert all(c.args[2] == 'ocserv-panel.service' for c in updater.command.call_args_list if c.args[1] == 'restart')


def test_cancel_after_staging_even_if_new_listener_down(panel):
    original, network = updater.PANEL_UNIT.read_bytes(), updater.PANEL_DATA.read_bytes()
    stage()
    (panel / 'tunnel.json').write_text('{}')
    def check(version, listener):
        assert listener == 8443
    updater.wait_for_panel.side_effect = check
    choose('GERI')
    assert (updater.PANEL_UNIT.read_bytes(), updater.PANEL_DATA.read_bytes()) == (original, network)


@pytest.mark.parametrize('which', ['stage', 'final', 'subscription', 'new-registration'])
def test_health_failure_or_concurrent_enrollment_restores_last_good_state(panel, which):
    if which != 'stage':
        stage()
    previous = updater.PANEL_UNIT.read_bytes(), updater.PANEL_DATA.read_bytes()
    if which == 'subscription':
        updater.verify_port_subscription.side_effect = ValueError('invalid')
    elif which == 'new-registration':
        def during_reload(*args):
            (panel / 'nodes.json').write_text('{"nodes":{"new":{}}}')
        updater.verify_port_subscription.side_effect = during_reload
    else:
        updater.wait_for_panel.side_effect = [None, RuntimeError('down'), None, None]
    with pytest.raises((RuntimeError, ValueError)):
        choose(*(['9443', 'BASLAT'] if which == 'stage' else ['BITIR', 'TASI']))
    assert (updater.PANEL_UNIT.read_bytes(), updater.PANEL_DATA.read_bytes()) == previous


def test_admin_cancel_conflict_and_busy_port_are_noops(panel):
    before = updater.PANEL_UNIT.read_bytes()
    choose('9443', '')
    updater.command.return_value.stdout = 'LISTEN'
    for port in ['80', '70000', '8443', '9443']:
        with pytest.raises(ValueError):
            choose(port)
    assert updater.PANEL_UNIT.read_bytes() == before and not updater.wait_for_panel.called


@pytest.mark.parametrize('role', ['node', 'gateway'])
def test_agent_move_and_return_keep_credentials_and_pinned_ip(panel, role, monkeypatch):
    config = panel / (role + '.json')
    config.write_text('{"panel":"https://panel.example.test:8443","key":"keep","panel_ip":"192.0.2.9"}')
    before = json.loads(config.read_bytes())
    monkeypatch.setitem(updater.AGENT_FILES, role, (config, panel/'sync.lock'))
    probe = Mock(side_effect=[b'cert', b'other', b'cert', b'cert', b'cert'])
    monkeypatch.setattr(updater, 'agent_panel_cert', probe)
    with pytest.raises(RuntimeError):
        updater.move_agent_port(role, 8443, 9443)
    assert json.loads(config.read_bytes()) == before
    updater.move_agent_port(role, 8443, 9443)
    assert json.loads(config.read_bytes()) == dict(before, panel='https://panel.example.test:9443')
    assert b'keep' not in config.with_suffix('.previous-port').read_bytes()
    # Only the previous target is reachable. No need to contact broken port 9443.
    updater.move_agent_port(role, 9443, 8443)
    assert json.loads(config.read_bytes()) == before
    assert probe.call_count == 5
    probe.assert_called_with('panel.example.test','192.0.2.9',8443)


@pytest.mark.parametrize('role', ['node', 'gateway'])
def test_real_helper_records_socket_not_host_or_json(web, role):
    with patch.object(web, 'helper', nodes.helper.locked_action):
        fixture = nodes.NodeTests()
        try:
            fixture.setUp()
            if role == 'node':
                key = fixture.register('Seventh', 'node.example.test')['key']
                endpoint, file, field = '/api/nodes/sync', nodes.helper.NODES, 'nodes'
            else:
                key = fixture.panel('tunnel_enroll', domain='gateway.example.test')['key']
                endpoint, file, field = '/api/tunnel/sync', nodes.helper.TUNNEL, 'gateways'
            sock = Mock()
            sock.getsockname.return_value = ('127.0.0.1', 8443)
            client = web.app.test_client()
            def sync(token):
                return client.post(endpoint, base_url=BASE + ':9443', headers={'Authorization': 'Bearer ' + token},
                                   json={'_listener':9443}, environ_overrides={'gunicorn.socket':sock})
            assert sync(key).status_code == 200
            assert next(iter(json.loads(file.read_bytes())[field].values()))['panel_listener'] == 8443
            sock.getsockname.return_value = ('127.0.0.1', 9443)
            assert sync(key[:-1] + ('B' if key[-1] == 'A' else 'A')).status_code == 401
            assert next(iter(json.loads(file.read_bytes())[field].values()))['panel_listener'] == 8443
            assert sync(key).status_code == 200
            assert next(iter(json.loads(file.read_bytes())[field].values()))['panel_listener'] == 9443
        finally:
            fixture.doCleanups()


def test_gunicorn_dual_tls_and_real_agent_probe(tmp_path, monkeypatch):
    """Run the pinned production WSGI server on loopback only, with no system services."""
    import socket
    import subprocess
    from werkzeug.serving import make_ssl_devcert
    pytest.importorskip('gunicorn')
    cert, key = make_ssl_devcert(str(tmp_path/'loopback'), host='localhost')
    monkeypatch.setenv('SSL_CERT_FILE', cert)
    monkeypatch.setenv('PANEL_SECRET_KEY', 'private-test-session')
    db = tmp_path / 'panel.db'
    monkeypatch.setenv('PANEL_DB', str(db))
    with sqlite3.connect(db) as con:
        con.execute('CREATE TABLE admins (username TEXT PRIMARY KEY, password_hash TEXT)')
        con.execute("INSERT INTO admins VALUES ('admin', 'temporary')")
    with socket.socket() as a, socket.socket() as b:
        a.bind(('127.0.0.1', 0))
        b.bind(('127.0.0.1', 0))
        first, second = a.getsockname()[1], b.getsockname()[1]
    unit = tmp_path/'panel.service'
    flags = ['--bind', f'127.0.0.1:{first}', '--bind', f'127.0.0.1:{second}', '--certfile', cert, '--keyfile', key]
    unit.write_text('ExecStart=gunicorn ' + ' '.join(flags) + ' app:app\n')
    monkeypatch.setattr(updater, 'PANEL_UNIT', unit)
    monkeypatch.setattr(updater, 'APP', ROOT)
    cfg = tmp_path/'gateway.json'
    cfg.write_text(json.dumps({'panel':f'https://localhost:{first}', 'panel_ip':'127.0.0.1'}))
    monkeypatch.setitem(updater.AGENT_FILES, 'gateway', (cfg, tmp_path/'sync.lock'))
    process = subprocess.Popen([sys.executable, '-m', 'gunicorn', *flags, 'app:app'], cwd=ROOT)
    try:
        updater.check_listeners([first, second])
        updater.move_agent_port('gateway', first, second)
        assert json.loads(cfg.read_bytes())['panel'] == f'https://localhost:{second}'
        updater.move_agent_port('gateway', second, first)
        assert json.loads(cfg.read_bytes())['panel'] == f'https://localhost:{first}'
    finally:
        process.terminate()
        process.wait(timeout=10)


def test_subscriber_check_does_not_accept_local_certificate_alone(tmp_path, monkeypatch):
    from types import SimpleNamespace
    helper = nodes.helper
    local_cert = tmp_path / 'cert'
    local_cert.write_text('configured')
    secret = tmp_path / 'session'
    secret.write_text('private-test-fixture')
    monkeypatch.setattr(helper, 'PANEL_CERTIFICATE', local_cert)
    monkeypatch.setattr(helper, 'SECRET_KEY', secret)
    calls = []

    def offline(argv, **kwargs):
        calls.append(argv[0])
        if argv[0] == 'getent':
            return SimpleNamespace(returncode=0, stdout='1.1.1.1 STREAM fixture.example.test')
        return SimpleNamespace(returncode=0, stdout='unverified')

    monkeypatch.setattr(helper, 'run', offline)
    with pytest.raises(ValueError, match='Could not verify'):
        helper.verify_subscription_origin('https://fixture.example.test:9443', require_probe=True)
    assert calls == ['getent', 'curl']


def test_readme_ref_matches_the_installer_version():
    tag = 'v' + (ROOT / 'VERSION').read_text().strip()
    readme = (ROOT / 'README.md').read_text()
    assert f'USERRTM_INSTALL_REF={tag} bash <(curl -fsSL https://raw.githubusercontent.com/{updater.REPO}/{tag}/install.sh)' in readme
    assert 'USERRTM_INSTALL_REF:-' + tag + '}' in (ROOT / 'install.sh').read_text()


def test_subscription_change_during_cutover_keeps_both_ports(panel):
    stage()
    replacement = b'{"subscription_base_url":"https://external.example.test:8443"}'
    updater.verify_port_subscription.side_effect = lambda _: updater.PANEL_DATA.write_bytes(replacement)
    with pytest.raises(RuntimeError, match='değişti'):
        choose('BITIR','KORU')
    assert updater.PANEL_UNIT.read_text().count('--bind') == 2
    assert updater.PANEL_DATA.read_bytes() == replacement
