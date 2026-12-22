"""Offline installer, ACL, staging and rollback tests. No root or production endpoints."""
import base64
import json
from pathlib import Path
import runpy
from unittest.mock import Mock

import pytest

ROOT = Path(__file__).parents[1]


@pytest.fixture
def mod(tmp_path, monkeypatch):
    m = runpy.run_path(str(ROOT/'scripts/tiran-dns.py'))['install'].__globals__
    for name in ('BASE', 'CONF', 'PRIVATE', 'FILES', 'UNIT', 'STATUS', 'SOURCE'):
        m[name] = tmp_path / m[name].name
    m['FILES'] = tmp_path / 'files'
    m['BASE'].mkdir()
    (m['BASE']/'.managed').touch()
    m['write'](m['SOURCE'], b'{"smart": false}')
    m.update(active=Mock(return_value=True), dns_check=Mock(return_value=True))
    monkeypatch.setattr(m['signal'], 'signal', Mock())
    monkeypatch.setattr(m['subprocess'], 'run', Mock())
    return m


def ident(role):
    return {'role': role, 'exit_id': 'a'*24, 'public_key': base64.b64encode(b'x'*32).decode()}


def fake_wg(m, role):
    peer = base64.b64encode(b'y'*32).decode()
    allowed = '10.244.231.1/32' if role == 'source' else '10.244.231.2/32'
    def run(*args, **kwargs):
        if args[0] == 'wg':
            assert args[2] == m['WG'][role]
            return ident(role)['public_key'] if args[-1] == 'public-key' else peer+'\t'+allowed
        if args[0] == 'ss':
            return ''
        assert args[0] == 'systemctl' and all(a not in ('ocserv', 'ocserv.service') for a in args)
    m['run'] = Mock(side_effect=run)
    return peer


def test_only_tunnel_and_loopback(mod):
    cfg = mod['settings']('10.244.231.2')
    assert cfg['http']['address'].startswith('127.0.0.1:')
    assert cfg['users'][0]['password'].startswith('$2b$')
    assert cfg['dns']['allowed_clients'] == ['10.244.231.2', '10.244.231.1']
    assert cfg['dns']['bind_hosts'] == ['10.244.231.1']
    assert cfg['dns']['port'] == 30553
    assert cfg['dns']['upstream_dns'] == ['https://dns.adguard-dns.com/dns-query']
    assert not cfg['querylog']['enabled'] and not cfg['statistics']['enabled']
    assert 'DynamicUser=yes' in mod['unit']() and 'CapabilityBoundingSet=\n' in mod['unit']()
    assert '0.0.0.0' not in mod['unit']()
    for role, name in mod['MODULE'].items():
        assert mod['digest']((ROOT/'scripts'/name).read_bytes()) == mod['ENGINES'][role]


def test_wrong_agh_digest_rejected_before_unpack(mod):
    mod['fetch'] = Mock(return_value=b'not a release')
    with pytest.raises(RuntimeError, match='SHA-256'):
        mod['binary']()


@pytest.mark.parametrize('role', ('source', 'exit'))
def test_pair(mod, role):
    peer = fake_wg(mod, role)
    info = mod['pilot'](ident(role), 'test')
    assert info == {'peer_key': peer, 'exit_id': 'a'*24, **({'ip': '10.244.231.2'} if role == 'exit'
                                                          else {'user': 'test'})}
    if role == 'source':
        mod['dns_check'].assert_called_once_with('10.244.231.1', 30553, 'uyt-source')


@pytest.mark.parametrize('case', ('no-dns', 'smart', 'all', 'two', 'changed', 'busy'))
def test_preflight_preserves_running_settings(mod, case):
    role = 'exit' if case == 'busy' else 'source'
    fake_wg(mod, role)
    if case == 'no-dns':
        mod['dns_check'].return_value = False
    if case == 'smart':
        mod['write'](mod['SOURCE'], b'{"smart":true}')
    if case == 'two':
        mod['run'].side_effect = [ident(role)['public_key'], 'one\ntwo']
    if case == 'busy':
        mod['run'].side_effect = [ident(role)['public_key'], ident(role)['public_key']+' 10.244.231.2/32', 'busy']
    original = mod['BASE']/mod['MODULE'][role]
    original.write_bytes(b'custom')
    mod['fetch'] = Mock()
    with pytest.raises(RuntimeError):
        mod['install'](ident(role), '*' if case == 'all' else 'test')
    assert original.read_bytes() == b'custom' and not mod['PRIVATE'].exists()
    assert all(c.args[0] != 'systemctl' for c in mod['run'].call_args_list)
    mod['fetch'].assert_not_called()


@pytest.mark.parametrize('role', ('exit', 'source'))
@pytest.mark.parametrize('result', ('probe-failure', 'success', 'later-upgrade', 'invalid-hash'))
def test_rollback_and_removal(mod, role, result):
    fake_wg(mod, role)
    target = mod['BASE']/mod['MODULE'][role]
    candidate = (ROOT/'scripts'/target.name).read_bytes()
    before = b'changed' if result == 'invalid-hash' else candidate
    target.write_bytes(before)
    mod.update(binary=lambda: b'binary', seed=lambda: b'seed', settings=lambda ip: {},
               fetch=Mock(side_effect=AssertionError('no network module download')), status=Mock())
    if result == 'probe-failure':
        mod['status'].side_effect = RuntimeError('probe failed')
    if result in ('success', 'later-upgrade'):
        mod['install'](ident(role), 'test')
        assert target.read_bytes() == candidate
        assert mod['UNIT'].exists() == (role == 'exit')
        assert (mod['PRIVATE']/'pilot.json').stat().st_mode & 0o777 == 0o600
        if result == 'later-upgrade':
            target.write_bytes(b'newer')
        mod['restore'](role)
    else:
        with pytest.raises(RuntimeError, match='probe failed|SHA-256'):
            mod['install'](ident(role), 'test')
    assert target.read_bytes() == (b'newer' if result == 'later-upgrade' else before)
    assert not any(mod[name].exists() for name in ('PRIVATE', 'FILES', 'UNIT'))
    system = [c.args for c in mod['run'].call_args_list if c.args[0] == 'systemctl']
    if result == 'invalid-hash':
        assert not system
    else:
        assert system[-1] == ('systemctl', 'start', mod['AGENT'])


def test_status_matches_current_owner_and_reports_client_packets(mod, capsys):
    mod['write'](mod['SOURCE'], b'{"owner":"one","count":2,"ip":"10.244.231.2","pilot":true}')
    data = {'owner':'old', 'port':30682, 'active':True, 'sessions':2}
    mod['write'](mod['STATUS'], json.dumps(data).encode())
    with pytest.raises(RuntimeError):
        mod['status']('source')
    mod['dns_check'].assert_not_called()
    mod['write'](mod['STATUS'], json.dumps(dict(data, owner='one')).encode())
    mod['run'] = Mock(return_value='{"nftables":[{"counter":{"packets":123}}]}')
    mod['status']('source')
    assert 'DNS paketi 123' in capsys.readouterr().out


def test_original_unit_stays_compatible():
    m = runpy.run_path(str(ROOT/'scripts/tiran-dns.py'))
    assert m['digest'](m['unit']().encode()) == '9f8fe68e8ec16043b0f8222f40eb3208367c3b86b72623f75157d692520b895b'
    persistent = m['persistent_unit']()
    assert 'StateDirectoryMode=0700' in persistent and 'StateDirectory=userrtm-tiran-agh' in persistent
    assert 'test -e AdGuardHome.yaml ||' in persistent
    assert 'test -e data/filters/1.txt ||' in persistent
    assert persistent.count('--web-addr 127.0.0.1:37777') == 2
    assert '0.0.0.0' not in persistent


@pytest.fixture
def installed(mod, tmp_path):
    mod.update(STATE_ROOT=tmp_path/'state', run=Mock(), status=Mock(), login_required=Mock(return_value=True),
               prompt_hash=Mock(return_value='hashed'))
    mod['PRIVATE'].mkdir()
    mod['FILES'].mkdir()
    cfg = mod['settings']('10.244.231.2')
    mod['OLD_CONTROL'] = mod['digest'](b'old control')
    mod['write'](mod['PRIVATE']/'initial.yaml', json.dumps(cfg).encode())
    mod['write'](mod['PRIVATE']/'pilot.json', json.dumps(dict(ip='10.244.231.2', exit_id='a'*24)).encode())
    mod['write'](mod['FILES']/'control', b'old control')
    mod['write'](mod['UNIT'], mod['unit']().encode())
    return mod


def test_access_is_opt_in_and_repeat_safe(installed):
    m = installed
    before = m['private_json'](m['PRIVATE']/'initial.yaml')
    m['enable_panel'](ident('exit'))
    cfg = m['private_json'](m['PRIVATE']/'panel.json')
    assert cfg == dict(before, users=[{'name':'local', 'password':'hashed'}])
    assert m['UNIT'].read_text() == m['persistent_unit']()
    assert m['private_json'](m['PRIVATE']/'initial.yaml') == before
    assert [c.args for c in m['run'].call_args_list] == [
        ('systemctl','daemon-reload'), ('systemctl','restart',m['UNIT'].name)]
    m['run'].reset_mock()
    m['enable_panel'](ident('exit'))
    m['run'].assert_not_called()
    m['prompt_hash'].assert_called_once()


@pytest.mark.parametrize('bad', ['source', 'state', 'unit', 'admin', 'offline', 'credential'])
def test_guard_before_password_or_service_change(installed, bad):
    m = installed
    if bad == 'state':
        (m['STATE_ROOT']/'private'/m['STATE_NAME']).mkdir(parents=True)
    if bad == 'unit':
        m['UNIT'].write_text('custom')
    if bad == 'admin':
        cfg = m['private_json'](m['PRIVATE']/'initial.yaml')
        cfg['http']['address'] = '0.0.0.0:37777'
        m['write'](m['PRIVATE']/'initial.yaml', json.dumps(cfg).encode())
    if bad == 'offline':
        m['active'].return_value = False
    if bad == 'credential':
        (m['PRIVATE']/'panel.json').write_text('existing')
    with pytest.raises(RuntimeError):
        m['enable_panel'](ident('source' if bad == 'source' else 'exit'))
    m['prompt_hash'].assert_not_called()
    m['run'].assert_not_called()
    assert (m['FILES']/'control').read_bytes() == b'old control'


@pytest.mark.parametrize('bad', ['auth', 'dns'])
def test_downgrade_on_panel_failure(installed, bad):
    m = installed
    m['login_required'].return_value = bad != 'auth'
    if bad == 'dns':
        m['status'].side_effect = [None, RuntimeError('DNS')]
    with pytest.raises(RuntimeError):
        m['enable_panel'](ident('exit'))
    assert not (m['PRIVATE']/'panel.json').exists()
    assert m['UNIT'].read_text() == m['unit']()
    assert (m['FILES']/'control').read_bytes() == b'old control'
    m['run'].assert_called_with('systemctl','start',m['UNIT'].name)


@pytest.mark.parametrize('value', ['short','x'*73, 'x'*15+'\0', 'x'*14+' ', 'é'*37])
def test_invalid_password(mod, value):
    with pytest.raises(RuntimeError):
        mod['password_hash'](value)


def test_password_prompts_no_echo(mod, monkeypatch):
    test = Mock(side_effect=['first','other',mod['getpass'].GetPassWarning()])
    monkeypatch.setattr(mod['getpass'], 'getpass', test)
    with pytest.raises(RuntimeError, match='eşleşmedi'):
        mod['prompt_hash']()
    with pytest.raises(RuntimeError, match='SSH terminali'):
        mod['prompt_hash']()
