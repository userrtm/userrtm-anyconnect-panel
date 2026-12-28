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
                checks={'admission': True, 'engine': engine}, version='1.8.75', vpn_ready=True,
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
        call(h, 'queue_node_update', id=key, version='1.8.76')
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


@pytest.mark.parametrize('phase', ['busy', 'expired', 'failed', 'rolled_back'])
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
    a.NODE_VERSION.write_text('1.8.75')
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


@pytest.mark.parametrize('change', ['digest', 'size', 'origin', 'sha', 'content', 'none'])
def test_engine_selection_requires_pinned_release_and_digest(agent, tmp_path, change):
    revision = 'a' * 40
    name = f'ocserv-1.6.1-ubuntu24-amd64-{revision}.tar.gz'
    data = b'fixture'
    url = f'https://github.com/x/y/releases/download/v1.8.75/{name}'
    metadata = dict(name=name, digest='sha256:' + hashlib.sha256(data).hexdigest(),
                    browser_download_url=url, size=len(data), state='uploaded')
    release = dict(tag_name='v1.8.75', target_commitish=revision, assets=[metadata], prerelease=False, draft=False)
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
        agent.download_engines({'REPO': 'x/y', 'api_json': lambda path: release}, '1.8.75', revision, dest)
    if change == 'none':
        fetch()
        assert dest.read_bytes() == data
    else:
        with pytest.raises(ValueError):
            fetch()
        assert not dest.exists()


@pytest.mark.parametrize('bad', ['none', 'present', 'unrelated', 'upgrade', 'pending', 'os'])
def test_private_dependency_plan_never_changes_existing_packages(agent, monkeypatch, bad):
    import platform
    from types import SimpleNamespace
    monkeypatch.setattr(platform, 'machine', lambda: 'x86_64')
    monkeypatch.setattr(platform, 'freedesktop_os_release',
                        lambda: {'ID': 'ubuntu', 'VERSION_ID': '22.04' if bad == 'os' else '24.04'})
    def command(*args, **kwargs):
        if 'dpkg-query' in args[0]:
            if bad == 'pending':
                return SimpleNamespace(returncode=0, stdout='half-configured')
            if args[-1] == 'libtalloc2' and bad != 'present':
                return SimpleNamespace(returncode=1, stdout='')
            return SimpleNamespace(returncode=0, stdout='installed')
        assert '--no-upgrade' in args and '--no-remove' in args and args[-1] == 'libtalloc2'
        if '--simulate' in args:
            plan = 'Inst libtalloc2 (2.4 Ubuntu [amd64])\nConf libtalloc2 (2.4 Ubuntu [amd64])'
            if bad == 'upgrade':
                plan = plan.replace('Inst libtalloc2 ', 'Inst libtalloc2 [2.3] ')
            if bad == 'unrelated':
                plan += '\nInst libc6 (2.39 Ubuntu [amd64])'
            return SimpleNamespace(stdout=plan)
    agent.command.side_effect = command
    if bad in ('none', 'present'):
        agent.engine_dependencies()
    else:
        with pytest.raises(ValueError):
            agent.engine_dependencies()
    installs = [c for c in agent.command.call_args_list if 'install' in c.args and '--simulate' not in c.args]
    assert len(installs) == int(bad == 'none')
