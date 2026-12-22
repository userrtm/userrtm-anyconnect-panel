"""Legacy diagnostics and explicit removal, with no root or production endpoints."""
import json
from pathlib import Path
import runpy
from unittest.mock import Mock

import pytest

ROOT = Path(__file__).parents[1]


@pytest.fixture
def mod(tmp_path, monkeypatch):
    m = runpy.run_path(str(ROOT/'scripts/tiran-dns.py'))['main'].__globals__
    for name in ('BASE', 'CONF', 'PRIVATE', 'FILES', 'UNIT', 'STATUS', 'SOURCE'):
        m[name] = tmp_path / m[name].name
    m['FILES'] = tmp_path / 'files'
    m['BASE'].mkdir()
    (m['BASE']/'.managed').touch()
    m['write'](m['SOURCE'], b'{"smart": false}')
    m.update(active=Mock(return_value=True), dns_check=Mock(return_value=True))
    monkeypatch.setattr(m['subprocess'], 'run', Mock())
    return m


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


@pytest.mark.parametrize('arguments', [
    ['install'], ['install', 'test'], ['panel'], ['panel', 'test'], ['remove', 'test'], [],
])
def test_retired_actions_cannot_fetch_write_or_change_services(mod, tmp_path, monkeypatch, arguments):
    mod.update(run=Mock(), fetch=Mock(), status=Mock(), restore=Mock(), write=Mock(),
               private_json=Mock(), open=Mock())
    assert 'install' not in mod and 'enable_panel' not in mod
    monkeypatch.setattr(mod['sys'], 'argv', ['tiran-dns.py', *arguments])
    before = set(tmp_path.rglob('*'))
    with pytest.raises(SystemExit) as exc:
        mod['main']()
    assert exc.value.code == 2
    assert set(tmp_path.rglob('*')) == before
    for name in ('run', 'fetch', 'status', 'restore', 'write', 'private_json', 'open'):
        mod[name].assert_not_called()
    mod['subprocess'].run.assert_not_called()


@pytest.mark.parametrize('role', ['exit', 'source'])
@pytest.mark.parametrize('case', ['original', 'persistent', 'later-upgrade', 'invalid-hash', 'custom-unit'])
def test_explicit_removal_validates_legacy_binding_and_preserves_filters(mod, tmp_path, role, case):
    mod.update(STATE_ROOT=tmp_path/'state', run=Mock())
    target = mod['BASE']/mod['MODULE'][role]
    original = (ROOT/'scripts'/target.name).read_bytes()
    target.write_bytes(b'newer' if case == 'later-upgrade' else original)
    before = target.read_bytes()
    mod['PRIVATE'].mkdir()
    mod['FILES'].mkdir()
    mod['write'](mod['PRIVATE']/'original', b'changed' if case == 'invalid-hash' else original)
    mod['write'](mod['PRIVATE']/'pilot.json', b'{}')
    filters = mod['STATE_ROOT']/mod['STATE_NAME']/'data'/'filters'/'1.txt'
    filters.parent.mkdir(parents=True)
    filters.write_bytes(b'custom filters')
    if role == 'exit':
        service = mod['persistent_unit']() if case == 'persistent' else mod['unit']()
        mod['UNIT'].write_text('custom' if case == 'custom-unit' else service)
    if case == 'invalid-hash' or role == 'exit' and case == 'custom-unit':
        with pytest.raises(RuntimeError):
            mod['restore'](role)
        mod['run'].assert_not_called()
        assert (mod['PRIVATE']/'pilot.json').exists()
    else:
        mod['restore'](role)
        assert all(not mod[key].exists() for key in ('UNIT', 'PRIVATE', 'FILES'))
        calls = [call.args for call in mod['run'].call_args_list]
        assert ('systemctl','stop',mod['AGENT']) in calls
        assert all('clean' not in args and 'enable' not in args and 'ocserv' not in args for args in calls)
    assert filters.read_bytes() == b'custom filters'
    assert target.read_bytes() == before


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


@pytest.mark.parametrize('value', ['short','x'*73, 'x'*15+'\0', 'x'*14+' ', 'é'*37])
def test_invalid_password(mod, value):
    with pytest.raises(RuntimeError):
        mod['password_hash'](value)
