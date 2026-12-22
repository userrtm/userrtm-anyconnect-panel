"""One server per live connection, without copying private peer data into the UI."""
import json
import sqlite3
import time
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from test_gateway_metrics import session
from test_restore_integration import load_module
from test_tunnel_policy import IP, MAIN, ONE, TWO, call, customer, hub, installed, publish


@pytest.fixture
def reporter(hub, tmp_path):
    t = load_module('reporter44', 'helper/panel-traffic')
    t.DB = tmp_path / 'traffic.db'
    t.CONFIG = hub.CONFIG
    t.memory_report = t.cpu_report = lambda: None
    return t


def worker(index, peer, model='', **extra):
    return session('alice', peer, ONE, ID=index, RX=10, TX=40,
                   **{'Device Type': model, 'Device Platform': 'Android', **extra})


def feed(h, t, rows):
    t.live_sessions = Mock(return_value=rows)
    report = t.usage_report()
    h.run = Mock(return_value=SimpleNamespace(returncode=0, stdout=json.dumps(report)))
    value = h.fleet_usage()
    t.live_sessions.assert_called_once_with()
    h.run.assert_called_once_with([h.TRAFFIC, '--live'], timeout=12)
    return value


def test_live_labels_follow_each_observed_worker_not_sni_or_count(hub, reporter):
    h = hub
    now = int(time.time())
    rows = [
        worker(11, IP[TWO], 'SM-S948B', raw_connected_at=now, **{'DTLS cipher': 'AES-GCM'}),
        worker(12, '192.0.2.79', 'SM-S948B', raw_connected_at=now, **{'TLS cipher': 'cipher'}),
        worker(13, '::ffff:' + IP[ONE], 'Pixel 9'),
        worker(14, '10.78.0.215', 'SM-S924B'),
        worker(15, IP[ONE], raw_connected_at=now - 3600),
    ]
    reply = feed(h, reporter, rows)
    devices = reply['users']['alice']['devices']
    assert [d['server']['host'] for d in devices] == [TWO, MAIN, ONE, '', '']
    assert [d['server']['kind'] for d in devices] == ['tunnel', 'local', 'tunnel', 'unknown', 'unknown']
    assert devices[0]['model'] == devices[1]['model'] == 'SM-S948B'
    assert [d.get('transport') for d in devices] == ['DTLS', 'TLS', None, None, None]
    assert devices[0]['connected_at'] == now
    assert reply['users']['alice']['download'] == 200
    assert 'server' not in reply['users']['alice'].get('last_device', {})
    assert not any(term in json.dumps(reply) for term in ('session_details', 'ingress', IP[ONE], IP[TWO], '192.0.2.79'))


def test_rename_and_missing_ingress_are_not_inferred_from_legacy_address(hub, reporter):
    h = hub
    call(h, 'tunnel_domain', gateway=TWO, expected=call(h, 'tunnel_status', gateway=TWO)['desired']['id'],
         domain='new.example.test')
    publish(h, TWO)
    r = feed(h, reporter, [worker(1, IP[TWO]), worker(2, 'invalid')])
    assert [d['server']['host'] for d in r['users']['alice']['devices']] == ['new.example.test', '']


def test_remote_node_preserves_session_identity_without_peer_or_imported_server_labels(hub, reporter):
    h, t = hub, reporter
    node = call(h, 'add_node', name='Berlin', host='west.example.test')
    sync = call(h, 'sync_node', key=node['key'])
    now = int(time.time())
    t.live_sessions = lambda: [
        worker(11, IP[ONE], 'Pixel 9', raw_connected_at=now, **{'TLS cipher': 'cipher'}),
        worker(12, '198.51.100.55', 'SM-S948B', raw_connected_at=now, **{'DTLS cipher': 'cipher'}),
    ]
    usage = t.node_report(include_users=True)['usage']
    assert not any(term in json.dumps(usage) for term in ('ingress', IP[ONE], '198.51.100.55', ONE))
    row = usage['users']['alice']
    key = f'12:{now}'
    row['session_details'][key].update(server='spoof', model='spoof', ingress={'IP': IP[TWO]})
    row['devices'][0]['server'] = 'spoof'
    assert call(h, 'node_usage', key=node['key'], usage=dict(usage, usage_ticket=sync['usage_ticket']))['received']
    metadata = h.read_node_usage(node['id'])['users']['alice']['session_details'][key]
    assert metadata['model'] == 'SM-S948B' and metadata['transport'] == 'DTLS' and 'ingress' not in metadata
    response = feed(h, t, [worker(11, IP[ONE], 'SM-S948B')])
    assert 'spoof' not in json.dumps(response)
    devices = response['users']['alice']['devices']
    assert [d['server']['host'] for d in devices] == [ONE, 'west.example.test', 'west.example.test']
    assert [d['server']['name'] for d in devices] == ['', 'Berlin', 'Berlin']
    assert [d.get('transport') for d in devices] == [None, 'TLS', 'DTLS']


def test_legacy_or_offline_reports_never_borrow_a_model_or_server(hub):
    h, now = hub, int(time.time())
    registry = {'nodes': {'a': {'name':'Legacy', 'host':'node.example.test'}}}
    legacy = h.normalize_usage({'available':True, 'sample_time':34,
            'users':{'alice':{'sessions':2, 'devices':[{}, {'model':'Pixel 7'}],
                              'last_device':{'model':'history', 'server':'old'}}}}, now)
    data = h.merge_usage({}, {'a': legacy}, now, registry=registry)['users']['alice']
    assert not data['devices'][0].get('model') and data['devices'][1]['model'] == 'Pixel 7'
    assert all(row['server']['name'] == 'Legacy' for row in data['devices'])
    stale = h.merge_usage({}, {'a': legacy}, now + 90, registry=registry)['users']['alice']
    assert stale['devices'] == [] and 'server' not in stale['last_device']


@pytest.mark.parametrize('bad', [
    {'index': True}, {'index': 3}, {'index': 0}, {'index': None},
    {'connected_at': 13}, {'connected_at': 0}, {'connected_at': True}, {'connected_at': 10**14},
])
def test_bad_mapping_cannot_shift_a_model_onto_another_worker(hub, reporter, bad):
    now = int(time.time())
    reporter.live_sessions = lambda: [worker(i, IP[MAIN], raw_connected_at=now) for i in [3, 5]]
    usage = reporter.node_report(include_users=True)['usage']
    usage['users']['alice']['session_details'][f'5:{now}'].update(bad)
    assert hub.normalize_usage(usage, now)['users']['alice']['session_details'] == {}


def test_read_only_lookup_uses_exact_username_and_worker(reporter):
    t = reporter
    now = int(time.time())
    with sqlite3.connect(t.DB) as db:
        t.ensure_tables(db)
        db.execute("INSERT INTO active_devices VALUES ('15','alice',?,'SM-S948B','Android','')", (now-10,))
    stat = t.DB.stat().st_mtime_ns
    live = worker(15, IP[MAIN], raw_connected_at=now-10)
    assert t.session_detail(live)['model'] == 'SM-S948B'
    assert t.session_detail(dict(live, Username='bob'))['model'] == ''
    assert t.session_detail(dict(live, raw_connected_at=now))['model'] == ''
    assert t.DB.stat().st_mtime_ns == stat
