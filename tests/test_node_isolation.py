"""Remote accounting exercises. Node services are simulated, node SQLite and synchronization are real."""
import json
import sqlite3
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from test_restore_integration import installed, load_module, seed


TRAFFIC = Path(__file__).resolve().parents[1] / 'helper/panel-traffic'


def panel(h, op, **args):
    return h.locked_action({'op': op, **args})


@pytest.fixture
def fleet(installed, tmp_path):
    h = installed
    seed(h, 'alice')
    h.PASSWD.write_text('alice:*:$6$example$accountOne\nbob:*:$6$example$accountTwo\n')
    meta = h.load_meta()
    meta['users']['bob'] = {'status': 'active'}
    h.save_meta(meta)
    agents = []
    for name in ('east', 'west'):
        hostname = name + '.example.test'
        reg = panel(h, 'add_node', name=name, host=hostname, port=443)
        agent = load_module('agent_' + name, 'scripts/node-agent.py')
        agent.RUNTIME = tmp_path / name / 'run'
        agent.CONFIG = agent.RUNTIME.parent / 'node.json'
        agent.OCSERV = agent.RUNTIME.parent / 'ocserv.conf'
        agent.PASSWD = agent.RUNTIME / 'ocpasswd'
        agent.LIMITS = agent.RUNTIME / 'limits'
        agent.SNAPSHOT = agent.RUNTIME / 'snapshot.json'
        agent.REVOCATIONS = agent.RUNTIME / 'revocations.json'
        agent.TRAFFIC = str(TRAFFIC)
        agent.prepare_runtime()
        agent.write_json(agent.CONFIG, {'key': reg['key'], 'host': hostname, 'port': 443})
        traffic = load_module('traffic_' + name, 'helper/panel-traffic')
        traffic.DB = agent.CONFIG.parent / 'traffic.db'
        traffic.recording_enabled = lambda: True
        traffic.memory_report = traffic.cpu_report = lambda: {}
        traffic.live_sessions = lambda: []
        agent.collect_node_report = lambda t=traffic: t.node_report(include_users=True)
        agent.collect_connectivity = agent.report_update = lambda: {}
        agent.local_health = lambda _: {'certificate_expires': int(time.time()) + 3600, 'vpn_ready': True}
        agent.command = lambda *a, **k: SimpleNamespace(stdout='[]', returncode=0)

        def fetch(config, report, *, action='sync'):
            if action == 'usage':
                return panel(h, 'node_usage', key=config['key'], usage=report)
            return panel(h, 'sync_node', key=config['key'], **report)

        agent.fetch = fetch
        agents.append(SimpleNamespace(agent=agent, traffic=traffic, **reg))
    return h, agents


def record(node, user, up, model):
    with sqlite3.connect(node.traffic.DB) as db:
        node.traffic.ensure_tables(db)
        db.execute('INSERT OR REPLACE INTO usage VALUES (?, ?, ?)', (user, up, up * 2))
        node.traffic.remember_device(db, user, {'model': model}, 100, 200)


def submit(h, node, ticket=None, *, sample=1, total=999999):
    body = {'sample_time': sample, 'available': True, 'users': {'alice': {'upload': total}}}
    if ticket is not None:
        body['usage_ticket'] = ticket
    return panel(h, 'node_usage', key=node.key, usage=body)['received']


def test_restore_preserves_archived_totals_and_discards_offline_node_replays(fleet, tmp_path):
    h, nodes = fleet
    for i, node in enumerate(nodes, 1):
        record(node, 'alice', i, 'Archived')
        node.agent.synchronize()
    # Outstanding sync tickets inside the archive must not become valid again.
    tickets = [panel(h, 'sync_node', key=n.key)['usage_ticket'] for n in nodes]
    _, archive = h.create_backup(tmp_path / 'restore.zip')
    for node in nodes:
        record(node, 'alice', 800000, 'Stale phone')
        record(node, 'removed', 700000, 'Old account')

    def command(args, **kw):
        if args[:2] == ['systemctl', 'is-active']:
            return SimpleNamespace(returncode=3, stdout='inactive')
        assert args[0] == 'ocserv'
        return SimpleNamespace(returncode=0)

    h.run = command
    assert h.apply_backup_archive(archive)['restored']
    for i, (node, ticket) in enumerate(zip(nodes, tickets), 1):
        assert not submit(h, node, ticket)
        assert not submit(h, node)
        assert h.read_node_usage(node.id)['users']['alice']['upload'] == i
        node.agent.synchronize()
        assert 'Stale phone' not in h.node_usage_path(node.id).read_text()
        with sqlite3.connect(node.traffic.DB) as db:
            assert db.execute('SELECT * FROM usage').fetchall() == []
            assert db.execute('SELECT * FROM device_history').fetchall() == []
        safety = node.traffic.DB.with_name('traffic-before-restore.db')
        assert safety.stat().st_mode & 0o777 == 0o600
        with sqlite3.connect(safety.as_uri() + '?immutable=1', uri=True) as db:
            assert db.execute('PRAGMA integrity_check').fetchall() == [('ok',)]
            assert db.execute("SELECT up FROM usage WHERE username='alice'").fetchone() == (800000,)
        # A reboot loses /run but must not run the reset twice.
        node.agent.SNAPSHOT.unlink()
        record(node, 'alice', 10, 'Current')
        node.agent.synchronize()
        node.agent.synchronize()
        row = h.read_node_usage(node.id)['users']['alice']
        assert row['upload'] == 10 + i and row['download'] == (10 + i) * 2
        assert {d['model'] for d in row['device_history']} == {'Archived', 'Current'}
    reports = {n.id: h.read_node_usage(n.id) for n in nodes}
    local = {'available': True, 'users': {'alice': {'upload': 3}}}
    merged = h.merge_usage(local, reports, time.time())
    assert merged['users']['alice']['upload'] == 26
    assert set(merged['users']) == {'alice'}


def test_reused_name_isolated_even_if_node_missed_deletion_and_password_is_identical(fleet):
    h, nodes = fleet
    for node in nodes:
        record(node, 'alice', 700, 'Previous')
        record(node, 'bob', 80, 'Unaffected')
        node.agent.synchronize()
    # Simulate both hooks inside the lock, without an intervening heartbeat.
    h.reset_node_customer_usage('alice')
    h.reset_node_customer_usage('alice')
    assert all(n['usage_pending'] for n in panel(h, 'nodes')['nodes'])
    for node in nodes:
        assert set(h.read_node_usage(node.id)['users']) == {'bob'}
        node.agent.synchronize()
        node.agent.synchronize()
        assert set(h.read_node_usage(node.id)['users']) == {'bob'}
        record(node, 'alice', 40, 'New')
        node.agent.synchronize()
        report = h.read_node_usage(node.id)
        assert report['users']['alice']['upload'] == 40
        assert report['users']['bob']['upload'] == 80
        assert 'Previous' not in json.dumps(report)
    assert not any(n['usage_pending'] for n in panel(h, 'nodes')['nodes'])


def test_tickets_reject_duplicates_old_samples_other_nodes_and_legacy_downgrade(fleet):
    h, (first, second) = fleet
    old = panel(h, 'sync_node', key=first.key)['usage_ticket']
    latest = panel(h, 'sync_node', key=first.key)['usage_ticket']
    assert not submit(h, first, old)
    assert not submit(h, second, latest)
    assert submit(h, first, latest, total=30)
    assert not submit(h, first, latest)
    assert not submit(h, first, sample=50)
    assert h.read_node_usage(first.id)['users']['alice']['upload'] == 30
    assert submit(h, second, sample=10, total=15)
    assert not submit(h, second, sample=9)
    assert not submit(h, second, sample=10)
    assert h.read_node_usage(second.id)['users']['alice']['upload'] == 15


def test_legacy_upload_keeps_other_users_until_upgrade(fleet):
    h, (node, _) = fleet
    h.reset_node_customer_usage('alice')
    usage = {'sample_time': 1, 'available': True, 'users': {
        'alice': {'upload': 200}, 'bob': {'upload': 42}, 'deleted': {'upload': 500}}}
    panel(h, 'node_usage', key=node.key, usage=usage)
    report = h.read_node_usage(node.id)
    assert set(report['users']) == {'bob'}
    assert report['live_traffic']['partial']


def test_failed_session_revoke_quarantines_only_reused_account_and_retries(fleet):
    h, (node, _) = fleet
    agent = node.agent
    record(node, 'alice', 1234, 'Previous')
    agent.synchronize()
    h.reset_node_customer_usage('alice')
    original = agent.command
    agent.command = lambda *a, **kw: SimpleNamespace(returncode=0, stdout='[{"Username":"alice"}]')
    with pytest.raises(RuntimeError, match='Waiting for revoked node sessions'):
        agent.synchronize()
    assert 'alice' not in agent.PASSWD.read_text() and 'bob' in agent.PASSWD.read_text()
    assert 'alice' not in h.read_node_usage(node.id)['users']
    agent.command = original
    agent.synchronize()
    assert 'alice' in agent.PASSWD.read_text()
    with sqlite3.connect(node.traffic.DB) as db:
        assert not db.execute("SELECT * FROM usage WHERE username='alice'").fetchall()


def test_node_hook_migration_is_idempotent_and_preserves_custom_scripts(fleet):
    _, (node, _) = fleet
    agent = node.agent
    original = f'auth = "plain[passwd={agent.PASSWD}]"\ndisconnect-script = /opt/custom\n[vhost:x]\n'
    result = agent.telemetry_config(original)
    assert result == agent.telemetry_config(result)
    assert result.endswith('[vhost:x]\n')
    assert 'disconnect-script = /opt/custom\n' in result
    assert f'\nconnect-script = {agent.TRAFFIC}\n' in result


def test_hub_reboot_recovers_forwarding_only_for_known_live_wireguard_peer(tmp_path, monkeypatch):
    agent = load_module('gateway_recovery', 'scripts/tunnel-agent.py')
    peer = 'B' * 43 + '='
    hub = {'endpoint': 'vpn.example.test:51821', 'public_key': peer, 'address': '10.78.0.2',
           'tcp_port': 443, 'udp_port': 443}
    agent.ROUTE = tmp_path / 'applied.json'
    agent.ROUTE.write_text(json.dumps({'hub': hub}))
    agent.exists = lambda: False
    agent.interface_to = lambda address: agent.WG if address == agent.HUB else 'eth0'
    mtu = tmp_path / 'mtu'
    mtu.write_text('1420')
    monkeypatch.setattr(agent, 'Path', lambda *args: mtu if args[-1] == 'mtu' else Path(*args))
    firewall = []

    def command(*args, **kwargs):
        if args[0] == 'nft':
            firewall.append((args, kwargs['text']))
        return SimpleNamespace(stdout='')

    def offline(*_):
        raise TimeoutError('panel offline')

    agent.command = command
    agent.fetch = offline
    agent.has_recent_handshake = lambda key: False
    agent.wireguard_peer = lambda address: peer
    with pytest.raises(TimeoutError):
        agent.sync_hub_gateway({})
    agent.has_recent_handshake = lambda key: True
    agent.wireguard_peer = lambda address: 'unknown'
    with pytest.raises(TimeoutError):
        agent.sync_hub_gateway({})
    assert not firewall
    agent.wireguard_peer = lambda address: peer
    agent.sync_hub_gateway({})
    assert len(firewall) == 2 and '-c' in firewall[0][0]
    assert 'udp dport 443' in firewall[1][1] and 'tcp dport 443' in firewall[1][1]
    assert '8443' not in firewall[1][1]

    def denied(*_):
        raise agent.HTTPError('https://panel', 403, 'Denied', {}, None)

    agent.fetch = denied
    with pytest.raises(agent.HTTPError):
        agent.sync_hub_gateway({})
    assert len(firewall) == 2


def test_gateway_recovers_a_missing_peer_without_replacing_working_rules(tmp_path):
    agent = load_module('gateway_repair', 'scripts/tunnel-agent.py')
    route = {'id': 'a' * 24, 'target': 'local', 'domain': 'relay.example.test', 'address': '10.77.0.2',
             'port': 443, 'public_key': 'B' * 43 + '='}
    agent.STATE, agent.ROUTE, agent.CONFIG = tmp_path, tmp_path / 'route.json', tmp_path / 'gateway.json'
    agent.ROUTE.write_text(json.dumps(route))
    agent.exists = lambda: True
    agent.fetch = lambda *_: {'desired': route}
    added = []
    agent.verify_route = lambda _: None if added else 'peer'
    agent.add_peer = lambda address, key: added.append((address, key))
    agent.synchronize()
    agent.synchronize()
    assert added == [(route['address'], route['public_key'])]
    assert agent.read_json(agent.STATE / 'status.json') == {'applied': route['id']}


def test_delete_purges_remote_history_and_totals_on_each_nodes_return(fleet):
    h, nodes = fleet
    h.run = lambda *a, **kw: SimpleNamespace(stdout='[]', returncode=0)
    for node in nodes:
        record(node, 'alice', 555, 'Old')
        record(node, 'bob', 13, 'Current')
        node.agent.synchronize()
    assert [n['telemetry']['traffic'] for n in panel(h, 'nodes')['nodes']] == [1704, 1704]
    panel(h, 'delete_user', username='alice')
    # The dashboard must no longer count Alice even while neither node can sync.
    assert [n['telemetry']['traffic'] for n in panel(h, 'nodes')['nodes']] == [39, 39]
    for node in nodes:
        assert 'alice' in h.load_nodes()['usage_resets']
        node.agent.synchronize()
        node.agent.synchronize()
        assert 'alice' not in node.agent.PASSWD.read_text()
        with sqlite3.connect(node.traffic.DB) as db:
            assert db.execute('SELECT username FROM usage').fetchall() == [('bob',)]
            assert db.execute('SELECT username FROM device_history').fetchall() == [('bob',)]
    assert not h.load_nodes()['usage_resets']
    assert [n['telemetry']['traffic'] for n in panel(h, 'nodes')['nodes']] == [39, 39]


def test_delete_rolls_back_both_node_reports_if_local_ledger_reset_fails(fleet, monkeypatch):
    h, nodes = fleet
    for node in nodes:
        record(node, 'alice', 555, 'Old')
        node.agent.synchronize()
    files = [h.META, h.PASSWD, h.USER_CONFIG_DIR / 'alice', h.NODES,
             *(h.node_usage_path(node.id) for node in nodes)]
    before = {path: path.read_bytes() for path in files}

    def fail(username):
        assert username == 'alice'
        assert all('alice' not in h.read_node_usage(node.id)['users'] for node in nodes)
        raise sqlite3.OperationalError('database is locked')

    monkeypatch.setattr(h, 'reset_local_customer_usage', fail)
    with pytest.raises(sqlite3.OperationalError, match='locked'):
        panel(h, 'delete_user', username='alice')
    assert {path: path.read_bytes() for path in files} == before


def test_remote_safety_copy_includes_wal_and_fails_closed_before_cleanup(fleet, monkeypatch):
    h, (node, _) = fleet
    agent = node.agent
    record(node, 'alice', 123, 'Previous')
    agent.synchronize()
    registry = h.load_nodes()
    registry['usage_epoch'] = 'a' * 32
    h.save_nodes(registry)
    with sqlite3.connect(node.traffic.DB) as writer:
        assert writer.execute('PRAGMA journal_mode=WAL').fetchone() == ('wal',)
        writer.execute('PRAGMA wal_autocheckpoint=0')
        writer.execute('UPDATE usage SET up=456')
        writer.commit()
        assert Path(str(node.traffic.DB) + '-wal').stat().st_size > 32

        def fail(_):
            raise OSError('disk full')

        with monkeypatch.context() as patch:
            patch.setattr(agent, 'backup_before_traffic_restore', fail)
            with pytest.raises(OSError, match='disk full'):
                agent.synchronize()
        assert writer.execute('SELECT up FROM usage').fetchall() == [(456,)]
        assert writer.execute('SELECT * FROM node_usage_scope').fetchall() == []
        agent.synchronize()
        assert writer.execute('SELECT * FROM usage').fetchall() == []
    safety = node.traffic.DB.with_name('traffic-before-restore.db')
    with sqlite3.connect(safety.as_uri() + '?immutable=1', uri=True) as backup:
        assert backup.execute('SELECT up FROM usage').fetchall() == [(456,)]


def test_repeated_node_upgrades_retain_global_and_per_domain_mtu(fleet, monkeypatch):
    _, (node, _) = fleet
    agent = node.agent
    original = (f'auth = "plain[passwd={agent.PASSWD}]"\nmtu = 1290\ndns = 9.9.9.9\n'
                '[vhost:alternate.example.test]\nmtu = 1288\nserver-cert = /custom/name.pem\n')
    agent.OCSERV = agent.CONFIG.parent / 'ocserv.conf'
    agent.OCSERV.write_text(original)
    monkeypatch.setattr(agent, 'runpy', SimpleNamespace(run_path=lambda _: vars(node.traffic)))
    monkeypatch.setattr(agent, 'command', lambda *args, **kw: SimpleNamespace(returncode=3))
    agent.repair_transport()
    first = agent.OCSERV.read_text()
    assert 'mtu = 1290\ndns = 9.9.9.9\n' in first
    assert first.endswith('[vhost:alternate.example.test]\nmtu = 1288\nserver-cert = /custom/name.pem\n')
    assert first.count('mtu =') == 2 and 'mobile-dpd = 300' in first
    agent.repair_transport(if_needed=True)
    agent.enable_telemetry()
    assert agent.OCSERV.read_text() == first
