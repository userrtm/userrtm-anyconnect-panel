"""Run the installer against a temporary filesystem with stubbed Ubuntu services."""
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest


SCRIPTS = Path(__file__).resolve().parents[1] / 'scripts'
ORIGIN = 'https://panel.example.test:8443'


@pytest.fixture
def node(tmp_path):
    root = tmp_path / 'root'
    scripts = root / 'scripts'
    tools = root / 'bin'
    for folder in ('scripts', 'bin', 'etc/ocserv', 'run', 'usr/local/sbin', 'usr/local/lib/userrtm-node/current'):
        (root / folder).mkdir(parents=True)
    (root / 'etc/os-release').write_text('Ubuntu')
    for tool in ('flock', 'grep', 'dirname', 'install', 'ln', 'cat', 'chmod', 'rm', 'touch'):
        (tools / tool).symlink_to(shutil.which(tool))
    (tools / 'python3').symlink_to(sys.executable)

    def stub(path, body):
        path.write_text('#!/bin/bash\nset -eu\necho "${0##*/} $*" >> "$ROOT/log"\n' + body)
        path.chmod(0o755)
    stub(root / 'usr/local/lib/userrtm-node/current/any-node', '')
    stub(tools / 'sysctl', '')
    stub(tools / 'ss', 'if [[ $FAIL == busy ]]; then echo "LISTEN *:443"; fi')
    stub(tools / 'systemctl', r"""
unit=${!#}
case "$1" in
  show)
    load=not-found
    active=inactive
    [[ ! -f $ROOT/$unit.mask ]] || load=masked
    [[ ! -f $ROOT/$unit.active ]] || active=active
    if [[ $4 == --value ]]; then echo "$load"
    else printf 'LoadState=%s\nActiveState=%s\n' "$load" "$active"; fi ;;
  is-enabled) [[ -f $ROOT/$unit.enabled ]] ;;
  mask)
    [[ $2 == --runtime ]]
    touch "$ROOT/$unit.mask"
    [[ $FAIL != "$unit" ]] ;;
  unmask) [[ $2 == --runtime ]]; rm -f "$ROOT/$unit.mask" ;;
  disable) rm -f "$ROOT/$unit.enabled" ;;
  daemon-reload|enable|start) ;;
  *) exit 98 ;;
esac
""")
    stub(tools / 'apt-get', r"""
if [[ $1 == install ]]; then
  [[ -f $ROOT/ocserv.service.mask && -f $ROOT/ocserv.socket.mask ]] || exit 97
  touch "$ROOT/ocserv.service.enabled" "$ROOT/ocserv.socket.enabled" "$ROOT/etc/ocserv/ocserv.conf"
  if [[ $FAIL == install ]]; then exit 29; fi
  if [[ $FAIL == signal ]]; then kill -TERM "$PPID"; fi
elif [[ $1 == --simulate && $FAIL == missing ]]; then
  exit 30
elif [[ ${!#} == update && $FAIL == update ]]; then
  exit 31
fi
""")
    # Use the real enrollment and port checks. Network, credentials and root
    # access are substituted in the copied scripts, never on this host.
    agent = (SCRIPTS / 'node-agent.py').read_text().split("if __name__ == '__main__':")[0]
    (scripts / 'node-agent.py').write_text(agent + """
if __name__ == '__main__':
    root = Path(os.environ['ROOT'])
    CONFIG = root / 'etc/ocserv-node/node.json'
    os.geteuid = lambda: 0
    getpass.getpass = lambda prompt: 'N1-' + 'a' * 24 + '.' + 'b' * 43
    def fetch(config, report, *, action):
        with (root / 'log').open('a') as log:
            print('registration', action, file=log)
        return {'key': 'a' * 24 + '.' + 'c' * 43, 'port': 443, 'host': 'node.example.test'}
    main()
""")
    preflight = (SCRIPTS / 'install-preflight.py').read_text()
    (scripts / 'install-preflight.py').write_text(
        "import socket\nsocket.getaddrinfo = lambda *a, **kw: []\n" + preflight)
    (root / 'update_panel.py').write_text('import sys\nassert sys.argv[1] == "--node-local"\n')
    source = (SCRIPTS / 'install-node.sh').read_text().replace('$EUID', '0')
    source = re.sub(r'/(etc|run|usr/local|opt)/', lambda m: str(root) + m[0], source)
    source = source.replace('/usr/bin/python3', str(tools / 'python3'))
    copied = scripts / 'install-node.sh'
    copied.write_text(source)

    def run(*args, fail=''):
        return subprocess.run(['/bin/bash', str(copied), *args], text=True, capture_output=True,
                              stdin=subprocess.DEVNULL, timeout=15,
                              env={'ROOT': str(root), 'PATH': str(tools), 'FAIL': fail})
    return root, run


@pytest.mark.parametrize('failure,code', [('update', 31), ('missing', 30), ('install', 29),
                                          ('signal', 143), ('ocserv.socket', 1)])
def test_interrupted_node_install_restores_units_then_reuses_registration(node, failure, code):
    root, run = node
    enabled = root / 'ocserv.socket.enabled'
    enabled.touch()
    result = run(ORIGIN, fail=failure)
    assert result.returncode == code, result
    assert not list(root.glob('*.mask'))
    assert list(root.glob('*.enabled')) == [enabled]
    config = root / 'etc/ocserv-node/node.json'
    registered = config.read_bytes()
    assert json.loads(registered)['guided'] is True
    resumed = run(ORIGIN + '/login')
    assert resumed.returncode == 0, resumed
    assert 'Resuming installation' in resumed.stdout
    assert registered == config.read_bytes()
    log = (root / 'log').read_text()
    assert log.count('registration enroll') == 2  # one preflight + one exchange
    assert 'systemctl enable --now userrtm-node-sync.timer' in log
    assert 'any-node enable-telemetry' in log
    assert not list(root.glob('*.mask')) and list(root.glob('*.enabled')) == [enabled]
    assert 'c' * 43 not in log + result.stdout + resumed.stdout


@pytest.mark.parametrize('state', ['ocserv.service.mask', 'ocserv.socket.mask',
                                   'ocserv.service.active', 'ocserv.socket.active'])
def test_preserve_administrator_masks_and_active_users(node, state):
    root, run = node
    (root / state).touch()
    result = run(ORIGIN)
    assert result.returncode != 0 and 'Cannot safely install' in result.stderr
    assert (root / state).exists()
    assert all(line.startswith('systemctl show ') for line in (root / 'log').read_text().splitlines())


@pytest.mark.parametrize('tool', ('ss', 'python3'))
def test_missing_tools_fail_before_registration(node, tool):
    root, run = node
    (root / 'bin' / tool).unlink()
    result = run(ORIGIN)
    assert result.returncode != 0 and 'Missing node prerequisite' in result.stderr
    assert not (root / 'log').exists()


def test_retry_rechecks_origin_and_ports_before_touching_packages(node):
    root, run = node
    assert run(ORIGIN, fail='update').returncode == 31
    config = root / 'etc/ocserv-node/node.json'
    prior = config.read_bytes()
    assert 'different panel' in run('https://other.example.test').stderr
    assert 'already in use' in run(ORIGIN, fail='busy').stderr
    assert (root / 'log').read_text().count('apt-get') == 1
    assert prior == config.read_bytes()
    result = run()
    assert result.returncode == 0 and 'Resuming installation' in result.stdout
    assert run(ORIGIN).returncode != 0  # completed setup keeps the normal registered-node guard


def test_explicitly_rejected_credentials_still_require_a_new_code(node):
    root, run = node
    assert run(ORIGIN, fail='update').returncode == 31
    config = root / 'etc/ocserv-node/node.json'
    blocked = dict(json.loads(config.read_text()), reenroll=True)
    config.write_text(json.dumps(blocked))
    assert 'new setup code' in run().stderr
    assert json.loads(config.read_text()) == blocked
    result = run(ORIGIN)
    assert result.returncode == 0, result
    assert (root / 'log').read_text().count('registration enroll') == 4
    assert 'reenroll' not in json.loads(config.read_text())


def test_unmanaged_server_is_not_adopted(node):
    root, run = node
    existing = root / 'etc/ocserv/ocserv.conf'
    existing.write_text('custom')
    result = run(ORIGIN)
    assert result.returncode != 0 and 'unmanaged' in result.stdout
    assert existing.read_text() == 'custom'
    assert not (root / 'log').exists()
