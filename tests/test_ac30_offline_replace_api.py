"""Authenticated admin handoff, anti-replay, and late agent contact."""
import json
from unittest.mock import Mock

import pytest

from test_ac30_offline_replace import (
    apply, card, fleet, gated, installed, offline, panel, preview, rejected, snapshot, stage
)
from test_diagnostics37 import BASE, HEADERS, login, web


ID = 'a' * 24
URI = f'/api/nodes/{ID}/setup'
BODY = {'action': 'apply_offline', 'change_id': 'b' * 24, 'offline_revision': 'c' * 64}


def test_only_authenticated_https_admin_can_confirm(web):
    admin = login(web)
    visitor = login(web, name=None)
    assert visitor.post(URI, base_url=BASE, headers=HEADERS, json=BODY).status_code == 401
    assert admin.post(URI, base_url=BASE, json=BODY).status_code == 400
    assert admin.post(URI, base_url='http://panel.example.test', headers=HEADERS, json=BODY).status_code == 403
    assert admin.post(URI+'?force=1', base_url=BASE, headers=HEADERS, json=BODY).status_code == 400
    twice = json.dumps(BODY)[:-1] + ', "action": "apply_offline"}'
    assert admin.post(URI, base_url=BASE, headers=HEADERS, data=twice, content_type='application/json').status_code == 400
    web.helper.assert_not_called()
    web.helper.return_value = {'applied': True}
    assert admin.post(URI, base_url=BASE, headers=HEADERS, json=BODY).json == {'applied': True}
    web.helper.assert_called_once_with({'op':'node_setup', 'id':ID, **BODY})


@pytest.mark.parametrize('bad', [
    {'change_id':False}, {'change_id':'*'*24}, {'offline_revision':True}, {'offline_revision':'0'*63},
    {'offline_revision':'X'*64}, {'action':'cancel'}, {'action':'address'}, {'action':'apply'},
    {'ip':'1.1.1.1'}, {'host':'another.example.test'}, {'_verified_change':'forged'}, {'force':True},
    {'action':None}, {'node_revision':'f'*64}, {'change_id':None}, {'offline_revision':None}
])
def test_no_mixed_or_partial_requests(web, bad):
    body = {k:v for k,v in {**BODY,**bad}.items() if v is not None}
    assert login(web).post(URI, base_url=BASE, headers=HEADERS, json=body).status_code == 400
    web.helper.assert_not_called()


def test_audit_has_action_and_id_only(web, monkeypatch):
    save = Mock()
    monkeypatch.setattr(web,'write_activity',save)
    web.record_event(dict(op='node_setup',id=ID,**BODY))
    save.assert_called_once_with(web.EVENT_LABELS['node_setup'], ID+' · apply_offline')


@pytest.mark.parametrize('op', ['node_admission','node_usage'])
def test_offline_agent_contact_even_with_rejected_ticket_invalidates_approval(offline,op):
    ctx = offline
    stage(ctx, 120)
    request = preview(ctx)
    old = ctx.h.load_nodes()['nodes'][ctx.old.id]['last_seen']
    before = snapshot(ctx)
    values = ({'usage':dict(sample_time=1,available=True,users={},usage_ticket='0'*32)}
              if op == 'node_usage' else {'admission':{'event':'connect','username':'no-such-user'}})
    assert panel(ctx.h,op,key='invalid',**values) is None
    assert snapshot(ctx) == before
    result = panel(ctx.h,op,key=ctx.old.key,**values)
    assert result in ({'allowed':False},{'received':False})
    assert ctx.h.load_nodes()['nodes'][ctx.old.id]['last_seen'] == old
    assert snapshot(ctx)[1:] == before[1:]
    assert 'offline_revision' not in card(ctx)['change']
    rejected(ctx,request)
    ctx.now += 66
    assert panel(ctx.h,'sync_node',key=ctx.key,**ctx.health)['staged']
    assert request != preview(ctx)
    rejected(ctx,request)
    assert apply(ctx,preview(ctx))['applied']


def test_fresh_identity_must_be_reviewed_even_if_same_name_and_ip(offline):
    ctx=offline
    stage(ctx)
    old=preview(ctx)
    registry=ctx.h.load_nodes()
    registry['nodes'][ctx.old.id]['name']='Updated'
    ctx.h.save_nodes(registry)
    rejected(ctx,old)
    assert old != preview(ctx)
    assert apply(ctx,preview(ctx))['applied']
