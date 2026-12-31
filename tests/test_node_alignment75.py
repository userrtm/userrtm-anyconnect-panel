"""One-node, one-shot opt-in updates. No network or real systemd commands."""
import fcntl
import hashlib
import io
import time
from unittest.mock import Mock

import pytest

from test_tunnel_policy import call, hub, customer, installed
from test_node_access74 import enroll
from test_engine_comparison75 import BASE, OTHER, report
from test_engine_agent75 import load_module


def fixture(h):
    node = enroll(h, 'test')
    report(h, node, OTHER)
    h.running_ocserv_engine = Mock(return_value=BASE)
    return node


def heartbeat(h, node, engine=OTHER, status=None):
    before = h.load_nodes()['nodes'][node['id']]
    return call(h, 'sync_node', key=node['key'], revision=before['revision'],
                checks={'admission': True, 'engine': engine}, version='1.8.100', vpn_ready=True,
                certificate_expires=int(time.time()) + 5000, engine_status=status)


def test_one_node_alignment_requires_fresh_runtime_evidence(hub):
    h = hub
    node = fixture(h)
    other = enroll(h, 'other')
    report(h, other, OTHER)
    key = node['id']
    data = call(h, 'nodes')['nodes']
    assert all(row['engine_sync'] == {'phase': '', 'available': True} for row in data)
    assert call(h, 'node_align_engine', id=key, _local_engine=OTHER)['phase'] == 'queued'
    assert 'engine_job' not in heartbeat(h, other)
    with pytest.raises(ValueError, match='busy'):
        call(h, 'node_align_engine', id=key)
    with pytest.raises(ValueError, match='busy'):
        call(h, 'queue_node_update', id=key, version='1.8.100')
    job = heartbeat(h, node)['engine_job']
    assert set(job) == {'id', 'build', 'deadline'} and job['build'] == BASE['build']
    assert not heartbeat(h, node).get('engine_job')
    def phase():
        return next(n['engine_sync'] for n in call(h, 'nodes')['nodes'] if n['id'] == key)['phase']
    assert phase() == 'running'
    heartbeat(h, node, status={'id': 'old', 'phase': 'installed'})
    assert phase() == 'running'
    ack = {'id': job['id'], 'phase': 'installed'}
    heartbeat(h, node, status=ack)
    assert phase() == 'running'
    heartbeat(h, node, BASE, ack)
    assert phase() == 'installed'
    assert not any(n['engine_sync']['available'] for n in call(h, 'nodes')['nodes'] if n['id'] == key)
    with pytest.raises(ValueError):
        call(h, 'node_align_engine', id=key)


@pytest.mark.parametrize('bad', ['stale', 'downgrade', 'old-agent', 'unknown', 'pending', 'no-admission', 'untrusted-main'])
def test_unavailable_never_queued(hub, bad):
    h = hub
    item = fixture(h)
    data = h.load_nodes()
    node = data['nodes'][item['id']]
    if bad == 'stale':
        node['last_seen'] -= 75
    if bad == 'old-agent':
        node['version'] = '1.8.74'
    if bad == 'downgrade':
        node['checks']['engine'] = dict(OTHER, version='1.7.0')
    if bad == 'unknown':
        node['checks'].pop('engine', None)
    if bad == 'pending':
        node['change'] = {'action': 'address', 'host': 'west.example.test', 'expires_at': int(time.time()) + 100}
    if bad == 'no-admission':
        node['admission'] = False
    if bad == 'untrusted-main':
        h.running_ocserv_engine.return_value = None
    h.save_nodes(data)
    with pytest.raises(ValueError):
        call(h, 'node_align_engine', id=item['id'], _local_engine=BASE)
    assert not heartbeat(h, item).get('engine_job')


@pytest.mark.parametrize('phase', ['busy', 'expired', 'failed', 'rolled_back', 'launch', 'download', 'release', 'stage', 'platform', 'verify'])
def test_failed_job_not_silently_retried(hub, phase):
    h = hub
    node = fixture(h)
    call(h, 'node_align_engine', id=node['id'])
    job = heartbeat(h, node)['engine_job']
    heartbeat(h, node, status={'id': job['id'], 'phase': phase})
    assert not heartbeat(h, node).get('engine_job')
    assert call(h, 'nodes')['nodes'][0]['engine_sync']['phase'] == phase


@pytest.fixture
def agent(tmp_path):
    a = load_module('align_agent', 'scripts/node-agent.py')
    a.CONFIG = tmp_path / 'node.json'
    a.SNAPSHOT = tmp_path / 'snapshot.json'
    a.ENGINE_LOCK = tmp_path / 'install.lock'
    a.NODE_VERSION = tmp_path / 'VERSION'
    a.NODE_VERSION.write_text('1.8.100')
    a.command = Mock()
    a.has_admission_hooks = lambda: True
    return a


def test_gate_rejects_new_logins_only_while_exclusively_locked(agent):
    a = agent
    a._request_admission = Mock(return_value=True)
    with (a.SNAPSHOT.parent / 'engine-admission.lock').open('a') as gate:
        fcntl.flock(gate, fcntl.LOCK_EX)
        assert not a.request_admission({'event': 'connect'})
        a._request_admission.assert_not_called()
        assert a.request_admission({'event': 'disconnect'})
    assert a.request_admission({'event': 'connect'})


def test_cannot_send_arbitrary_commands_or_replay(agent):
    a = agent
    a.engine_platform = lambda: 'ubuntu24'
    job = {'id': 'a'*24, 'build': BASE['build'], 'deadline': int(time.time()) + 120}
    for change in ({'id': 'bad'}, {'url': 'https://example.test'}, {'build': '--help'}, {'build': []},
                   {'deadline': 4}, {'deadline': True}):
        a.accept_engine(dict(job, **change), {'admission': True})
    a.accept_engine(job, {})
    a.command.assert_not_called()
    for _ in range(2):
        a.accept_engine(job, {'admission': True})
    a.command.assert_called_once()
    assert a.command.call_args.args[-4:] == ('align-engine', job['id'], BASE['build'], str(job['deadline']))
    a.prepare_and_align = Mock(return_value='busy')
    a.align_engine(job['id'], job['build'], job['deadline'])
    assert a.engine_state()['engine_status']['phase'] == 'busy'
    with pytest.raises(ValueError):
        a.align_engine(job['id'], job['build'], job['deadline'])
    a.prepare_and_align.assert_called_once()


@pytest.mark.parametrize('target', ['ubuntu26', 'unsupported'])
def test_unavailable_platform_never_launches_downloads_or_activates(agent, tmp_path, target):
    agent.engine_platform = lambda: target
    job = {'id': 'b'*24, 'build': BASE['build'], 'deadline': int(time.time()) + 120}
    agent.accept_engine(job, {'admission': True})
    assert agent.engine_state()['engine_status'] == {'id': job['id'], 'phase': 'platform'}
    agent.command.assert_not_called()
    agent.runpy = Mock()
    assert agent.prepare_and_align(job['build'], tmp_path, job['deadline']) == 'platform'
    agent.runpy.run_path.assert_not_called()
    fetch = Mock()
    with pytest.raises(ValueError):
        agent.download_engines({'api_json': fetch}, '1.8.100', 'a' * 40, tmp_path / 'dest', target)
    fetch.assert_not_called()


@pytest.mark.parametrize('change', ['digest', 'size', 'origin', 'sha', 'content', 'none'])
@pytest.mark.parametrize('target', ['ubuntu22', 'ubuntu24'])
def test_engine_selection_requires_pinned_release_and_digest(agent, tmp_path, change, target):
    revision = 'a' * 40
    name = f'ocserv-1.6.1-{target}-amd64-{revision}.tar.gz'
    data = b'fixture'
    url = f'https://github.com/x/y/releases/download/v1.8.100/{name}'
    metadata = dict(name=name, digest='sha256:' + hashlib.sha256(data).hexdigest(),
                    browser_download_url=url, size=len(data), state='uploaded')
    release = dict(tag_name='v1.8.100', target_commitish=revision, assets=[metadata], prerelease=False, draft=False)
    if change == 'digest':
        metadata.pop('digest')
    if change == 'size':
        metadata['size'] = 1000000000
    if change == 'origin':
        metadata['browser_download_url'] += '?x'
    if change == 'sha':
        release['target_commitish'] = 'main'
    if change == 'content':
        data = b'changed'
    opener = agent.build_opener = Mock()
    opener.return_value.open.return_value = io.BytesIO(data)
    dest = tmp_path / 'dest'
    def fetch():
        agent.download_engines({'REPO': 'x/y', 'api_json': lambda path: release}, '1.8.100', revision, dest, target)
    if change == 'none':
        fetch()
        assert dest.read_bytes() == data
    else:
        with pytest.raises(ValueError):
            fetch()
        assert not dest.exists()


def test_release_build_uses_bundled_libraries_on_clean_node():
    from pathlib import Path
    root = Path(__file__).resolve().parents[1]
    build = (root / 'scripts/prepare-ocserv-161.sh').read_text()
    assert 'meson setup build -Dlocal-talloc=true -Dlocal-protobuf=true' in build
    assert 'apt-get' not in (root / 'scripts/node-agent.py').read_text()


def wait_for_idle(h, node):
    call(h, 'node_align_engine', id=node['id'])
    first = heartbeat(h, node)['engine_job']
    heartbeat(h, node, status={'id': first['id'], 'phase': 'busy'})
    assert call(h, 'node_align_engine', id=node['id'], wait=True)['phase'] == 'waiting'
    sync = call(h, 'nodes')['nodes'][0]['engine_sync']
    assert sync['phase'] == 'waiting' and not sync['available'] and sync['ticket'] != first['id']
    return sync['ticket']


def idle_report(h, node, sessions=0, engine=OTHER):
    return call(h, 'sync_node', key=node['key'], revision=h.load_nodes()['nodes'][node['id']]['revision'],
                checks={'admission': True, 'engine': engine, 'engine_platform': 'ubuntu22'},
                version='1.8.100', vpn_ready=True, telemetry={'sessions': sessions},
                certificate_expires=int(time.time()) + 5000)


def test_one_dispatch_after_verified_zero(hub):
    h = hub
    node = fixture(h)
    with pytest.raises(ValueError):
        call(h, 'node_align_engine', id=node['id'], wait=True)
    ticket = wait_for_idle(h, node)
    for count in (1, 200, None, False, '0', -1):
        assert not idle_report(h, node, count).get('engine_job')
    job = idle_report(h, node)['engine_job']
    assert job['id'] == ticket and job['build'] == BASE['build']
    assert not idle_report(h, node).get('engine_job')
    with pytest.raises(ValueError):
        call(h, 'node_align_engine', id=node['id'], cancel=ticket)
    assert call(h, 'nodes')['nodes'][0]['engine_platform'] == 'ubuntu22'


@pytest.mark.parametrize('stop', ['cancel', 'timeout', 'changed'])
def test_stop_waiting_without_dispatch(hub, stop):
    h = hub
    node = fixture(h)
    ticket = wait_for_idle(h, node)
    with pytest.raises(ValueError):
        call(h, 'node_align_engine', id=node['id'], cancel='bad')
    if stop == 'cancel':
        call(h, 'node_align_engine', id=node['id'], cancel=ticket)
    if stop == 'timeout':
        data = h.load_nodes()
        data['nodes'][node['id']]['engine_job']['deadline'] = int(time.time()) - 1
        h.save_nodes(data)
    if stop == 'changed':
        assert not idle_report(h, node, engine=BASE).get('engine_job')
    assert not idle_report(h, node).get('engine_job')
    sync = call(h, 'nodes')['nodes'][0]['engine_sync']
    assert 'ticket' not in sync and sync['phase'] == ('' if stop == 'cancel' else 'expired')


@pytest.mark.parametrize(('system', 'series', 'machine', 'expected'), [
    ('ubuntu', '22.04', 'x86_64', 'ubuntu22'), ('ubuntu', '24.04', 'x86_64', 'ubuntu24'),
    ('ubuntu', '22.04', 'aarch64', 'unsupported'), ('debian', '22.04', 'x86_64', 'unsupported'),
    ('ubuntu', '26.04', 'x86_64', 'ubuntu26'), ('ubuntu', '26.04', 'aarch64', 'unsupported'),
    ('ubuntu', '26.10', 'x86_64', 'unsupported'), ('ubuntu', '26.04', 'other', 'unsupported')])
def test_local_platform_only(agent, system, series, machine, expected):
    agent.platform = Mock()
    agent.platform.freedesktop_os_release.return_value = {'ID': system, 'VERSION_ID': series}
    agent.platform.machine.return_value = machine
    host = agent.host_platform()
    assert host == {'os': 'ubuntu' if system == 'ubuntu' else 'other', 'release': series,
                    'arch': {'x86_64': 'amd64', 'aarch64': 'arm64'}.get(machine, 'other')}
    assert agent.engine_platform() == expected == agent.engine_platform(host)


def test_platform_diagnostics_exclude_unsanitized_release_and_machine(agent):
    agent.platform = Mock()
    agent.platform.freedesktop_os_release.return_value = {'ID': 'private-os', 'VERSION_ID': '26.04-private'}
    agent.platform.machine.return_value = 'private-machine'
    assert agent.host_platform() == {'os': 'other', 'release': '', 'arch': 'other'}
    agent.platform.freedesktop_os_release.side_effect = OSError()
    assert agent.engine_platform() == 'unsupported'


@pytest.mark.parametrize('step', ['platform', 'release', 'download', 'stage', 'verify', 'busy', 'installed'])
@pytest.mark.parametrize('target', ['ubuntu22', 'ubuntu24'])
def test_staging_barriers_and_platform_selection(agent, tmp_path, step, target):
    class Busy(Exception):
        pass
    agent.engine_platform = lambda: 'unsupported' if step == 'platform' else target
    def check(name, value=None):
        def fn(*args, **kw):
            if step == name:
                raise ValueError('test')
            return value
        return fn
    active = Mock(return_value='installed')
    switch = dict(prefix=lambda b: tmp_path / 'absent', Busy=Busy,
                  idle=Mock(side_effect=Busy if step == 'busy' else None), activate=active)
    release = dict(update_candidate=check('release', ('1.8.100','0'*40)), fetch_release=Mock())
    agent.runpy = Mock()
    agent.runpy.run_path.side_effect = [release, switch, dict(stage=check('stage'))]
    agent.download_engines = Mock(side_effect=check('download'))
    agent.command = Mock(side_effect=check('verify'))
    assert agent.prepare_and_align('mobile-recovery', tmp_path, time.time()+120) == step
    assert active.called == (step == 'installed')
    if step not in ('release', 'platform'):
        assert agent.download_engines.call_args.args[-1] == target
    if step == 'busy':
        assert '--verify' in agent.command.call_args.args
