"""Node heartbeat, temporary panel failures and optional diagnostics."""
import http.client
import json
import subprocess
import threading
import time
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from test_session_admission import fleet, gated, hook, installed, load_module, panel


@pytest.mark.parametrize('bad', [
    'not json', 'null', '[]', '{"at": "wrong"}', '{"at": 500, "checks": []}',
    '{"at": 500, "checks": {"dns": 1, "https": false}}',
    '{"at": 440, "checks": {"dns": false, "https": false}}',
    '{"at": 501, "checks": {"dns": false, "https": false}}',
])
def test_bad_cache_is_replaced_and_cannot_block_a_heartbeat(tmp_path, bad):
    a = load_module('probe102', 'scripts/node-agent.py')
    a.RUNTIME = tmp_path
    a.boot_seconds = lambda: 500
    path = tmp_path / 'connectivity.json'
    path.write_text(bad)
    checks = {'dns': None, 'https': True}  # Smart DNS has no direct resolver probe.
    a.command = Mock(return_value=SimpleNamespace(stdout=json.dumps(checks)))
    assert a.collect_connectivity() == checks
    assert a.read_json(path, {}) == {'at': 500, 'checks': checks}
    assert a.collect_connectivity() == checks
    a.command.assert_called_once_with(a.CONNECTIVITY, '--vpn-connectivity', timeout=10)


def test_optional_checks_cannot_replace_vpn_health(tmp_path):
    a = load_module('cached102', 'scripts/node-agent.py')
    a.RUNTIME = tmp_path
    a.boot_seconds = lambda: 500
    a.command = Mock(side_effect=AssertionError('unexpected probe'))
    a.write_json(tmp_path / 'connectivity.json', {
        'at': 441, 'checks': {'dns': True, 'https': False, 'udp': False, 'nat': False},
    })
    assert a.collect_connectivity() == {'dns': True, 'https': False}


def test_optional_probe_overlaps_local_checks_and_joins_before_inventory(gated):
    _, _, (node, _), _ = gated
    a = node.agent
    health, collect = a.local_health, a.collect_node_report
    rendezvous = threading.Barrier(2, timeout=3)
    worker = []

    def connectivity():
        worker.append(threading.current_thread())
        rendezvous.wait()
        return {'dns': True, 'https': False}

    def local(config):
        rendezvous.wait()
        return health(config)

    def fresh_sample():
        assert worker and not worker[0].is_alive()
        return collect()

    a.local_health = local
    a.collect_connectivity = connectivity
    a.collect_node_report = fresh_sample
    a.synchronize()


def test_unavailable_background_thread_does_not_replace_local_readiness(monkeypatch):
    a = load_module('limited102', 'scripts/node-agent.py')
    local = {'vpn_ready': True, 'certificate_expires': 1234}
    a.local_health = lambda config: local
    a.collect_connectivity = Mock()
    monkeypatch.setattr('concurrent.futures.ThreadPoolExecutor.submit', Mock(side_effect=RuntimeError))
    assert a.heartbeat_health({}) == (local, {})
    a.collect_connectivity.assert_not_called()


@pytest.mark.parametrize('error', [http.client.IncompleteRead(b'{'), http.client.BadStatusLine('bad reply')])
def test_interrupted_usage_ack_is_not_a_failed_sync_or_replayed(gated, error, capsys):
    h, _, (node, _), _ = gated
    a = node.agent
    send, requests = a.fetch, []
    before = a.read_json(a.SNAPSHOT, {})['deadline']
    a.boot_seconds = lambda: before - 1

    def missing_ack(config, report, *, action='sync'):
        requests.append(action)
        result = send(config, report, action=action)
        if action == 'usage':
            raise error
        return result

    a.fetch = missing_ack
    a.synchronize()
    assert requests == ['sync', 'usage']
    assert 'Customer usage report failed' in capsys.readouterr().err
    assert a.read_json(a.SNAPSHOT, {})['deadline'] == before - 1 + 600
    assert not h.load_nodes()['nodes'][node.id].get('usage_ticket')


def test_four_nodes_keep_live_sessions_through_intermittent_heartbeat_loss(gated, tmp_path):
    h, local, nodes, _ = gated
    start = now = int(time.time())
    h.time = SimpleNamespace(**vars(time))
    h.time.time = lambda: now
    meta = h.load_meta()
    meta['users']['alice']['max_same_clients'] = 4
    h.save_meta(meta)
    send = nodes[0].agent.fetch
    for name in ('north', 'south'):
        host = name + '.example.test'
        reg = panel(h, 'add_node', name=name, host=host, port=443)
        a = load_module(name, 'scripts/node-agent.py')
        a.RUNTIME = tmp_path / name / 'run'
        a.OCSERV = a.RUNTIME.parent / 'ocserv.conf'
        a.CONFIG = a.RUNTIME.parent / 'node.json'
        a.PASSWD, a.LIMITS = a.RUNTIME / 'ocpasswd', a.RUNTIME / 'limits'
        a.SNAPSHOT, a.REVOCATIONS = a.RUNTIME / 'snapshot.json', a.RUNTIME / 'revocations.json'
        a.prepare_runtime()
        a.write_json(a.CONFIG, dict(key=reg['key'], host=host, port=443))
        a.has_admission_hooks = lambda: True
        a.local_health = nodes[0].agent.local_health
        a.report_update = dict
        a.fetch = send
        t = load_module(name + '_hook', 'helper/panel-traffic')
        t.DB, t.GRANTS, t.NODE_CONFIG = a.CONFIG.parent / 'traffic.db', a.RUNTIME / 'grants', a.CONFIG
        t.runpy = SimpleNamespace(run_path=lambda _, agent=a: vars(agent))
        t.memory_report = t.cpu_report = dict
        t.recording_enabled = lambda: True
        t.live_sessions = lambda: []
        a.collect_node_report = lambda traffic=t: traffic.node_report(include_users=True)
        nodes.append(SimpleNamespace(agent=a, traffic=t, **reg))

    def command(*args, **kw):
        if args[-1] == '--vpn-connectivity':
            raise subprocess.TimeoutExpired(args, 10)
        assert args == ('occtl', '--json', 'show', 'users')
        return SimpleNamespace(returncode=0, stdout='[]')

    for i, n in enumerate(nodes):
        a = n.agent
        n.traffic.time = h.time
        a.command = command
        a.synchronize()
        assert hook(n.traffic, 101 + i)
        row = dict(State='connected', Username='alice', ID=101 + i, raw_connected_at=start - 90)
        n.traffic.live_sessions = lambda current=row: [current]
        a.synchronize()
        n.before = {p: p.read_bytes() for p in (a.CONFIG, a.SNAPSHOT, a.PASSWD, a.LIMITS / 'alice')}
        snapshot = a.read_json(a.SNAPSHOT, {})
        n.deadline, n.revision = snapshot['deadline'], snapshot['revision']

    for elapsed in (20, 35, 50, 65):
        now = start + elapsed
        for n in nodes:
            a = n.agent
            a.boot_seconds = lambda at=n.deadline - 600 + elapsed: at
            a.fetch = Mock(side_effect=TimeoutError('panel temporarily unavailable'))
            with pytest.raises(TimeoutError):
                a.synchronize()
            assert a.fetch.call_count == 1
            assert all(p.read_bytes() == data for p, data in n.before.items())
            assert not a.REVOCATIONS.exists()
            info = h.load_nodes()['nodes'][n.id]
            assert h.node_metrics(n.id, info, now)['reported_sessions'] == 1
            assert h.node_status(info, n.revision, now) == 'ready'
    now = start + 66
    for n in nodes:
        info = h.load_nodes()['nodes'][n.id]
        assert h.node_metrics(n.id, info, now)['reported_sessions'] is None
        assert h.node_status(info, n.revision, now) == 'offline'
    assert not hook(local, 199)
    now = start + 70
    for n in nodes:
        a = n.agent
        a.boot_seconds = lambda at=n.deadline - 530: at
        a.fetch = send
        a.synchronize()
        assert a.read_json(a.SNAPSHOT, {})['deadline'] == n.deadline - 530 + 600
        info = h.load_nodes()['nodes'][n.id]
        assert h.node_status(info, n.revision, now) == 'ready'
        assert h.node_metrics(n.id, info, now)['reported_sessions'] == 1
        assert a.PASSWD.read_bytes() == n.before[a.PASSWD]
    assert not hook(local, 200)
