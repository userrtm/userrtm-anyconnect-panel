"""Use actual node reports, SQLite counters and backups on isolated hosts."""
import json
import sqlite3
from types import SimpleNamespace

import pytest

from test_node_isolation import fleet, installed, panel, record, submit
from test_session_admission import gated, hook


def observe(h):
    h.CONFIG.write_text(h.CONFIG.read_text() + f'disconnect-script = {h.TRAFFIC}\n')

    def run(args, **kw):
        if args == [h.TRAFFIC, '--live']:
            return SimpleNamespace(returncode=0, stdout='{"available":true,"recording":true,"users":{}}')
        if args[:2] == ['systemctl', 'is-active']:
            return SimpleNamespace(returncode=3, stdout='inactive')
        assert args[0] in ('ocserv', 'occtl')
        return SimpleNamespace(returncode=0, stdout='[]')

    h.run = run


def totals(h, name, up, down, *, partial=False):
    row = h.fleet_usage()['users'][name]
    assert (row['upload'], row['download']) == (up, down)
    assert h.setup_usage(name) == {'bytes': up + down, 'partial': partial}
    return row


def test_offline_node_retirement_is_atomic_and_does_not_create_live_sessions(fleet, monkeypatch):
    h, (east, west) = fleet
    observe(h)
    record(east, 'alice', 100, 'Retired phone')
    record(east, 'bob', 13, 'Other phone')
    record(west, 'alice', 25, 'Other server')
    for node in (east, west):
        node.agent.synchronize()
    totals(h, 'alice', 125, 250)
    old = h.read_node_usage(east.id)
    old['received_at'] = 1
    h.node_usage_path(east.id).write_text(json.dumps(old))
    totals(h, 'alice', 125, 250, partial=True)
    with monkeypatch.context() as override:
        def fail(_):
            raise OSError('disk full')
        override.setattr(h, 'save_nodes', fail)
        with pytest.raises(OSError, match='disk full'):
            panel(h, 'remove_node', id=east.id)
    totals(h, 'alice', 125, 250, partial=True)
    assert panel(h, 'remove_node', id=east.id)['removed']
    assert panel(h, 'sync_node', key=east.key) is None
    with pytest.raises(ValueError):
        panel(h, 'remove_node', id=east.id)
    assert east.id not in h.NODES.read_text()
    assert not h.node_usage_path(east.id).exists()
    row = totals(h, 'alice', 125, 250, partial=True)
    assert row['partial'] and not row['sessions'] and 'Retired phone' not in str(row)
    assert east.id not in h.fleet_usage()['sources']
    assert not h.fleet_usage()['live_traffic']['upload']
    assert panel(h, 'remove_node', id=west.id)['removed']
    totals(h, 'alice', 125, 250, partial=True)
    totals(h, 'bob', 13, 26, partial=True)


def test_incomplete_or_lower_remote_sample_cannot_erase_or_duplicate_bytes(fleet):
    h, (node, _) = fleet
    observe(h)

    def sample(index, users, available=True):
        report = dict(available=available, recording=True, sample_time=index, users=users)
        assert panel(h, 'node_usage', key=node.key, usage=report)['received']

    sample(1, {'alice': {'upload': 120, 'download': 230, 'sessions': 1,
                         'live_counters': {'9:3': [20, 30]}}})
    totals(h, 'alice', 120, 230)
    sample(2, {}, available=False)
    assert not totals(h, 'alice', 120, 230, partial=True)['sessions']
    sample(3, {'alice': {'upload': 115, 'download': 'bad', 'sessions': 0}})
    assert totals(h, 'alice', 120, 230, partial=True)['partial']
    sample(4, {})
    assert totals(h, 'alice', 120, 230, partial=True)['partial']
    for i in (5, 6):
        sample(i, {'alice': {'upload': 135, 'download': 275, 'sessions': 0}})
        assert not totals(h, 'alice', 135, 275)['partial']
    panel(h, 'remove_node', id=node.id)
    totals(h, 'alice', 135, 275)


def test_removing_an_ingress_does_not_bill_its_exit_twice(fleet):
    h, (node, _) = fleet
    observe(h)
    sample = {'available': True, 'recording': True, 'sample_time': 1, 'users': {
        'alice': {'upload': 120, 'download': 230, 'sessions': 1, 'live_counters': {'9:3': [20, 30]}},
    }}
    panel(h, 'node_usage', key=node.key, usage=sample)
    domain = 'gateway.example.test'
    panel(h, 'tunnel_enroll', domain=domain)
    tunnels = h.load_tunnels()
    tunnels['gateways'][domain]['applied'] = {'target': node.id, 'domain': domain}
    h.save_tunnels(tunnels)
    with pytest.raises(ValueError, match='Switch away'):
        panel(h, 'remove_node', id=node.id)
    panel(h, 'tunnel_remove', gateway=domain, force=True)
    assert totals(h, 'alice', 120, 230)['sessions'] == 1
    panel(h, 'remove_node', id=node.id)
    assert not totals(h, 'alice', 120, 230, partial=True)['sessions']


def reenroll(h, node):
    config = json.loads(node.agent.CONFIG.read_bytes())
    added = panel(h, 'add_node', name='Returned server', host=config['host'], port=config['port'])
    node.agent.write_json(node.agent.CONFIG, {**config, 'key': added['key']})
    node.agent.synchronize()
    node.agent.synchronize()
    return added


def test_returning_server_gets_its_own_epoch_without_resetting_other_nodes(gated):
    h, _, (east, west), _ = gated
    observe(h)
    for node in (east, west):
        record(node, 'alice', 10, 'Phone')
        node.agent.synchronize()
    panel(h, 'remove_node', id=east.id)
    returned = reenroll(h, east)
    with sqlite3.connect(east.traffic.DB) as db:
        assert not db.execute('SELECT * FROM usage').fetchall()
    with sqlite3.connect(west.traffic.DB) as db:
        assert db.execute('SELECT up FROM usage').fetchall() == [(10,)]
    west.agent.synchronize()
    totals(h, 'alice', 20, 40)
    assert not submit(h, SimpleNamespace(**returned), total=9000)
    record(east, 'alice', 4, 'New')
    east.agent.synchronize()
    east.agent.synchronize()
    totals(h, 'alice', 24, 48)
    assert hook(east.traffic, 101)
    assert not hook(west.traffic, 102)


def test_retired_history_does_not_follow_reused_username_with_no_servers(fleet):
    h, (east, west) = fleet
    observe(h)
    record(east, 'alice', 9, 'Removed')
    record(east, 'bob', 12, 'Other')
    east.agent.synchronize()
    for node in (east, west):
        panel(h, 'remove_node', id=node.id)
    totals(h, 'alice', 9, 18)
    panel(h, 'delete_user', username='alice')
    assert 'alice' not in h.fleet_usage()['users']

    def add(name, _):
        with h.PASSWD.open('a') as f:
            f.write(f'{name}:*:replacement\n')
    h.set_password = add
    panel(h, 'add_user', username='alice', password='replacement')
    assert h.setup_usage('alice') == {'bytes': 0, 'partial': False}
    reenroll(h, east)
    assert 'alice' not in h.fleet_usage()['users']
    totals(h, 'bob', 12, 24)


@pytest.mark.parametrize('partial', [False, True])
def test_restored_then_retired_node_preserves_base_once(fleet, tmp_path, partial):
    h, (east, west) = fleet
    observe(h)
    for node in (east, west):
        record(node, 'alice', 50, 'Archived')
        node.agent.synchronize()
    panel(h, 'remove_node', id=east.id)
    if partial:
        sample = h.read_node_usage(west.id)
        sample['users']['alice']['partial'] = True
        h.node_usage_path(west.id).write_text(json.dumps(sample))
    _, archive = h.create_backup(tmp_path / 'node-backup.zip')
    record(west, 'alice', 1000, 'Stale')
    assert h.apply_backup_archive(archive)['restored']
    west.agent.synchronize()
    west.agent.synchronize()
    assert totals(h, 'alice', 100, 200, partial=partial)['partial'] is partial
    record(west, 'alice', 7, 'After restore')
    west.agent.synchronize()
    west.agent.synchronize()
    panel(h, 'remove_node', id=west.id)
    totals(h, 'alice', 107, 214, partial=partial)
    _, archive = h.create_backup(tmp_path / 'no-nodes.zip')
    assert h.apply_backup_archive(archive)['restored']
    totals(h, 'alice', 107, 214, partial=partial)


@pytest.mark.parametrize('reported', [False, True])
def test_missing_or_old_final_sample_cannot_certify_zero(fleet, reported):
    h, (node, _) = fleet
    observe(h)
    panel(h, 'sync_node', key=node.key)
    meta = h.load_meta()
    meta['users']['later'] = {'created_at': h.load_nodes()['nodes'][node.id]['last_seen'] + 10}
    h.save_meta(meta)
    if reported:
        sample = {'available': True, 'recording': True, 'sample_time': 1, 'sampled_at': 1,
                  'users': {'alice': {'upload': 4, 'download': 11, 'sessions': 1}}}
        panel(h, 'node_usage', key=node.key, usage=sample)
        assert not totals(h, 'alice', 4, 11, partial=True)['sessions']
    panel(h, 'remove_node', id=node.id)
    assert h.setup_usage('bob') == {'bytes': None, 'partial': True}
    assert h.fleet_usage()['users']['bob']['partial']
    assert 'later' not in h.fleet_usage()['users']
    if reported:
        totals(h, 'alice', 4, 11, partial=True)


@pytest.mark.parametrize('bad', [{'download': -1}, {'upload': True}, {'partial': 1}, {'key': 'extra'}])
def test_bad_retired_rows_cannot_replace_customer_data(fleet, bad):
    h, (node, _) = fleet
    record(node, 'alice', 5, 'Phone')
    node.agent.synchronize()
    panel(h, 'remove_node', id=node.id)
    reg = h.load_nodes()
    reg['retired_usage']['alice'].update(bad)
    with pytest.raises(ValueError, match='retired node traffic'):
        h.backup_node_ids({h.BACKUP_NODES}, lambda name: json.dumps(reg).encode())


@pytest.mark.parametrize('bad', ['unreadable', 'truncated', 'counters', 'empty'])
def test_unverifiable_report_blocks_retirement_and_replacement(fleet, monkeypatch, bad):
    h, (node, _) = fleet
    observe(h)
    record(node, 'alice', 87, 'Phone')
    node.agent.synchronize()
    ticket = panel(h, 'sync_node', key=node.key)['usage_ticket']
    path = h.node_usage_path(node.id)
    good = path.read_bytes()
    registry = h.NODES.read_bytes()
    if bad == 'truncated':
        path.write_bytes(good[:-1])
    elif bad == 'counters':
        report = json.loads(good)
        report['users']['alice']['download'] = 'bad'
        path.write_text(json.dumps(report))
    elif bad == 'empty':
        path.write_text('{}')
    before = path.read_bytes()
    with monkeypatch.context() as override:
        if bad == 'unreadable':
            read = type(path).read_bytes

            def faulty_read(self):
                if self == path:
                    raise PermissionError('temporary error')
                return read(self)
            override.setattr(type(path), 'read_bytes', faulty_read)
        with pytest.raises(ValueError, match='saved node traffic'):
            panel(h, 'remove_node', id=node.id)
        with pytest.raises(ValueError, match='saved node traffic'):
            submit(h, node, ticket, total=0)
    assert h.NODES.read_bytes() == registry
    assert path.read_bytes() == before
    path.write_bytes(good)
    panel(h, 'remove_node', id=node.id)
    totals(h, 'alice', 87, 174)


@pytest.mark.parametrize('filename', ['PASSWD', 'META'])
def test_discard_local_sample_that_spanned_customer_recreation(fleet, filename):
    h, _ = fleet

    def stale(args, **kw):
        assert args == [h.TRAFFIC, '--live']
        path = getattr(h, filename)
        # A username can be re-created even with identical attributes.
        path.with_suffix('.next').write_bytes(path.read_bytes())
        path.with_suffix('.next').replace(path)
        return SimpleNamespace(returncode=0, stdout=json.dumps({
            'available': True, 'recording': True,
            'users': {'alice': {'upload': 900, 'sessions': 1, 'last_device': {'model': 'Previous'}}}}))

    h.run = stale
    sample = h.fleet_usage()
    assert not sample['coverage_complete']
    assert not sample['users'] and not sample['sources']
