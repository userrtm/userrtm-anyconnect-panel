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
    allowed = '0.0.0.0/0' if role == 'source' else '10.244.231.2/32'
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
    target.write_bytes(b'original')
    mod['ORIGINAL'][role] = mod['digest'](b'original')
    candidate = (ROOT/'scripts'/target.name).read_bytes()
    mod.update(binary=lambda: b'binary', seed=lambda: b'seed', settings=lambda ip: {},
               fetch=lambda *args: b'bad' if result == 'invalid-hash' else candidate, status=Mock())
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
    assert target.read_bytes() == (b'newer' if result == 'later-upgrade' else b'original')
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
