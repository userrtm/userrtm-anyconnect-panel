"""Session traffic belongs to the actual ingress and the observed device only."""
import json
import sqlite3
import time
from contextlib import closing

from test_gateway_metrics import inventory, session
from test_presence36 import sample
from test_tunnel_policy import IP, MAIN, ONE, TWO, customer, hub, installed


def test_tunnel_bytes_follow_actual_workers_and_live_device_hook(hub):
    h = hub
    now = int(time.time())
    db = h.META.with_name('traffic.db')
    with closing(sqlite3.connect(db)) as con:
        con.execute('CREATE TABLE IF NOT EXISTS active_devices(session_id TEXT PRIMARY KEY, username TEXT, '
                    'connected_at INTEGER, model TEXT, platform TEXT, agent TEXT)')
        con.executemany('INSERT INTO active_devices VALUES (?, ?, ?, ?, ?, ?)', [
            ('1', 'alice', now, 'PhoneOne', 'Android', 'private-agent'),
            ('2', 'alice', now - 60, 'OldDevice', 'iOS', 'secret'),
            ('3', 'someone', now, 'AnotherCustomer', 'Android', 'private-agent'),
        ])
        con.commit()
    inventory(h, [
        session('alice', IP[ONE], TWO, ID=1, raw_connected_at=now, RX='0', TX='3456',
                **{'DTLS cipher': 'AES-GCM'}),
        session('alice', IP[TWO], ONE, ID=2, raw_connected_at=now, RX=13, TX=400,
                **{'Device Type': 'Tablet2', 'User-Agent': 'secret-agent', 'TLS cipher': 'AES'}),
        session('alice', IP[TWO], ID=3, raw_connected_at=now, RX=2, TX=200),
        session('alice', IP[MAIN], TWO, ID=4, RX=9999, TX=2000),
        session('alice', 'unknown', ONE, ID=5, RX=8888, TX=2000),
        session('alice', IP[ONE], ID=6, RX=7777, TX=2000, State='pre-auth'),
    ])
    before = db.read_bytes()
    complete, rows = sample(h)
    assert not complete
    first = rows[ONE]['details']['alice']
    assert first['session_traffic'] == {'upload': 0, 'download': 3456, 'measured': 1}
    assert first['devices'] == [{'connected_at': now, 'model': 'PhoneOne', 'platform': 'Android',
                                'transport': 'DTLS', 'upload': 0, 'download': 3456}]
    second = rows[TWO]['details']['alice']
    assert second['session_traffic'] == {'upload': 15, 'download': 600, 'measured': 2}
    assert second['devices'][0]['model'] == 'Tablet2' and second['devices'][0]['transport'] == 'TLS'
    assert 'model' not in second['devices'][1]
    result = json.dumps(rows)
    for private in ['private-agent', 'secret', 'OldDevice', 'AnotherCustomer', 'AES',
                    'session_id', 'ingress', *IP.values()]:
        assert private not in result
    assert h.run.call_count == 1 and db.read_bytes() == before


def test_unreadable_counters_are_not_fabricated_and_untimed_users_have_no_old_model(hub):
    inventory(hub, [
        session('alice', IP[ONE], ID=1, RX=1, TX='2'),
        session('alice', IP[ONE], ID=2, RX='?', TX=-1, **{'Device Platform': 'iOS'}),
        session('alice', IP[TWO], ID=3, RX=True, TX=None, **{'Device Platform': 'Android'}),
    ])
    _, servers = sample(hub)
    info = servers[ONE]['details']['alice']
    assert info['session_traffic'] == {'upload': 1, 'download': 2, 'measured': 1}
    assert info['devices'][1] == {'platform': 'iOS'}
    assert servers[TWO]['details']['alice'] == {'devices': [{'platform': 'Android'}]}
