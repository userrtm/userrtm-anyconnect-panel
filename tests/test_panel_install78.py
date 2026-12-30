"""Run the installer against an isolated filesystem and simulated Ubuntu services."""
import os
from pathlib import Path
import re
import shutil
import sqlite3
import subprocess
import sys
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
DOMAINS = 'vpn.example.test\nprofile.example.test\n'
CREDENTIALS = 'myadmin\nexample-password\n'


@pytest.fixture
def lab(tmp_path):
    root, src = tmp_path / 'system', tmp_path / 'source'
    for folder in ('run', 'var/lib', 'usr/local/bin', 'usr/local/sbin', 'usr/bin', 'etc/sudoers.d',
                   'etc/systemd/system', 'etc/sysctl.d', 'etc/ocserv', 'bin'):
        (root / folder).mkdir(parents=True, exist_ok=True)
    for folder in ('scripts', 'helper', 'templates', 'static'):
        (src / folder).mkdir(parents=True)
    (root / 'etc/os-release').write_text('NAME="Ubuntu"\nID=ubuntu\nVERSION_ID="24.04"\n')
    (src / 'VERSION').write_text('1.8.78\n')
    for name in ('helper/dns-router.py', 'helper/panel-traffic', 'scripts/any-menu.sh',
                 'scripts/ocserv-nat', 'scripts/tunnel-hub.py', 'requirements.txt'):
        (src / name).touch()
    (src / 'scripts/ocserv-nat').write_text('#!/bin/bash\n[[ "$1" == --check && $FAIL != nat ]]\n')
    (src / 'helper/ocserv-panel-helper').write_text("print('user@example.test')\n")
    (src / 'helper/panel-traffic').write_text("recovery_config = lambda text: text\n")
    (src / 'update_panel.py').write_text("""
import sys, os
latest_release = read_status = version_number = None
ocserv_configuration = lambda text: text

def wait_for_panel(version, **kwargs):
    with open(os.environ['LOG'], 'a') as log:
        print("local-https", version, file=log)
    if os.environ['FAIL'] == 'https':
        raise RuntimeError('No matching HTTPS responder.')

if __name__ == '__main__':
    with open(os.environ['LOG'], 'a') as output:
        print('updater', *sys.argv[1:], file=output)
""")
    # Keep the application bootstrap and SQLite schema real. Only mock the OS
    # paths, privilege checks and DNS. No live service or package manager is used.
    for name in ('scripts/install-core.sh', 'scripts/install-preflight.py', 'app.py'):
        content = re.sub(r'/(?:etc|usr|run|var|opt)/', lambda m: str(root) + m[0], (ROOT / name).read_text())
        content = content.replace('$EUID -ne 0', '0 -ne 0').replace(str(root) + '/usr/bin/env bash', '/bin/bash')
        content = content.replace('import socket\n', 'import socket\nsocket.getaddrinfo = lambda *a, **k: []\n')
        (src / name).write_text(content)
    commands = root / 'bin'
    for name in ('bash', 'cat', 'chmod', 'cp', 'dirname', 'flock', 'grep', 'mkdir', 'mktemp', 'mv', 'openssl', 'rm'):
        (commands / name).symlink_to(shutil.which(name))
    (root / 'usr/bin/python3').symlink_to(sys.executable)

    def stub(name, body=':'):
        path = commands / name
        path.write_text('#!/bin/bash\nset -eu\necho "' + name + ' $*" >>"$LOG"\n' + body + '\n')
        path.chmod(0o755)

    for name in ('id', 'usermod', 'chown', 'getent', 'sysctl', 'ocserv', 'visudo', 'gunicorn'):
        stub(name)
    stub('ss', '''if [[ "$BLOCK" && "$*" == *"sport = :$BLOCK" ]]; then echo "LISTEN busy"; fi
    if [[ -e "$ROOT/started" && "$*" == *"sport = :443" ]]; then
        pid=87
        [[ "$*" != *" -u "* || $FAIL != foreign ]] || pid=99
        if [[ "$*" != *" -u "* || $FAIL != udp ]]; then
            echo 'LISTEN *:443 users:(("ocserv",pid='"$pid"',fd=7))'
        fi
    fi''')
    stub('occtl', 'if [[ $FAIL == clients ]]; then echo "[{}]"; else echo "[]"; fi')
    stub('apt-get', 'if [[ "$FAIL" == apt && "$*" == *"install -y"* ]]; then exit 31; fi')
    stub('systemctl', '''if [[ "$*" == *MainPID* ]]; then echo 87; exit 0; fi
    if [[ $1 == is-active ]]; then
        if [[ ${!#} == ocserv.service ]]; then [[ -e "$ROOT/started" || $FAIL == clients ]] || exit 3; fi
        if [[ $FAIL == "dead-${!#}" ]]; then exit 3; fi
    fi
    if [[ $1 == restart || $1 == start || "$*" == *"--now"* ]] && [[ ${!#} == ocserv.service ]]; then
        : > "$ROOT/started"
    fi
    if [[ $1 == show ]]; then
        echo LoadState=loaded
        if [[ $FAIL == active ]]; then echo ActiveState=active; else echo ActiveState=inactive; fi
    fi
    if [[ "$FAIL" == timer && "$*" == *expire.timer ]]; then exit 32; fi''')
    stub('pip', 'if [[ "$FAIL" == pip && "$*" == *"install -r"* ]]; then exit 33; fi')
    stub('ufw', '''if [[ $1 == status ]]; then
        echo 'Status: active'
        if [[ "$FAIL" == deny ]]; then echo '80/tcp   DENY IN  Anywhere'; fi
    fi''')
    stub('certbot', '''if [[ "$FAIL" == acme ]]; then exit 34; fi
    d="$ROOT/etc/letsencrypt/live/vpn.example.test"
    mkdir -p "$d"
    openssl req -x509 -newkey ec -pkeyopt ec_paramgen_curve:prime256v1 -nodes -days 1 \
        -subj /CN=vpn.example.test -addext subjectAltName=DNS:vpn.example.test,DNS:profile.example.test \
        -keyout "$d/privkey.pem" -out "$d/fullchain.pem" 2>/dev/null''')
    stub('install', '''args=()
    while (( $# )); do
        case "$1" in
            -o|-g) shift 2 ;;
            *) args+=("$1"); shift ;;
        esac
    done
    [[ "${args[-1]}" == "$ROOT/"* ]]
    exec "$INSTALL" "${args[@]}"''')
    stub('python3', '''if [[ "$1" == -m && "$2" == venv ]]; then
        bin="${!#}/bin"
        mkdir -p "$bin"
        cp "$PATH/pip" "$PATH/gunicorn" "$PATH/python" "$bin/"
    else
        exec "$PYTHON" "$@"
    fi''')
    stub('python', '''"$PYTHON" "$@"
    if [[ "$FAIL" == committed ]]; then exit 35; fi''')
    stub('sudo', '''[[ "$*" == "-u ocserv-panel -g ocserv-panel -- "* ]]
    shift 5
    if [[ "$FAIL" == permissions && "$1" == /bin/sh ]]; then exit 1; fi
    exec "$@"''')
    log = tmp_path / 'commands'
    log.touch()

    def run(data='', fail='', block='', fresh=False):
        result = subprocess.run(
            ['bash', str(src / 'scripts/install-core.sh'), *(['--panel'] if fresh else [])],
            input=data, capture_output=True, text=True, timeout=20, cwd=tmp_path, start_new_session=True,
            env={'PATH': str(commands), 'LOG': str(log), 'ROOT': str(root), 'PYTHON': sys.executable,
                 'INSTALL': shutil.which('install'), 'PYTHONPATH': os.environ.get('PYTHONPATH', ''),
                 'FAIL': fail, 'BLOCK': str(block)})
        return result

    return SimpleNamespace(root=root, src=src, run=run, log=log.read_text,
                           state=root / 'var/lib/userrtm-panel-install.state',
                           db=root / 'var/lib/ocserv-panel/panel.db')


def admins(lab):
    with sqlite3.connect(lab.db) as con:
        return con.execute('SELECT username,password_hash FROM admins').fetchall()


def test_resume_at_package_download_pip_and_admin_eof(lab):
    first = lab.run(DOMAINS, 'apt', fresh=True)
    assert first.returncode == 31, first
    assert lab.state.read_text().splitlines() == ['packages', '1.8.78', *DOMAINS.splitlines()]
    assert lab.state.stat().st_mode & 0o777 == 0o600
    assert 'certbot certonly' not in lab.log()
    pip = lab.run(fail='pip')
    assert pip.returncode == 33, pip
    assert lab.state.read_text().splitlines()[0] == 'application'
    assert not (lab.root / 'opt/ocserv-panel/VERSION').exists()
    assert lab.log().index('ufw allow 80/tcp') < lab.log().index('certbot certonly')
    (lab.root / 'etc/ocserv/ocpasswd').write_text('existing:password-record\n')
    network = lab.root / 'var/lib/ocserv-panel/network.json'
    network.write_text('{"custom":true}')
    settings = [network, *(lab.root / 'etc/ocserv-panel' / n for n in ('secret_key', 'api-token', 'tls/privkey.pem'))]
    before = [f.read_bytes() for f in settings]
    eof = lab.run('myadmin\n')
    assert eof.returncode != 0 and 'Panel admin username' in eof.stdout, eof
    assert lab.state.read_text().splitlines()[0] == 'admin'
    assert not lab.db.exists()
    assert (lab.root / 'etc/ocserv-panel').stat().st_mode & 0o777 == 0o750
    assert (lab.root / 'etc/ocserv-panel/secret_key').stat().st_mode & 0o777 == 0o640
    assert (lab.root / 'opt/ocserv-panel').stat().st_mode & 0o005 == 0o005
    assert 'chown root:ocserv-panel ' + str(lab.root / 'etc/ocserv-panel/secret_key') in lab.log()
    denied = lab.run(CREDENTIALS, fail='permissions')
    assert denied.returncode != 0 and 'cannot access' in denied.stderr
    assert not lab.db.exists()
    result = lab.run(CREDENTIALS)
    assert result.returncode == 0, result
    assert not lab.state.exists()
    assert [a[0] for a in admins(lab)] == ['myadmin']
    assert [f.read_bytes() for f in settings] == before
    assert (lab.root / 'etc/ocserv/ocpasswd').read_text() == 'existing:password-record\n'
    assert lab.log().count('apt-get --no-remove install -y') == 2
    assert lab.log().count('certbot certonly') == lab.log().count('updater --setup') == 1
    assert lab.log().count('pip install -r') == 2
    assert 'updater --local' not in lab.log()
    assert lab.run().returncode == 0
    assert lab.log().count('updater --local') == 1


def test_resume_after_admin_commit_and_after_services_started(lab):
    first = lab.run(DOMAINS + CREDENTIALS, 'committed', fresh=True)
    assert first.returncode == 35, first
    before = admins(lab)
    assert len(before) == 1
    retry = lab.run('myadmin\nchanged\n', fail='timer')
    assert retry.returncode == 32, retry
    assert lab.state.read_text().splitlines()[0] == 'services'
    assert lab.run(block=8443).returncode == 0
    assert admins(lab) == before
    assert lab.log().splitlines().count('python app.py bootstrap') == 1
    assert lab.log().count('systemctl restart ocserv.service') == 1


@pytest.mark.parametrize('bad', ['symlink', 'mode', 'release', 'stage', 'host', 'users', 'db', 'orphan'])
def test_untrusted_or_unrelated_partial_install_is_never_bootstrapped(lab, bad):
    lab.state.write_text('packages\n1.8.78\n' + DOMAINS)
    lab.state.chmod(0o600)
    if bad == 'symlink':
        lab.state.rename(lab.state.with_suffix('.copy'))
        lab.state.symlink_to(lab.state.with_suffix('.copy'))
    elif bad == 'mode':
        lab.state.chmod(0o644)
    elif bad == 'release':
        (lab.src / 'VERSION').write_text('1.8.99')
    elif bad == 'stage':
        lab.state.write_text('unexpected\n1.8.78\n' + DOMAINS)
    elif bad == 'host':
        lab.state.write_text('packages\n1.8.78\n../bad\nprofile.example.test\n')
    elif bad == 'users':
        path = lab.root / 'etc/ocserv-panel/users.json'
        path.parent.mkdir()
        path.write_text('{"users":{}}')
    else:
        if bad == 'orphan':
            lab.state.unlink()
        lab.db.parent.mkdir()
        lab.db.write_text('preserve')
    assert lab.run(DOMAINS, fresh=True).returncode != 0
    assert not lab.log()
    if lab.db.exists():
        assert lab.db.read_text() == 'preserve'


@pytest.mark.parametrize('problem', ['missing-ss', 'deny', 'port80', 'broken-tls'])
def test_preflight_stops_before_package_or_firewall_changes(lab, problem):
    if problem == 'missing-ss':
        (lab.root / 'bin/ss').unlink()
    if problem == 'broken-tls':
        cert = lab.root / 'etc/letsencrypt/live/vpn.example.test/fullchain.pem'
        cert.parent.mkdir(parents=True)
        cert.write_text('unpaired')
    result = lab.run(DOMAINS, fail=problem, block=80 if problem == 'port80' else '', fresh=True)
    assert result.returncode != 0 and not lab.state.exists()
    assert all(cmd not in lab.log() for cmd in ('apt-get', 'ufw allow', 'certbot certonly'))


def test_acme_retry_skips_successful_package_install(lab):
    failed = lab.run(DOMAINS, fail='acme', fresh=True)
    assert failed.returncode == 34, failed
    assert lab.state.read_text().startswith('certificate\n')
    retry = lab.run(CREDENTIALS)
    assert retry.returncode == 0, retry
    assert lab.log().count('apt-get --no-remove install -y') == 1
    assert lab.log().count('certbot certonly') == 2


@pytest.mark.parametrize('name', [
    'opt/ocserv-panel/VERSION', 'etc/ocserv-panel/users.json', 'etc/ocserv-panel/secret_key',
    'etc/systemd/system/ocserv-panel.service', 'etc/ocserv/ocserv.conf', 'etc/ocserv/ocpasswd',
])
def test_standalone_records_never_trigger_automatic_takeover(lab, name):
    existing = lab.root / name
    existing.parent.mkdir(exist_ok=True, parents=True)
    existing.write_text('standalone data')
    result = lab.run(DOMAINS + CREDENTIALS, fresh=True)
    assert result.returncode != 0 and not lab.state.exists()
    assert existing.read_text() == 'standalone data'
    assert all(cmd not in lab.log() for cmd in ('apt-get', 'updater', 'ufw allow', 'certbot certonly'))


def test_standalone_conversion_requires_explicit_consent_and_an_offline_service(lab):
    config = lab.root / 'etc/ocserv/ocserv.conf'
    passwd = lab.root / 'etc/ocserv/ocpasswd'
    passwd.write_text('standalone:record\n')
    config.write_text('route = default\n')
    attempt = 'MIGRATE\n' + DOMAINS
    assert lab.run(attempt, fail='active', fresh=True).returncode != 0
    assert 'apt-get' not in lab.log()
    assert lab.run(attempt, fail='apt', fresh=True).returncode == 31
    assert config.read_text() == 'route = default\n'
    result = lab.run(CREDENTIALS)
    assert result.returncode == 0, result
    assert passwd.read_text() == 'standalone:record\n'
    assert [p.read_text() for p in config.parent.glob('ocserv.conf.backup.*')] == ['route = default\n']
