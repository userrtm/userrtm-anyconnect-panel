"""Offline safeguards. Systemd and live TLS continuity are tested in the disposable transition VM."""
import hashlib
import io
import runpy
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest


@pytest.fixture
def hub():
    helper = Path(__file__).resolve().parents[1] / 'helper/ocserv-panel-helper'
    h = runpy.run_path(str(helper))['ios_relay'].__globals__
    h['run'] = Mock(side_effect=AssertionError('unexpected process'))
    return h


@pytest.mark.parametrize('bad', [
    {}, {'action': 'status', 'node': 'other'}, {'action': 'restart'},
    {'action': 'install', 'url': 'https://other.invalid'},
    {'action': 'rollback', 'path': '/tmp/other'}, {'action': []},
])
def test_reject_any_extra_fields(hub, bad):
    with pytest.raises(ValueError):
        hub['locked_action']({'op': 'ios_relay', **bad})


def test_hub_only(hub):
    relay = dict(build='mobile-relay', version='1.6.1', digest='a'*64)
    old = dict(relay, build='mobile-recovery')
    assert hub['checked_engine'](relay, local=True) == relay
    assert hub['checked_engine'](relay) is None
    assert not hub['eligible_engine'](relay, old)
    assert not hub['eligible_engine'](old, relay)
    assert hub['node_video_profile'](relay, old, 'ubuntu24') is None
    hub['host_platform'] = lambda: dict(os='ubuntu', arch='amd64', release='22.04')
    hub['_relay_download'] = Mock(side_effect=AssertionError)
    assert not hub['ios_relay'](dict(op='ios_relay', action='status'))['eligible']
    with pytest.raises(ValueError):
        hub['ios_relay'](dict(op='ios_relay', action='install'))


def test_reject_stale_action(hub):
    hub['_relay_check'] = lambda: (('100', 'instance'), False)
    with pytest.raises(ValueError):
        hub['ios_relay'](dict(op='ios_relay', action='rollback'))


@pytest.mark.parametrize('fault', ['', 'tag', 'host', 'digest', 'missing', 'size', 'variant', 'draft', 'os'])
@pytest.mark.parametrize('os_version', ['24.04', '26.04'])
def test_release_is_pinned(hub, fault, os_version):
    hub['host_platform'] = lambda: dict(os='ubuntu', release=os_version, arch='amd64')
    revision = 'e'*40
    version = '1.8.103'
    repo = 'example/test'
    name = f'ios-relay-ubuntu{os_version[:2]}-amd64-{revision}'
    url = f'https://github.com/{repo}/releases/download/v{version}/{name}'
    data = b'\x7fELF\x02\x01' + bytes(12) + b'\x3e\x00DTLS timer fired' + hub['_RELAY_MARK']
    data += b''.join(list(hub['_ENGINE_MARKERS'].values())[:-1])
    if fault == 'variant':
        data += hub['_ENGINE_MARKERS']['mobile-adaptive']
    sha = 'sha256:' + hashlib.sha256(data).hexdigest()
    asset = dict(state='uploaded', name=name, browser_download_url=url, size=len(data), digest=sha)
    release = dict(tag_name='v'+version, target_commitish=revision, prerelease=False, draft=False, assets=[asset])
    if fault == 'tag':
        release.update(tag_name='v1.8.81')
    if fault == 'host':
        asset.update(browser_download_url='https://other.invalid/'+name)
    if fault == 'digest':
        asset.update(digest='sha256:'+'1'*64)
    if fault == 'missing':
        asset.update(digest=None)
    if fault == 'size':
        asset.update(size=len(data)-1)
    if fault == 'draft':
        release.update(draft=True)
    if fault == 'os':
        asset.update(name=name.replace(os_version[:2], '22'))
    api = dict(REPO=repo, update_candidate=lambda: (version, revision), api_json=lambda _: release)
    hub['runpy'] = SimpleNamespace(run_path=lambda _: api)
    opener = Mock()
    opener.open.return_value = io.BytesIO(data)
    hub['urllib'] = SimpleNamespace(request=SimpleNamespace(ProxyHandler=Mock(), build_opener=lambda *a: opener))
    if fault:
        with pytest.raises(ValueError):
            hub['_relay_download']()
    else:
        assert hub['_relay_download']() == data
        opener.open.assert_called_once_with(url, timeout=15)


@pytest.mark.parametrize('failure', ['backup', 'busy', 'bind', 'persist', 'verify', None])
def test_restore_without_a_restart(hub, tmp_path, failure):
    identity = ('317', 'stable')
    events = []
    state = dict(bound=False, config=False)
    old, new = hub['_RELAY_BASE'], hub['_RELAY_NEW']
    view = SimpleNamespace(samefile=lambda worker: (worker == new) == state['bound'])

    class Proc:
        def __truediv__(self, value):
            return self if value == identity[0] else view

    def backup(worker):
        assert worker == old
        events.append('backup')
        if failure == 'backup':
            raise ValueError
        return '1234567890123456789'

    def check():
        if failure == 'busy':
            return ('318', 'other'), False
        if failure == 'verify' and state['config']:
            raise ValueError
        assert state['config'] == state['bound']
        return identity, state['bound']

    def command(args, **kw):
        assert args[0] == '/usr/bin/systemctl'
        if args[1] == 'bind':
            assert args[2:4] == ['--read-only', 'ocserv.service']
            assert args[4] in (str(old), str(new)) and args[5:] == ['/usr/sbin/ocserv-worker']
            events.append('bind')
            if failure == 'bind':
                return SimpleNamespace(returncode=1)
            state['bound'] = args[4] == str(new)
        else:
            assert args[1:] == ['daemon-reload']
            events.append('reload')
            if failure == 'persist' and state['config']:
                return SimpleNamespace(returncode=1)
        return SimpleNamespace(returncode=0)

    def write(path, data, mode):
        if path == tmp_path / 'ios-relay/current':
            return
        assert path == hub['_RELAY_DROP'] and mode == 0o644
        state['config'] = data == hub['_relay_config'](new)

    hub.update(_relay_backup=backup, _relay_check=check, _RELAY_HISTORY=tmp_path, run=command,
               os=SimpleNamespace(statvfs=lambda _: SimpleNamespace(f_flag=1), ST_RDONLY=1),
               _engine_service=lambda: identity, Path=lambda _: Proc(), write_config_file=write,
               _relay_record=lambda _: hub['_relay_config'](new if state['config'] else old))
    if failure:
        with pytest.raises((ValueError, RuntimeError)):
            hub['_relay_switch'](identity, False)
        assert not state['config'] and not state['bound']
        if failure in ('backup', 'busy'):
            assert events == ['backup']
    else:
        assert hub['_relay_switch'](identity, False) == '1234567890123456789'
        assert state['config'] and state['bound']
        assert events == ['backup', 'bind', 'reload']


def test_status_never_launches_an_installer(hub):
    expected = dict(active=False, eligible=False)
    hub['ios_relay'] = Mock(return_value=expected)
    assert hub['locked_action'](dict(op='ios_relay', action='status')) == expected
    hub['run'].assert_not_called()


@pytest.mark.parametrize('undo', [False, True])
@pytest.mark.parametrize('failure', [None, 'stale', 'launch', 'result', 'backup', 'restart', 'inactive'])
def test_sandbox_dispatch(hub, undo, failure):
    import json
    op = 'rollback' if undo else 'install'
    backup = '1234567890123456789'
    identity = ('317', 'stable')
    hub['_relay_prepare_locks'] = Mock()
    hub['_relay_check'] = Mock(side_effect=[
        (identity, not undo if failure == 'stale' else undo),
        (('318', 'other') if failure == 'restart' else identity, not undo)])
    hub['ios_relay'] = Mock(return_value=dict(active=not undo, eligible=failure != 'inactive',
        backup='' if undo else backup, message='verified'))
    output = dict(active=undo if failure == 'result' else not undo,
                  backup='../unsafe' if failure == 'backup' else backup)
    hub['run'] = Mock(return_value=SimpleNamespace(returncode=int(failure == 'launch'), stdout=json.dumps(output)))
    req = dict(op='ios_relay', action=op)
    if failure:
        with pytest.raises(ValueError):
            hub['locked_action'](req)
    else:
        response = hub['locked_action'](req)
        assert response['active'] is (not undo) and response['backup'] == backup
        hub['ios_relay'].assert_called_once_with(dict(op='ios_relay', action='status'))
    if failure == 'stale':
        hub['run'].assert_not_called()
        hub['_relay_prepare_locks'].assert_not_called()
        return
    hub['_relay_prepare_locks'].assert_called_once_with()
    hub['run'].assert_called_once()
    cmd, = hub['run'].call_args.args
    assert cmd[:5] == ['/usr/bin/systemd-run', '--quiet', '--wait', '--collect', '--pipe']
    assert cmd[-5:] == ['/usr/bin/python3', '-I', '/usr/local/sbin/ocserv-panel-helper', '--ios-relay', op]
    assert {'ProtectSystem=strict', 'ProtectHome=yes', 'NoNewPrivileges=yes'} <= set(cmd)
    writable, = [field for field in cmd if field.startswith('ReadWritePaths=')]
    assert set(writable.partition('=')[2].split()) == {
        '/opt/userrtm-ocserv', '/var/lib/userrtm-ocserv-transition', '/etc/systemd/system/ocserv.service.d',
        '/run/userrtm-hub.lock', '/run/ocserv-panel-update.lock'}
    assert hub['run'].call_args.kwargs['input_text'] == ''


def test_relay_locks_refuse_symlinks(hub, tmp_path):
    target = tmp_path / 'other'
    target.write_text('unchanged')
    link = tmp_path / 'hub.lock'
    link.symlink_to(target)
    hub.update(_RELAY_HUB_LOCK=link, CONFIG_LOCK=tmp_path / 'update.lock')
    with pytest.raises(OSError):
        hub['_relay_prepare_locks']()
    assert target.read_text() == 'unchanged' and not hub['CONFIG_LOCK'].exists()
