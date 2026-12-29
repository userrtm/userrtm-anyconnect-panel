"""Simulate two complete VPS handoffs without contacting a server or invoking host services."""
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from test_restore_integration import load_module

PANEL = 'https://panel.example.test:8443'
HOST = 'vpn.example.test'
CODE = 'R1-' + 'f' * 43
KEY = {'node': 'a' * 24 + '.' + 'b' * 43, 'gateway': 'c' * 43}
HUB = {'address': '10.78.0.7', 'tcp_port': 443, 'udp_port': 443,
       'endpoint': 'panel.example.test:51821', 'public_key': 'x' * 43 + '='}
PUBLIC = 'y' * 43 + '='
SECRET = 'z' * 43 + '='


@pytest.fixture
def lab(tmp_path):
    m = load_module('convert89', 'scripts/convert-role.py')
    state = SimpleNamespace(services=set(), relay=False, phase='prepared', events=[], commands=[],
                            fail='', idle=True, ready=True, retries=0)
    root = tmp_path / 'remote-vps'
    (root / 'var/lib').mkdir(parents=True)

    def relocate(value):
        if isinstance(value, Path) and value.is_absolute() and value.parts[1] in ('etc', 'usr', 'run', 'var'):
            return root / value.relative_to('/')
        if isinstance(value, list):
            return [relocate(item) for item in value]
        if isinstance(value, dict):
            return {k: relocate(v) for k, v in value.items()}
        return value

    for k, v in list(vars(m).items()):
        if k.isupper() and k not in ('PRE', 'ENGINE', 'NODE', 'GATE'):
            setattr(m, k, relocate(v))
    for module in (m.NODE, m.GATE):
        for k, v in module.items():
            if isinstance(v, Path):
                module[k] = relocate(v)
    m.os = SimpleNamespace(**vars(os))
    m.os.geteuid = lambda: 0
    m.getpass = SimpleNamespace(GetPassWarning=Warning, getpass=lambda prompt: CODE)
    m.time = SimpleNamespace(monotonic=lambda: 0, sleep=lambda seconds: None)
    m.EXCLUDE = (root / 'opt/ocserv-panel',)
    m.PRE.update(check_port=lambda *a, **k: None, check_vpn_ports=lambda *a, **k: None,
                 check_node_acme=lambda domain: m.require(domain == HOST))
    m.runpy = SimpleNamespace(run_path=lambda path: {'acme_email': lambda: 'ops@example.test'})

    def trusted(path, directory=False):
        assert path.is_relative_to(root) and not path.is_symlink()
        assert path.is_dir() if directory else path.is_file()

    def idle():
        if not state.idle:
            raise m.ENGINE['Busy']

    m.ENGINE.update(trusted=trusted, idle=idle)
    m.NODE.update(has_admission_hooks=lambda: True, local_health=lambda config: {'vpn_ready': state.ready},
                  boot_seconds=lambda: 10)
    m.GATE.update(gateway_private_key=lambda: SECRET, wireguard_peer=lambda ip: HUB['public_key'],
                  exists=lambda: state.relay, has_recent_handshake=lambda peer: True,
                  verify_route=lambda route: None if state.ready else 'tls')

    def system(*args):
        state.commands.append(args)
        name = args[-1]
        if args[0] == 'is-enabled':
            return 'enabled' if name in state.services else 'disabled'
        if args[0] == 'show':
            if args[2] == 'ExecStart':
                return '{ path=/usr/sbin/ocserv ; }'
            if args[2] == 'MainPID':
                return '4100'
            return 'active' if name in state.services else 'inactive'
        if args[0] == 'start' or args[:2] == ('enable', '--now'):
            state.services.add(name)
        elif args[0] in ('disable', 'stop'):
            state.services.discard(name)
        elif args[0] != 'daemon-reload':
            pytest.fail(str(args))
        return ''

    def units(role):
        for path in m.paths(role):
            if path in (m.REGISTER[role].parent, m.NODE['OCSERV'], m.GATE['WG_CONFIG']):
                continue
            path.parent.mkdir(parents=True, exist_ok=True)
            if path == m.CURRENT:
                continue
            if path.parent == m.SBIN and path.name in m.TOOLS:
                path.symlink_to(m.CURRENT / path.name)
                continue
            path.write_text('fixture')
        if role == 'node':
            target = m.CURRENT.parent / 'release'
            target.mkdir(parents=True, exist_ok=True)
            for name in m.TOOLS:
                (target / name).write_text('engine-admission.lock')
            m.CURRENT.symlink_to(target)

    def start_vpn():
        state.services.update((m.VPN, m.NAT))
        m.NODE['OCSERV'].parent.mkdir(parents=True, exist_ok=True)
        m.NODE['OCSERV'].write_text('auth = "plain[passwd=/run/ocserv-node/ocpasswd]"\n'
                                    'tcp-port = 443\nudp-port = 443\n')

    def run(*args, **kwargs):
        state.commands.append(tuple(str(x) for x in args))
        if args[0] == 'ss':
            return 'LISTEN users:(("ocserv-main",pid=4100,fd=5))'
        if args[0] == 'wg':
            if args[1] == 'genkey':
                return SECRET
            if args[1] == 'pubkey':
                assert kwargs['data'] == SECRET + '\n'
            return HUB['public_key'] if args[-1] == 'peers' else PUBLIC
        if args[0] == 'nft':
            if args[1] == '-n':
                return ('table ip userrtm_relay { "userrtm" 10.78.0.1 counter tcp_rx counter udp_rx'
                        ' counter tcp_tx counter udp_tx }')
            if args[1] == 'delete':
                state.relay = False
            if args[1] == '-f':
                assert 'table ip userrtm_relay' in kwargs['data']
                state.relay = True
            return ''
        if args[0] == '/bin/bash':
            if args[3] == 'units':
                units(state.target)
            elif args[3] == 'packages':
                assert state.phase == 'prepared' and m.SERVICE[state.source] in state.services
            else:
                pytest.fail(str(args))
            return ''
        if args[0] == 'install' or args[0] == m.SBIN / 'ocserv-nat':
            return ''
        if args[0] == m.NODE_AGENT:
            if args[1] == 'certificate':
                if state.fail == 'certificate':
                    raise m.Refused('acme')
                start_vpn()
            if args[1] == 'sync':
                m.save(m.NODE['SNAPSHOT'], {'deadline': 600, 'accounts': {'foo': 'a' * 9000}})
            return ''
        if args[0] == m.TUNNEL_AGENT:
            state.relay = True
            m.save(m.GATE['ROUTE'], {'hub': HUB})
            return ''
        pytest.fail(str(args))

    def api(config, path, body, headers, *, timeout=6):
        data = json.loads(body)
        phase = data.pop('phase')
        assert timeout == (22 if phase in ('status', 'commit') else 6)
        state.events.append(phase)
        assert headers['Authorization'] == 'Bearer ' + KEY[state.source]
        assert path == '/api/servers/convert' and config['panel'] == PANEL
        if phase == 'switch' and state.target == 'gateway':
            assert data.pop('wireguard_key') == PUBLIC
        assert data == {'source': state.source, 'target': state.target, 'code': CODE}
        reply = {'host': HOST, 'port': 443}
        assert m.REGISTER[state.source].is_file()
        if phase == 'prepare' and state.fail == 'busy' and state.retries == 0:
            state.retries += 1
            reply['state'] = 'busy'
        elif phase == 'switch':
            assert m.SERVICE[state.source] in state.services and m.ACTIVE.is_file()
            if state.fail == 'switch':
                raise OSError

            if state.fail == 'late_login':
                return b'{"state":"busy"}'
            state.phase = 'switched'
            reply.update(key='bad' if state.fail == 'bad' else KEY[state.target])
            if state.target == 'gateway':
                reply.update(hub=HUB)
        elif phase == 'status':
            assert m.SERVICE[state.source] not in state.services
            assert m.SERVICE[state.target] in state.services
            state.phase = 'ready'
        elif phase == 'commit':
            assert state.phase == 'ready' and state.ready
            state.phase = 'committed'
            if state.fail in ('lost', 'offline'):
                raise OSError
        elif phase == 'abort':
            if state.fail == 'offline':
                raise OSError
            if state.phase != 'committed':
                state.phase = 'aborted'
        reply.setdefault('state', state.phase)
        return json.dumps(reply).encode()

    def seed(source):
        state.source = source
        state.target = 'node' if source == 'gateway' else 'gateway'
        state.services.update((m.TIMER[source], m.SERVICE[source]))
        m.RUNTIME[source].mkdir(mode=0o700, parents=True)
        config = {'panel': PANEL, 'key': KEY[source]}
        if source == 'node':
            config.update(admission=True, host=HOST, port=443)
            start_vpn()
        else:
            config.update(hub=True)
            state.relay = True
            m.save(m.GATE['ROUTE'], {'hub': HUB})
            m.GATE['write'](m.GATE['WG_CONFIG'], m.GATE['gateway_wireguard'](SECRET, HUB))
        m.save(m.REGISTER[source], config)
        units(source)
        return SimpleNamespace(origin=PANEL, panel_ip=None, target=state.target)

    m.unit, m.run = system, run
    m.GATE['request_panel'] = api
    return m, state, seed


@pytest.mark.parametrize('source', ['node', 'gateway'])
@pytest.mark.parametrize('outcome', ['normal', 'busy', 'lost'])
def test_installer_handoff(lab, source, outcome, capsys):
    m, s, seed = lab
    args = seed(source)
    s.fail = outcome
    m.main(args)
    assert not m.ACTIVE.exists() and not m.REGISTER[source].exists()
    assert m.private(m.REGISTER[args.target])['key'] == KEY[args.target]
    assert m.SERVICE[args.target] in s.services and m.SERVICE[source] not in s.services
    assert s.events.count('prepare') == (3 if outcome == 'busy' else 2)
    assert s.events.count('switch') == s.events.count('commit') == 1
    assert s.phase == 'committed' and s.relay == (args.target == 'gateway')
    backup, = m.ROOT.glob('backup-*')
    assert m.private(backup / m.REGISTER[source].relative_to('/'))['key'] == KEY[source]
    logs = capsys.readouterr().out + str(s.commands)
    for secret in (CODE, KEY['node'], KEY['gateway'], SECRET):
        assert secret not in logs


@pytest.mark.parametrize('source', ['node', 'gateway'])
@pytest.mark.parametrize('failure', ['unhealthy', 'switch', 'offline'])
def test_failure_restores_or_resolves_without_tearing_down_committed_target(lab, source, failure):
    m, s, seed = lab
    args = seed(source)
    s.fail, s.ready = failure, failure != 'unhealthy'
    with pytest.raises((OSError, m.Refused)):
        m.main(args)
    if failure == 'offline':
        assert m.ACTIVE.stat().st_mode & 0o777 == 0o600
        assert m.SERVICE[args.target] in s.services and m.REGISTER[source].exists()
        s.fail = ''
        m.main(args)
        assert not m.ACTIVE.exists() and s.phase == 'committed'
        assert s.events.count('switch') == 1 and not m.REGISTER[source].exists()
        return
    assert s.phase == 'aborted' and not m.ACTIVE.exists()
    assert not m.REGISTER[args.target].exists()
    assert m.SERVICE[source] in s.services and m.TIMER[source] in s.services
    assert s.relay == (source == 'gateway')
    assert m.private(m.REGISTER[source])['key'] == KEY[source]


def test_acme_failure_reinstates_original_relay(lab):
    m, s, seed = lab
    args = seed('gateway')
    s.fail = 'certificate'
    with pytest.raises(m.Refused, match='acme'):
        m.main(args)
    assert s.relay and m.WG in s.services and m.VPN not in s.services


@pytest.mark.parametrize('case', ['origin', 'hub', 'users', 'foreign', 'manual', 'port', 'key', 'code'])
def test_fail_closed_before_switch(lab, case):
    m, s, seed = lab
    args = seed('gateway' if case == 'manual' else 'node')
    if case == 'origin':
        args.origin = 'https://unrelated.example.test:8443'
    elif case == 'hub':
        m.EXCLUDE[0].mkdir(parents=True)
    elif case == 'users':
        s.idle = False
    elif case == 'foreign':
        m.GATE['WG_CONFIG'].parent.mkdir(parents=True)
        m.GATE['WG_CONFIG'].write_text('foreign')
    elif case == 'manual':
        m.save(m.GATE['CONFIG'], {**m.private(m.GATE['CONFIG']), 'hub': False})
    elif case == 'port':
        m.PRE['check_port'] = lambda *a, **k: m.require(False)
    elif case == 'key':
        m.REGISTER[s.source].chmod(0o644)
    else:
        m.getpass.getpass = lambda prompt: KEY['gateway']
    with pytest.raises((m.Refused, m.ENGINE['Busy'])):
        m.main(args)
    assert 'switch' not in s.events and m.SERVICE[s.source] in s.services
    assert not any(cmd[0] in ('disable', 'stop') for cmd in s.commands)


@pytest.mark.parametrize('source', ['node', 'gateway'])
def test_immediate_round_trip_uses_previous_target_as_new_source(lab, source):
    m, s, seed = lab
    args = seed(source)
    m.main(args)
    s.phase = 'prepared'
    s.source, s.target = s.target, s.source
    args.target = source
    m.main(args)
    assert m.SERVICE[source] in s.services and m.REGISTER[source].exists()
    assert m.SERVICE[s.source] not in s.services and not m.REGISTER[s.source].exists()
    assert s.events.count('commit') == 2 and len(list(m.ROOT.glob('backup-*'))) == 2


@pytest.mark.parametrize('failure', ['late_login', 'bad'])
def test_switch_race_or_malformed_key_does_not_stop_source(lab, failure):
    m, s, seed = lab
    args = seed('node')
    s.fail = failure
    with pytest.raises(m.Refused):
        m.main(args)
    assert not any(cmd[0] in ('disable', 'stop') for cmd in s.commands)
    assert s.phase == 'aborted' and not m.ACTIVE.exists()


@pytest.mark.parametrize('role', ['node', 'gateway'])
def test_normal_role_command_dispatches_before_enrollment_or_packages(tmp_path, role):
    scripts = Path(__file__).resolve().parents[1] / 'scripts'
    source = 'install-node.sh' if role == 'node' else 'install-tunnel.sh'
    origin = tmp_path / ('etc/userrtm-tunnel/gateway.json' if role == 'node' else 'etc/ocserv-node/node.json')
    origin.parent.mkdir(parents=True)
    origin.write_text('fixture')
    (tmp_path / 'etc/os-release').write_text('Ubuntu')
    (tmp_path / 'run').mkdir()
    tools = tmp_path / 'bin'
    tools.mkdir()
    for name in ('flock', 'grep', 'dirname'):
        (tools / name).symlink_to(shutil.which(name))
    for name in ('ss', 'systemctl', 'sysctl'):
        (tools / name).symlink_to(shutil.which('false'))
    source_text = (scripts / source).read_text().replace('$EUID', '0')
    source_text = re.sub(r'/(etc|run|usr/local|opt|var)/', lambda m: str(tmp_path) + m[0], source_text)
    source_text = source_text.replace('/usr/bin/python3', sys.executable)
    (tmp_path / source).write_text(source_text)
    (tmp_path / 'convert-role.py').write_text('import sys; print(*sys.argv[1:])')
    cmd = ['/bin/bash', str(tmp_path / source)]
    if role == 'gateway':
        cmd.append('--gateway')
    result = subprocess.run([*cmd, PANEL], text=True, capture_output=True, timeout=5,
                            env={'PATH': str(tools)}, check=True)
    assert result.stdout.strip() == f'{role} {PANEL}' and not result.stderr


@pytest.mark.parametrize('which', ['installation', 'sync', 'certificate', 'admission'])
def test_existing_lock_preserves_source_and_never_switches(lab, which):
    m, s, seed = lab
    args = seed('node')
    m.ROOT.mkdir(mode=0o700)
    path = {'installation': m.ROOT / 'install.lock',
            'sync': m.RUNTIME['node'] / 'sync.lock',
            'certificate': m.REGISTER['node'].with_suffix('.lock'),
            'admission': m.RUNTIME['node'] / 'engine-admission.lock'}[which]
    m.time.monotonic = iter(range(0, 10000, 50)).__next__
    with path.open('a') as other:
        m.fcntl.flock(other, m.fcntl.LOCK_SH)
        with pytest.raises(BlockingIOError):
            m.main(args)
    assert 'switch' not in s.events and m.VPN in s.services
    assert not any(cmd[0] in ('disable', 'stop') for cmd in s.commands)
