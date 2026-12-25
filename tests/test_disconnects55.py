"""Authenticated customer summaries using real ledger hooks and synthetic system journals."""
import fcntl
import json
import os
import sqlite3
import time
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from test_diagnostics37 import web, login, BASE
from test_restore_integration import installed, load_module, seed

REF = 'p' * 43
URL = '/api/users/alice/disconnects'
HEAD = {'X-Customer-Ref': REF}
REQ = {'op': 'customer_disconnects', 'username': 'alice', 'expected_profile': REF}


def line(reason='DPD timeout', name='alice', rx=5, tx=6, address='10.78.0.2:45974'):
    return f'main[{name}]:{address} user disconnected (reason: {reason}, rx: {rx}, tx: {tx})'


@pytest.fixture
def observed(installed):
    h = installed
    seed(h, 'alice')
    h.now = int(time.time())
    meta = h.load_meta()
    meta['users']['alice'].update(profile_token=REF, created_at=h.now-1200)
    h.save_meta(meta)
    h.sensor = load_module('closes', 'helper/panel-traffic')
    h.sensor.DB = h.META.with_name('traffic.db')
    h.sensor.NODE_CONFIG = h.META.with_name('not-a-node')
    h.messages = []
    def run(args, timeout):
        assert timeout == 1 and args[:3] == ['journalctl', '-u', 'ocserv']
        assert all('alice' not in arg and REF not in arg for arg in args)
        with h.CUSTOMER_LOCK.open('a') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return SimpleNamespace(returncode=0, stdout='\n'.join(
            json.dumps({'MESSAGE': msg, '__REALTIME_TIMESTAMP': str((h.now - age)*1000000)})
            for age, msg in h.messages))
    h.run = run
    return h


def disconnect(h, age=0, rx=5, tx=6, seconds=100):
    with patch.object(h.sensor, 'time', SimpleNamespace(time=lambda:h.now-age)), patch.dict(
            os.environ, clear=True, USERNAME='alice', REASON='disconnect', ID='62',
            STATS_DURATION=str(seconds), STATS_BYTES_IN=str(rx), STATS_BYTES_OUT=str(tx)):
        h.sensor.save_session()


@pytest.mark.parametrize('message,code', [
    ('user disconnected','user'), ('anyconnect client disconnected','reconnect'), ('idle timeout','idle'),
    ('session timeout','timeout'), ('server disconnected','shutdown'), ('DPD timeout','network'),
    ('unspecified error','error'), ('unknown (88)','unknown'), ('unspecified','unknown')])
def test_local_hook_correlates_with_sanitized_journal(observed, message, code):
    h = observed
    disconnect(h)
    h.messages = [(0,line(message, 'vhost:vpn.example.test: alice', address='[2001:db8::1]:37102'))]
    result = h.locked_action(REQ)
    assert result == {'available': True, 'events':[{'at':h.now,'duration':100,'reason':code}]}
    assert 'alice' not in json.dumps(result)
    with sqlite3.connect(h.sensor.DB) as db:
        assert db.execute('SELECT up,down FROM usage').fetchone() == (5,6)
    h.validate_backup_database(h.sensor.DB, panel=False)


def test_age_profile_and_message_boundaries(observed):
    h = observed
    h.messages = [(1201, line()),(5, line(name='alice2')), (6,line(name='ALICE')), (4,line(name='vhost:alice: bob')),
                  (2, 'client ' + line()),(3,line()+' password=example'),(9,line('TCP health probe')),
                  (11,line()+'\n'+line()),(40,line('idle timeout')), (30, line())]
    assert h.locked_action(REQ)['events'] == [{'at':h.now-30, 'duration':None, 'reason':'network'},
                                             {'at':h.now-40, 'duration':None, 'reason':'idle'}]
    h.run = lambda *a, **k: pytest.fail('must not inspect journal')
    with pytest.raises(ValueError,match='Customer changed'):
        h.locked_action(dict(REQ,expected_profile='j'*43))
    with pytest.raises(ValueError):
        h.locked_action(dict(REQ,username='bob!'))
    with pytest.raises(ValueError):
        h.locked_action({k:v for k,v in REQ.items() if k != 'expected_profile'})


def test_journal_read_cannot_cross_account_replacement(observed):
    h = observed
    h.messages = [(1,line())]
    run = h.run
    def changed(*args, **kwargs):
        meta = h.load_meta()
        meta['users']['alice']['profile_token'] = 'm'*43
        h.save_meta(meta)
        return run(*args, **kwargs)
    h.run = changed
    with pytest.raises(ValueError, match='Customer changed'):
        h.locked_action(REQ)


def test_unknown_when_absent_or_ambiguous_never_invents_drop(observed):
    h = observed
    disconnect(h)
    h.messages = [(2,line('server disconnected')), (1,line('DPD timeout'))]
    assert h.locked_action(REQ)['events'] == [{'at':h.now,'duration':100,'reason':'unknown'}]
    h.messages = [(1, line('server disconnected',rx=9))]
    assert h.locked_action(REQ)['events'][0]['reason'] == 'unknown'
    h.run = lambda *a, **k: SimpleNamespace(returncode=1,stdout='')
    assert h.locked_action(REQ)['events'][0]['reason'] == 'unknown'
    h.reset_local_customer_usage('alice')
    assert h.locked_action(REQ) == {'available':False,'events':[]}


def test_bounded_even_when_ledger_is_busy_or_missing_evidence(observed):
    h = observed
    for ix in range(10):
        disconnect(h, age=99-ix,rx=ix,seconds=ix)
    with sqlite3.connect(h.sensor.DB) as db:
        assert db.execute('SELECT count(*) FROM recent_closes').fetchone()[0] == 5
    assert [r['duration'] for r in h.locked_action(REQ)['events']] == [9,8,7,6,5]
    h.reset_local_customer_usage('alice')
    disconnect(h, age=0, seconds=9999)
    assert h.locked_action(REQ)['events'] == []
    with sqlite3.connect(h.sensor.DB) as db:
        assert db.execute('SELECT count(*) FROM recent_closes').fetchone()[0] == 0


def test_optional_history_failure_never_loses_bytes(observed):
    h = observed
    with patch.object(h.sensor,'remember_close',side_effect=sqlite3.OperationalError('busy')):
        disconnect(h)
    with sqlite3.connect(h.sensor.DB) as db:
        assert db.execute('SELECT up,down FROM usage').fetchone() == (5,6)


def test_only_authenticated_admin_with_current_reference(web, observed):
    h = observed
    h.messages = [(5,line())]
    client = login(web)
    assert login(web,name=None).get(URL,base_url=BASE,headers=HEAD).status_code == 401
    assert client.get(URL,base_url=BASE.replace('https','http'),headers=HEAD).status_code == 403
    assert client.get(URL,base_url=BASE).status_code == 400
    assert client.get(URL+'?ref='+REF,base_url=BASE,headers=HEAD).status_code == 400
    assert client.get(URL,base_url=BASE,headers={'X-Customer-Ref': 'x'*129}).status_code == 400
    web.helper.assert_not_called()
    web.helper.side_effect = h.locked_action
    assert client.get(URL,base_url=BASE,headers={'X-Customer-Ref':'x'*43}).status_code == 409
    res = client.get(URL,base_url=BASE,headers=HEAD)
    assert res.status_code == 200 and res.json['events'][0]['reason']=='network'
    assert all(value not in res.data for value in (b'10.78', b'alice', REF.encode(), b'45974'))
    assert 'no-store' in res.headers['Cache-Control']
