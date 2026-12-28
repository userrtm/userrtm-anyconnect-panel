"""Measurements come from real helper code, with isolated node records and a local SQLite database."""
import sqlite3
import time
from unittest.mock import patch

import pytest

from test_tunnel_policy import call, hub, customer, installed
from test_node_access74 import enroll
from test_restore_integration import load_module


def test_node_heartbeat_buckets_and_reset(hub):
    h = hub
    n = enroll(h, 'fleet')
    now = int(time.time())
    def observe(offset, count, slots=100, **extra):
        with patch.object(h.time, 'time', return_value=now + offset):
            call(h, 'sync_node', key=n['key'], checks={'session_limit':slots}, vpn_ready=True,
                 revision=h.load_nodes()['nodes'][n['id']]['revision'], certificate_expires=now+3600,
                 telemetry={'sessions':count}, **extra)
            return call(h,'nodes')['nodes'][0]['capacity']
    assert observe(0, 3)['spare'] is None
    assert observe(60, 25)['spare'] is None
    sample = observe(120, 8)
    assert sample == dict(at=now+120, since=now, limit=100, used=8, peak=25, samples=3, spare=75)
    for i in range(3,10):
        value = observe(i*60, i)
    assert value['peak'] == 9 and value['samples'] <= 6
    assert observe(601, 15, 50)['spare'] is None
    with patch.object(h.time,'time',return_value=now+670):
        assert call(h,'nodes')['nodes'][0]['capacity'] is None
    assert observe(671, 4, 50)['samples'] == 1
    assert observe(680, 1, None) is None
    assert observe(690, 3.5) is None


@pytest.mark.parametrize('bad',[False,True,0,'10',1.2,10**7+1,None,{}])
def test_bad_limit_does_not_invalidate_other_checks(installed, bad):
    _, checks = installed.node_report({'checks': dict(session_limit=bad, nat=True)})
    assert checks == {'nat':True}


def test_missing_changed_or_maintenance_node_cannot_reuse_old_measurements(installed):
    h = installed
    node = dict(host='n',port=443,ip='ipv4',last_seen=600,vpn_ready=True,checks={'session_limit':10})
    for t in (480,540,600):
        h.observe_node_capacity81(node,t,10,12)
    assert h.node_capacity81(node,600)['spare'] == 0
    for extra in ({'host':'other'}, {'ip':'other'}, {'change':{'action':'address'}},
                  {'maintenance':True}, {'usage_pending':True}, {'slot_samples':'broken'}):
        assert h.node_capacity81(dict(node, **extra),600) is None


def test_local_sqlite_gap_limits_and_missing_database(installed, tmp_path):
    h = installed
    h.HEALTH_DB = tmp_path / 'capacity.db'
    assert h.local_capacity81(1000) is None and not h.HEALTH_DB.exists()
    with sqlite3.connect(h.HEALTH_DB) as db:
        db.execute('CREATE TABLE load_history(at,workers,slots,active)')
        db.executemany('INSERT INTO load_history VALUES(?,?,?,?)',
                       [(500,89,100,1),(880,8,100,1),(940,10,100,1),(1000,6,100,1)])
    assert h.local_capacity81(1000)['spare'] == 90
    assert h.local_capacity81(1200) is None
    with sqlite3.connect(h.HEALTH_DB) as db:
        db.execute('UPDATE load_history SET slots=50 WHERE at=1000')
    assert h.local_capacity81(1000)['spare'] is None
    with sqlite3.connect(h.HEALTH_DB) as db:
        db.execute('UPDATE load_history SET active=0 WHERE at=1000')
    assert h.local_capacity81(1000) is None


def test_node_agent_reports_only_explicit_global_limit(installed):
    h = installed
    a = load_module('lab_node81', 'scripts/node-agent.py')
    a.connectivity_tools = lambda: {'vpn_config_limits': h.vpn_config_limits}
    def report(text):
        h.CONFIG.write_text(text)
        return a.report_checks({'port':443}, {'checks':{'routing':True}}).get('session_limit')
    assert report('max-clients = 45\n[vhost:x]\nmax-clients = 10\n') == 45
    for value in ('0','auto','15\nmax-clients = 15'):
        assert report('max-clients = ' + value) is None
