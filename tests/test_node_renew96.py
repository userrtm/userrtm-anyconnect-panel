"""One reviewed reissue, one registration, same customer assignments."""
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest

from test_ac30_offline_replace import (
    HOST, apply, card, fleet, gated, installed, offline, panel, preview, snapshot,
)
from test_diagnostics37 import BASE, HEADERS, login, web
from test_node_setup74 import IP, exchange, healthy, setup


def renew(ctx, ticket, **values):
    return setup(ctx.h, ctx.old, 'renew_replace', change_id=ticket['change']['id'], **values)


def ready(ctx, ticket):
    key = exchange(ctx.h, ticket)['key']
    staged = panel(ctx.h, 'sync_node', key=key)
    assert staged['accounts'] == {} and staged['staged']
    check = healthy(HOST, staged['revision'])
    assert panel(ctx.h, 'sync_node', key=key, **check)['accounts'] == {}
    return key, check


@pytest.mark.parametrize('operation', ['address', 'replace'])
def test_reissue_on_same_node_keeps_accounts_and_old_key_until_verified(offline, operation):
    ctx = offline
    ctx.now += 70
    first = setup(ctx.h, ctx.old, operation, host=HOST, ip=IP)
    before = snapshot(ctx)
    ticket = renew(ctx, first)
    current = ticket['change']
    assert snapshot(ctx)[1:] == before[1:]
    assert current['id'] != first['change']['id']
    assert (current['action'], current['host'], current['ip']) == ('replace', HOST, IP)
    assert current['status'] == 'waiting'
    assert ticket['code'].startswith('N1-' + ctx.old.id + '.')
    if operation == 'replace':
        assert exchange(ctx.h, first, preflight=True) is None
        assert exchange(ctx.h, first) is None
    with pytest.raises(ValueError, match='node_setup_stale'):
        renew(ctx, first)
    assert ctx.h.authenticated_node(ctx.h.load_nodes()['nodes'], ctx.old.key)
    key, _ = ready(ctx, ticket)
    assert exchange(ctx.h, ticket) is None
    assert apply(ctx, preview(ctx))['applied']
    assert panel(ctx.h, 'sync_node', key=ctx.old.key) is None
    assert set(panel(ctx.h, 'sync_node', key=key)['accounts']) == {'alice'}
    assert ctx.h.load_meta()['users']['alice']['nodes'] == [ctx.old.id]


def test_reissue_is_atomic_on_storage_error(offline, monkeypatch):
    ctx = offline
    first = setup(ctx.h, ctx.old, 'replace', host=HOST, ip=IP)
    before = snapshot(ctx)
    with monkeypatch.context() as m:
        def failed(_):
            raise OSError('disk full')
        m.setattr(ctx.h, 'save_nodes', failed)
        with pytest.raises(OSError):
            renew(ctx, first)
    assert snapshot(ctx) == before
    assert exchange(ctx.h, first)['staged']


def test_reissue_exchanged_ticket_only_after_expiry(offline):
    ctx = offline
    ticket = setup(ctx.h, ctx.old, 'replace', host=HOST, ip=IP)
    key, _ = ready(ctx, ticket)
    before = snapshot(ctx)
    with pytest.raises(ValueError, match='node_setup_stale'):
        renew(ctx, ticket)
    assert snapshot(ctx) == before
    ctx.now = card(ctx)['change']['expires_at']
    fresh = renew(ctx, ticket)
    assert panel(ctx.h, 'sync_node', key=key) is None
    assert exchange(ctx.h, fresh)['staged']


def test_wrong_domain_and_cancelled_requests_cannot_be_reissued(offline):
    ctx = offline
    first = setup(ctx.h, ctx.old, 'address', host='other.example.test', ip=IP)
    with pytest.raises(ValueError, match='node_setup_stale'):
        renew(ctx, first)
    assert setup(ctx.h, ctx.old, 'cancel', change_id=first['change']['id'])['cancelled']
    with pytest.raises(ValueError, match='node_setup_stale'):
        renew(ctx, first)


def test_late_old_contact_survives_cancellation_and_reissue(offline):
    ctx = offline
    ctx.now += 60
    ticket = setup(ctx.h, ctx.old, 'replace', host=HOST, ip=IP)
    assert not panel(ctx.h, 'node_admission', key=ctx.old.key, admission={})['allowed']
    setup(ctx.h, ctx.old, 'cancel', change_id=ticket['change']['id'])
    ctx.now += 6
    wrong = setup(ctx.h, ctx.old, 'address', host=HOST, ip=IP)
    fresh = renew(ctx, wrong)
    key, check = ready(ctx, fresh)
    assert 'offline_revision' not in card(ctx)['change']
    ctx.now += 60
    assert panel(ctx.h, 'sync_node', key=key, **check)['staged']
    assert apply(ctx, preview(ctx))['applied']


def test_exchange_and_renew_mutually_exclusive(offline):
    ctx = offline
    first = setup(ctx.h, ctx.old, 'replace', host=HOST, ip=IP)
    start = Barrier(2)

    def issue():
        start.wait(timeout=5)
        try:
            return renew(ctx, first)
        except ValueError as exc:
            assert str(exc) == 'node_setup_stale'
            return None

    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(issue)
        start.wait(timeout=5)
        registered = exchange(ctx.h, first)
        fresh = future.result(timeout=5)
    assert bool(registered) != bool(fresh)
    actual = registered or exchange(ctx.h, fresh)
    assert panel(ctx.h, 'sync_node', key=actual['key'])['staged']
    assert exchange(ctx.h, first) is None


@pytest.mark.parametrize('extra', [
    {'change_id': None}, {'change_id': 'a'*23}, {'ip': IP}, {'host': HOST},
    {'offline_revision': 'a'*64}, {'node_revision': 'a'*64}, {'scope': 'ip'},
])
def test_reissue_may_not_override_server_intent(web, offline, extra):
    ctx = offline
    first = setup(ctx.h, ctx.old, 'replace', host=HOST, ip=IP)
    body = dict(action='renew_replace', change_id=first['change']['id'])
    body.update(extra)
    response = login(web).post(f'/api/nodes/{ctx.old.id}/setup', json=body, base_url=BASE, headers=HEADERS)
    assert response.status_code == 400
    web.helper.assert_not_called()
    with pytest.raises(ValueError):
        panel(ctx.h, 'node_setup', id=ctx.old.id, **body)
    assert exchange(ctx.h, first)['staged']


def test_authenticated_admin_can_reissue_but_not_replay(web, offline):
    ctx = offline
    ticket = setup(ctx.h, ctx.old, 'replace', host=HOST, ip=IP)
    web.helper = ctx.h.locked_action
    url = f'/api/nodes/{ctx.old.id}/setup'
    body = dict(action='renew_replace', change_id=ticket['change']['id'])
    assert login(web, name=None).post(url, base_url=BASE, headers=HEADERS, json=body).status_code == 401
    admin = login(web)
    assert admin.post(url, base_url=BASE, json=body).status_code == 400
    response = admin.post(url, base_url=BASE, headers=HEADERS, json=body)
    assert response.status_code == 200 and 'no-store' in response.headers['Cache-Control']
    assert admin.post(url, base_url=BASE, headers=HEADERS, json=body).status_code in (400, 409)
    assert exchange(ctx.h, ticket) is None
    assert exchange(ctx.h, response.json)['staged']


def test_cancelled_setup_then_ip_correction_preserves_every_account(web, offline):
    """Simulate a cancelled, already paired replacement followed by a mistaken IP-only request."""
    ctx = offline
    h = ctx.h
    meta = h.load_meta()
    with h.PASSWD.open('a') as out:
        for i in range(41):
            name = f'client{i:03d}'
            out.write(f'{name}:*:$6$example$account{i}\n')
            meta['users'][name] = dict(nodes=[ctx.old.id], status='active',
                                       expires_at=ctx.now+7200, max_same_clients=1+i%3)
    h.save_meta(meta)
    before, _ = h.node_accounts(ctx.old.id)
    assert len(before) == card(ctx)['count'] == 42
    ctx.now += 70
    web.helper = h.locked_action
    admin = login(web)
    agent = web.app.test_client()

    def post(action, **body):
        response = admin.post(f'/api/nodes/{ctx.old.id}/setup', json=dict(action=action, **body),
                              base_url=BASE, headers=HEADERS)
        assert response.status_code == 200
        return response.json

    def request(endpoint, key, status=200, **body):
        response = agent.post('/api/nodes/'+endpoint, headers={'Authorization': 'Bearer '+key},
                              base_url=BASE, json=body)
        assert response.status_code == status
        return response.json

    original = post('replace', host=HOST, ip=IP)
    used = original['code'][3:]
    paired = request('enroll', used)['key']
    assert request('sync', paired)['staged']
    assert post('cancel', change_id=original['change']['id'])['cancelled']
    wrong = post('address', host=HOST, ip=IP)
    for _ in range(3):
        request('enroll', used, 401, preflight=True)
    request('sync', paired, 401)
    replacement = post('renew_replace', change_id=wrong['change']['id'])
    code = replacement['code'][3:]
    assert request('enroll', code, preflight=True)['host'] == HOST
    key = request('enroll', code)['key']
    request('enroll', code, 401)
    pending = request('sync', key)
    assert pending['accounts'] == {} and pending['staged']
    assert request('sync', key, **healthy(HOST, pending['revision']))['accounts'] == {}
    assert post('apply_offline', **preview(ctx))['applied']
    request('sync', ctx.old.key, 401)
    fresh = request('sync', key)
    assert fresh['accounts'] == {name: list(row) for name, row in before.items()}
    assert card(ctx)['count'] == 42 and card(ctx)['ip'] == IP
    assert set(request('sync', ctx.other.key)['accounts']) == {'bob'}
