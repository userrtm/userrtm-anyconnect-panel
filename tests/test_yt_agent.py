"""Offline agent contract, failure and Ubuntu installation tests. No network changes."""
import base64
import calendar
import copy
import importlib.util
import io
import json
import os
import subprocess
from pathlib import Path
from unittest.mock import Mock
from urllib.error import HTTPError

import pytest

SCRIPTS = Path(__file__).resolve().parents[1] / 'scripts'
EXAMPLE = 'https://vpn.example.org:8443'
EXIT_ID = 'a' * 24
CREDENTIAL = EXIT_ID + '.' + 'c' * 43
ONE_TIME = EXIT_ID + '.' + 'x' * 43
PUBLIC = base64.b64encode(b'a' * 32).decode()
PEER = base64.b64encode(b'b' * 32).decode()
SOURCE = dict(role='source', enabled=True, exit_id=EXIT_ID, ip='10.244.231.2', endpoint='8.8.8.8',
              port=51986, peer_key=PEER, users=['demo'])
EXIT = dict(role='exit', enabled=True, exit_id=EXIT_ID, ip='10.244.231.1', port=51986,
            peers=[dict(ip='10.244.231.2', endpoint='1.1.1.1', public_key=PEER)])


@pytest.fixture
def agent(tmp_path):
    spec = importlib.util.spec_from_file_location('yt_agent', SCRIPTS / 'youtube-agent.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.ROOT = tmp_path
    module.WG_KEY = tmp_path / 'private'
    module.CONFIG = tmp_path / 'agent.json'
    return module


def identity(role='source'):
    return {'panel': EXAMPLE, 'key': CREDENTIAL, 'role': role, 'public_key': PUBLIC}


@pytest.mark.parametrize('cfg', [SOURCE, EXIT])
def test_service_passes_only_its_own_mounted_identity_to_wg(agent, tmp_path, monkeypatch, cfg):
    monkeypatch.delenv('USERRTM_WG_KEY_BIND', raising=False)
    agent.WG_BIND = tmp_path / 'service-only.key'
    agent.write(agent.WG_KEY, b'fixture')
    assert agent.network_key() == agent.WG_KEY
    monkeypatch.setenv('USERRTM_WG_KEY_BIND', '1')
    # A missing mount, even an identical copy or a symlink, must fail closed.
    with pytest.raises(ValueError):
        agent.network_key()
    agent.write(agent.WG_BIND, b'fixture')
    with pytest.raises(ValueError):
        agent.network_key()
    agent.WG_BIND.unlink()
    agent.WG_BIND.symlink_to(agent.WG_KEY)
    with pytest.raises(ValueError):
        agent.network_key()
    agent.WG_BIND.unlink()
    os.link(agent.WG_KEY, agent.WG_BIND)
    svc, module, _ = simulation(agent, monkeypatch, cfg)
    module['Network'].assert_called_once_with(cfg, agent.WG_BIND)
    agent.WG_KEY.chmod(0o644)
    with pytest.raises(ValueError):
        agent.network_key()
    agent.write(agent.WG_KEY, b'rotated')
    with pytest.raises(ValueError):
        agent.network_key()


def test_agent_upgrade_reuses_existing_registration_without_invitation(agent, tmp_path, monkeypatch):
    old = {**identity(), 'exit_id': EXIT_ID}
    agent.save(agent.CONFIG, old)
    agent.write(agent.WG_KEY, b'fixture')
    staged = tmp_path / 'stage'
    staged.mkdir()
    monkeypatch.setattr(agent, 'local_key', lambda path: PUBLIC)
    monkeypatch.setattr(agent.getpass, 'getpass', lambda *_: pytest.fail('must not re-enroll'))
    monkeypatch.setattr(agent, 'request', lambda *_: pytest.fail('must not contact the enrollment API'))
    agent.stage('source', EXAMPLE, staged)
    assert agent.read(staged / 'agent.json') == old
    assert agent.WG_KEY.read_bytes() == (staged / 'private').read_bytes()


@pytest.mark.parametrize('bad', [
    'http://example.org', 'https://example.org@evil.site', 'https://example.org?token',
    'https://example.org#fragment', 'https://example.org/other', 'https://example.org:',
    'https://example.org:0', 'https://example.org:70000', 'https://example.org\n',
    'https://exa_mple.org', 'https://ex.ample/path', 'https://example.org\\@evil.site',
])
def test_panel_origin_is_strict(agent, bad):
    with pytest.raises(ValueError):
        agent.origin(bad)
    assert agent.origin(EXAMPLE + '/') == EXAMPLE


def test_transport_does_not_redirect_or_put_secrets_in_urls(agent, monkeypatch):
    body = json.dumps({'key': CREDENTIAL}).encode()
    opener = Mock()

    def reply(content):
        response = io.BytesIO(content)
        response.status = 200
        response.geturl = lambda: EXAMPLE + '/api/youtube/enroll'
        return response

    def build(proxy, redirect):
        assert proxy.proxies == {}
        assert redirect.redirect_request(None, None, 307, None, {}, 'https://other.invalid') is None
        return opener

    monkeypatch.setattr(agent, 'build_opener', build)
    opener.open.return_value = reply(body)
    assert agent.request(EXAMPLE, 'enroll', ONE_TIME, {'role': 'exit'})['key'] == CREDENTIAL
    req = opener.open.call_args.args[0]
    assert req.get_header('Authorization') == 'Bearer ' + ONE_TIME
    assert req.full_url == EXAMPLE + '/api/youtube/enroll' and ONE_TIME.encode() not in req.data
    opener.open.return_value = reply(b' ' * (agent.MAX_RESPONSE + 1))
    with pytest.raises(ValueError):
        agent.request(EXAMPLE, 'enroll', ONE_TIME, {})


def test_stage_enrollment_only_sends_public_key_and_does_not_replace_active_config(agent, monkeypatch, tmp_path):
    current = identity()
    agent.save(agent.CONFIG, current)
    agent.write(agent.WG_KEY, b'not-a-real-secret')
    target = tmp_path / 'candidate'
    target.mkdir()
    monkeypatch.setattr(agent, 'local_key', lambda path: PUBLIC)
    monkeypatch.setattr(agent.getpass, 'getpass', lambda prompt: ONE_TIME)
    new = 'b' * 24 + '.' + 'z' * 43
    req = Mock(return_value={'key': new})
    monkeypatch.setattr(agent, 'request', req)
    agent.stage('source', EXAMPLE, target)
    req.assert_not_called()
    agent.stage('source', EXAMPLE, target, True)
    req.assert_called_once_with(EXAMPLE, 'enroll', ONE_TIME, {'role': 'source', 'public_key': PUBLIC})
    assert agent.read(agent.CONFIG) == current
    assert agent.read(target / 'agent.json')['key'] == new
    assert (target / 'private').stat().st_mode & 0o777 == 0o600
    for role, panel in [('exit', EXAMPLE), ('source', 'https://evil.site')]:
        with pytest.raises(ValueError):
            agent.stage(role, panel, target, True)
    req.side_effect = TimeoutError
    with pytest.raises(TimeoutError):
        agent.stage('source', EXAMPLE, target, True)
    assert agent.read(agent.CONFIG) == current


@pytest.mark.parametrize('fields', [
    dict(users=[]), dict(users=['*']), dict(users=['alice','alice']),
    dict(users=['a'] * 33), dict(users=['bad;']), dict(users=['../root']),
    dict(port='80'), dict(port=False), dict(port=22), dict(port=65536), dict(ip='10.244.231.1'),
    dict(ip='10.244.231.255'), dict(ip='10.78.0.2'), dict(endpoint='127.0.0.1'),
    dict(endpoint='169.254.169.254'), dict(endpoint='10.0.0.1'), dict(endpoint='::1'),
    dict(peer_key=PUBLIC), dict(peer_key='A' * 43 + '='), dict(enabled=1), dict(extra={}),
])
def test_source_contract_is_an_explicit_allow_list(agent, fields):
    with pytest.raises(ValueError):
        agent.validate({**SOURCE, **fields}, identity())


def test_exit_contract_and_pinned_exit(agent):
    cfg = copy.deepcopy(EXIT)
    cfg['peers'].append({'ip':'10.244.231.3', 'endpoint':'9.9.9.9',
                         'public_key':base64.b64encode(b'c' * 32).decode()})
    assert agent.validate(cfg, identity('exit')) == cfg
    for field in ('ip', 'public_key'):
        bad = copy.deepcopy(cfg)
        bad['peers'][0][field] = cfg['peers'][1][field]
        with pytest.raises(ValueError):
            agent.validate(bad, identity('exit'))
    with pytest.raises(ValueError):
        agent.validate(EXIT, {**identity('exit'), 'exit_id': 'f' * 24})
    with pytest.raises(ValueError):
        agent.validate(SOURCE, identity('exit'))


def test_customer_bytes_rates_reset_and_persistence_across_boot(agent, tmp_path):
    path = tmp_path / 'totals'
    meter = agent.Meter(path)
    first = meter.sample(100, 40, wall=100, mono=1)
    assert first['day_bytes'] == first['month_bytes'] == 140
    assert first['tx_bps'] == first['rx_bps'] == 0
    assert meter.sample(150, 50, wall=105, mono=6) == dict(day_bytes=200, month_bytes=200, rx_bps=80, tx_bps=16)
    assert meter.sample(150, 50, wall=110, mono=11)['day_bytes'] == 200
    assert meter.sample(1, 2, wall=115, mono=16)['day_bytes'] == 203
    restarted = agent.Meter(path)
    assert restarted.sample(10, 12, wall=130, mono=1)['day_bytes'] == 225
    assert (path.stat().st_mode & 0o777) == 0o600


@pytest.mark.parametrize('day, expected_month', [(15, 350), (1, 100)])
def test_utc_midnight_and_monthly_rollover(agent, tmp_path, day, expected_month):
    t = calendar.timegm((2026, 12, day, 0, 0, 0))
    meter = agent.Meter(tmp_path / 'meter')
    meter.sample(50, 100, wall=t-2, mono=32)
    result = meter.sample(150, 200, wall=t+2, mono=36)
    assert result['day_bytes'] == 100
    assert result['month_bytes'] == expected_month
    assert result['tx_bps'] == result['rx_bps'] == 200


def simulation(agent, monkeypatch, config):
    module = {'cleanup': Mock(), 'Network': Mock()}
    net = module['Network'].return_value
    net.tick.return_value = dict(state='ready', rx_bytes=111, tx_bytes=22, sessions=1, ping_ms=37)
    request = Mock(return_value={'config': config})
    monkeypatch.setattr(agent, 'request', request)
    service = agent.Service(identity(config['role']), module)
    module['cleanup'].assert_called_once()
    service.cycle()
    return service, module, request


def test_disabled_never_starts_and_can_toggle_without_reboot(agent, monkeypatch):
    disabled = dict(role='source', enabled=False, exit_id=EXIT_ID)
    service, mod, req = simulation(agent, monkeypatch, disabled)
    mod['Network'].assert_not_called()
    assert service.report['state'] == 'off'
    req.return_value = {'config': SOURCE}
    service.cycle()
    service.cycle()
    mod['Network'].assert_called_once()
    assert service.report['day_bytes'] == 133
    assert req.call_args.args[-1]['dns_only'] is True
    assert set(req.call_args.args[-1]) == {'dns_only', 'role', 'public_key', 'version', 'state', 'sessions',
                                           'ping_ms', 'day_bytes', 'month_bytes', 'rx_bps', 'tx_bps'}
    assert agent.read(agent.CONFIG)['exit_id'] == EXIT_ID
    req.return_value = {'config': disabled}
    service.cycle()
    mod['Network'].return_value.close.assert_called_once()
    assert service.report['state'] == 'off' and service.report['day_bytes'] == 133


@pytest.mark.parametrize('code', [401, 403, 410])
def test_revoke_immediately_closes_active_route(agent, monkeypatch, code):
    service, mod, req = simulation(agent, monkeypatch, SOURCE)
    req.side_effect = HTTPError(EXAMPLE, code, 'revoked', {}, None)
    service.cycle()
    mod['Network'].return_value.close.assert_called_once()
    assert service.report['state'] == 'error' and service.net is None


def test_panel_lease_failed_probe_and_automatic_recovery(agent, monkeypatch):
    clock = Mock(return_value=100)
    monkeypatch.setattr(agent, 'boot_time', clock)
    service, mod, req = simulation(agent, monkeypatch, SOURCE)
    net = mod['Network'].return_value
    net.tick.return_value.update(state='fallback', ping_ms=None)
    req.side_effect = TimeoutError
    clock.return_value += 6
    service.cycle()
    assert service.report['state'] == 'fallback'
    net.tick.assert_called_with(admit=False)
    net.close.assert_not_called()
    clock.return_value += 40
    service.cycle()
    net.close.assert_called_once()
    assert service.net is None
    req.side_effect = None
    net.tick.return_value.update(state='ready', ping_ms=37)
    service.cycle()
    assert service.report['state'] == 'ready' and mod['Network'].call_count == 2


def test_peer_changes_are_reconciled_without_restarting_exit(agent, monkeypatch):
    service, mod, req = simulation(agent, monkeypatch, EXIT)
    net = mod['Network'].return_value
    cfg = {**EXIT, 'peers': []}
    req.return_value = {'config': cfg}
    service.cycle()
    net.reconfigure.assert_called_once_with(cfg)
    net.close.assert_not_called()
    req.return_value = {'config': {**cfg, 'port': 51987}}
    service.cycle()
    net.close.assert_called_once()
    assert mod['Network'].call_count == 2


def test_shell_and_isolated_service_entrypoints():
    script = (SCRIPTS / 'install-youtube.sh').read_text()
    core = (SCRIPTS / 'install-core.sh').read_text()
    for flag in ('--youtube-source', '--youtube-exit', '--adguard-source', '--adguard-exit'):
        assert flag in core
    assert 'systemctl enable --now "$service"' in script and 'Type=notify' in script
    assert 'systemctl restart ocserv' not in script and 'systemctl restart x-ui' not in script
    assert 'sysctl -w' not in script and 'wg-quick' not in script
    assert 'systemctl disable --now' in script and 'trap restore EXIT' in script
    assert 'ExecStopPost=' in script and 'WatchdogSec=65' in script
    assert 'ProtectSystem=strict' in script and 'UMask=0077' in script
    assert 'conntrack' in script and '--no-upgrade' in script
    subprocess.run(['bash','-n',str(SCRIPTS/'install-youtube.sh')],check=True)


def sandbox_install(tmp_path):
    """Run actual shell staging, role dispatch and rollback against an isolated tree."""
    target = tmp_path / 'lib'
    state = tmp_path / 'cfg'
    unit = tmp_path / 'unit'
    tools = tmp_path / 'tools'
    tools.mkdir()
    run = tmp_path / 'run'
    run.mkdir()

    def tool(name, body):
        file = tools / name
        file.write_text('#!/bin/bash\nset -eu\n' + body)
        file.chmod(0o755)
    tool('dpkg-query', 'echo "install ok installed"\n')
    tool('systemctl', """echo "$*" >> "$SANDBOX/commands"
if [[ "$1" == enable && "${2:-}" == --now && "$FAIL" == 1 ]]; then
  touch "$SANDBOX/cfg/traffic-b.json"
  exit 1
fi
""")
    tool('python3', """if [[ "$3" == stage ]]; then
  echo 'candidate-config' > "$6/agent.json"
  echo 'candidate-private' > "$6/private"
fi
""")
    source = (SCRIPTS / 'install-youtube.sh').read_text()
    for old, new in [
        ('[[ $EUID -eq 0 && -d /run/systemd/system ]]', 'true'),
        ('/usr/local/lib/userrtm-youtube', str(target)), ('/etc/userrtm-youtube', str(state)),
        ('/etc/systemd/system/$service', str(unit)), ('/etc/ocserv/', str(tmp_path / 'vpn') + '/'),
        ('/etc/userrtm-tunnel/', str(tmp_path / 'gate') + '/'),
        ('/run/', str(run) + '/'), ('/dev/tty', '/dev/null'),
        ('export PATH=', 'export PATH=' + str(tools) + ':'),
        ('/usr/bin/python3', str(tools / 'python3')),
    ]:
        source = source.replace(old, new)
    wrapper = tmp_path / 'install-youtube.sh'
    wrapper.write_text(source)
    for name in ('youtube-agent.py', 'yt_network.py', 'yt_exit.py', 'tiran-dns.py'):
        (tmp_path / name).write_text('candidate-code')

    def attempt(fail=False, remove=False, legacy=False):
        role = '--youtube-exit' if legacy else '--adguard-exit'
        args = ['--remove'] if remove else [role, EXAMPLE, '--reenroll']
        return subprocess.run(['bash', str(wrapper), *args], env=dict(os.environ, SANDBOX=str(tmp_path),
                              FAIL='1' if fail else '0'), text=True, capture_output=True)
    return attempt, target, state, unit


def test_setup_rollback_restores_service_and_config(tmp_path):
    attempt, target, state, unit = sandbox_install(tmp_path)
    assert attempt(fail=True).returncode == 1
    assert not unit.exists() and not target.exists() and not state.exists()
    assert attempt(legacy=True).returncode == 0
    assert attempt().returncode == 0
    assert (target / 'tiran-dns.py').read_text() == 'candidate-code'
    assert 'candidate-config' in (state / 'agent.json').read_text()
    assert 'Type=notify' in unit.read_text()
    unit.write_text('old-unit')
    (target / 'youtube-agent.py').write_text('old-code')
    (state / 'agent.json').write_text('old-secret')
    (state / 'private').write_text('old-private')
    (state / 'traffic-a.json').write_text('old-usage')
    assert attempt(fail=True).returncode == 1
    assert unit.read_text() == 'old-unit'
    assert (target / 'youtube-agent.py').read_text() == 'old-code'
    assert (state / 'agent.json').read_text() == 'old-secret'
    assert (state / 'private').read_text() == 'old-private'
    assert (state / 'traffic-a.json').read_text() == 'old-usage'
    assert (tmp_path / 'commands').read_text().endswith('start userrtm-youtube.service\n')
    assert attempt(remove=True).returncode == 0
    assert not target.exists() and not unit.exists() and not state.exists()


def test_pairing_waits_for_systemd_commit(agent, tmp_path):
    agent.INSTALLING = tmp_path / 'stage'
    agent.INSTALLING.touch()
    cfg = dict(role='source', enabled=False, exit_id=EXIT_ID)
    agent.request = Mock(return_value={'config':cfg})
    service = agent.Service(identity(), {'cleanup':Mock()})
    service.cycle()
    service.cycle()
    agent.INSTALLING.unlink()
    service.cycle()
    assert [c.args[-1]['state'] for c in agent.request.call_args_list] == ['waiting','waiting','off']


def test_final_counter_sample_and_non_disruptive_member_update(agent, monkeypatch):
    service, mod, req = simulation(agent, monkeypatch, SOURCE)
    mod['counters'] = Mock(return_value=(129, 25))
    req.return_value = {'config':{**SOURCE, 'users':['demo','second']}}
    service.cycle()
    net = mod['Network'].return_value
    net.reconfigure.assert_called_once()
    net.close.assert_not_called()
    req.return_value = {'config':dict(role='source',enabled=False,exit_id=EXIT_ID)}
    service.cycle()
    assert service.report['day_bytes'] == 154
    mod['counters'].assert_called_once()
    net.close.assert_called_once()


def test_dns_meter_does_not_inherit_web_traffic(agent, monkeypatch):
    legacy = agent.ROOT / f'traffic-{EXIT_ID}.json'
    agent.Meter(legacy).sample(1048576, 500)
    before = legacy.read_bytes()
    service, _, _ = simulation(agent, monkeypatch, SOURCE)
    assert service.report['day_bytes'] == 133
    assert legacy.read_bytes() == before
