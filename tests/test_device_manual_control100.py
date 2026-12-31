"""Approval boundaries and bounded automatic monitoring on a synthetic server."""
import json
from types import SimpleNamespace
import pytest

from test_device_idle_plan99 import plan, installed
from test_diagnostics37 import web, login, HEADERS, BASE


@pytest.mark.parametrize('action', ['now','preview'])
def test_manual_api_is_private_and_strict(web, action):
    url = '/api/users/sam/device-login'
    valid = dict(action=action, expected_profile='P'*43, targets='9'*64, index=2)
    if action == 'now':
        valid.update(sessions=1, interrupt=True, proof='a'*64, sampled=1710000000)
    c = login(web)
    def send(payload):
        return c.post(url, json=payload, base_url=BASE, headers=HEADERS)
    assert login(web, name=None).post(url, json=valid, base_url=BASE, headers=HEADERS).status_code == 401
    assert c.post(url, json=valid, base_url=BASE).status_code == 400
    assert c.post(url, json=valid, base_url=BASE.replace('https:', 'http:'), headers=HEADERS).status_code in (401,403)
    assert c.post(url + '?force=1', json=valid, base_url=BASE, headers=HEADERS).status_code == 400
    invalid = [dict(index=v) for v in (None, '0', True, -1, 33, 1.0, [])]
    invalid += [dict(force=True),dict(targets='a'*65),dict(proof=''),dict(expected_profile='')]
    if action == 'now':
        invalid += [dict(sessions=v) for v in (0,-1,None,1.0,True,1000001)]
        invalid += [dict(interrupt=v) for v in (False,1,None,'true')]
        invalid += [dict(sampled=True),dict(sampled=0),dict(proof='x'*64)]
    for changes in invalid:
        assert send(dict(valid, **changes)).status_code == 400
    for field in valid:
        assert send({k:v for k,v in valid.items() if k != field}).status_code == 400
        raw = json.dumps(valid)[:-1] + ',' + json.dumps({field:valid[field]})[1:]
        assert c.post(url, data=raw, content_type='application/json', base_url=BASE, headers=HEADERS).status_code == 400
    web.helper.assert_not_called()
    web.helper.return_value = {'sessions':1}
    response = send(valid)
    assert response.status_code == 200 and 'no-store' in response.headers['Cache-Control']
    web.helper.assert_called_once_with(dict(username='sam', op='device_'+action,
                                        **{k:v for k,v in valid.items() if k != 'action'}))


def test_watcher_stops_with_plan_and_never_acts_on_busy_gateway(plan):
    h = plan
    calls = []
    h.run = lambda args, **kw: calls.append(args) or SimpleNamespace(returncode=0)
    h.enable_local_watcher()
    assert not calls
    approved = h.approve()
    job = h._activation_read()
    h.enable_local_watcher()
    assert len(calls) == 1 and calls[0][-2:] == ['--device-watch',job['id']]
    assert '--property=RuntimeMaxSec=86400' in calls[0]
    ticks = []
    h._local_activation_idle = lambda: len(ticks) == 2
    def advance(delay):
        assert delay == 10 and len(ticks) < 3
        ticks.append(delay)
        if len(ticks) == 3:
            h.request('unschedule',targets=approved['targets'])
    h.time.sleep = advance
    h.watch_local_activation('bad')
    h.watch_local_activation('b'*32)
    assert not h.started and not ticks
    h.watch_local_activation(job['id'])
    assert h.started == [job['id']] and len(ticks) == 3
    assert not h._activation_read()
    h.approve()
    h.watch_local_activation(job['id'])
    assert len(h.started) == 1


@pytest.mark.parametrize('case',['invalid','negative','empty','missing','oversize','symlink','late'])
def test_manual_record_cannot_relax_existing_idle_consent(plan, case):
    h = plan
    h.approve()
    job = h._activation_read()
    inventory = dict(count=1, stamp='b'*64)
    item = job['manual'] = dict(inventory=inventory, key='local', single=False, sent=False, until=h.now+90)
    if case == 'invalid':
        item['sent'] = 1
    elif case == 'negative':
        inventory['count'] = -1
    elif case == 'empty':
        inventory['stamp'] = ''
    elif case == 'missing':
        del item['single']
    elif case == 'oversize':
        inventory['count'] = 10**20
    elif case == 'late':
        item['until'] = h.now+91
    h._activation_write(job)
    if case == 'symlink':
        h._activation_file().unlink()
        h._activation_file().symlink_to(h.CONFIG)
    h.service_local_activation()
    h.service_local_activation(expected_id=job['id'],manual=True)
    assert not h.started
