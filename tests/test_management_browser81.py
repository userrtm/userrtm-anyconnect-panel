"""Offline v1.8.81 customer actions in Chromium, using the real panel and synthetic accounts."""

import re
import time

from test_ui_browser import BASE, LABELS, browser, dashboard, fits, panel, pw


def click(page, action):
    page.locator(f'#management81 [data-m81="{action}"]').first.click()


def open_tools(page):
    page.click('#management81-open')
    pw.expect(page.locator('#management81')).to_be_visible()


def assert_layout(page):
    fits(page)
    assert page.evaluate("""() => {
        const nodes = document.querySelectorAll('#management81,#management81 nav,#m81-body,#m81-actions,#m81-list');
        return [...nodes].every(e=>e.scrollWidth<=e.clientWidth+1);
    }""")


def setup(page, *, conflict=False):
    commands = []
    job_id, ticket, trash_id = '9'*32, 'f'*64, '8'*32
    now = int(time.time())
    history = []
    trash = [dict(id=trash_id, username='Gone', at=now, max_same_clients=2, expires_at=now+86400),
             dict(id='7'*32, username='Reused', at=now, blocked=True, max_same_clients=1, expires_at=None)]

    def respond(route):
        req = route.request
        assert req.method == 'POST' and req.headers['x-csrf-token'] == 'mock'
        body = req.post_data_json
        commands.append(body)
        action = body['action']
        if action == 'overview':
            return route.fulfill(json={'history': history, 'trash': trash})
        if action in ('restore', 'purge'):
            assert body['id'] == trash_id
            trash.pop(0)
            return route.fulfill(json={'message': 'ok'})
        assert action in ('preview', 'apply')
        kind = body['kind']
        if kind == 'undo':
            assert body['id'] == job_id
            rows = [dict(username=r['username'], before=r['after'], after=r['before'], result='ready')
                    for r in history[0]['rows'] if r['result'] == 'applied']
        else:
            assert 1 <= len(body['members']) <= 100
            rows = []
            for item in body['members']:
                assert set(item) == {'username', 'profile_token'}
                before = dict(status='active', expires_at=now+86400, max_same_clients=3,
                              group='<i>name</i>', dealer='Dealer 1')
                after = before.copy()
                if kind in ('group', 'dealer'):
                    after[kind] = body['value']
                elif kind == 'limit':
                    after['max_same_clients'] = body['value']
                elif kind == 'extend':
                    after['expires_at'] += body['value'] * 86400
                else:
                    assert kind in ('pause', 'resume') and 'value' not in body
                    after['status'] = 'disabled' if kind == 'pause' else 'active'
                result = 'limit_busy' if kind == 'limit' and item['username'] == 'member00' else 'ready'
                rows.append(dict(username=item['username'], result=result, before=before, after=after))
        if action == 'preview':
            return route.fulfill(json={'ticket': ticket, 'rows': rows})
        assert body['ticket'] == ticket
        assert commands[-2] == {**{k: v for k, v in body.items() if k != 'ticket'}, 'action': 'preview'}
        if conflict:
            return route.fulfill(status=409, json={'code': 'management_changed', 'error': 'management_changed'})
        for row in rows:
            if row['result'] == 'ready':
                row['result'] = 'applied'
        job = dict(kind=kind, id=job_id, at=now, rows=rows, undoable=kind!='undo')
        history.insert(0, job)
        return route.fulfill(json={**job, 'sessions_pending': kind=='pause'})

    page.route(BASE + '/api/management81', respond)
    dashboard(page)
    return commands


def test_all_languages_tabs_and_pricing(panel):
    page, _ = panel
    commands = setup(page)
    headings = set()
    for lang in LABELS:
        page.evaluate('lang=>{language=lang; applyLanguage()}', lang)
        open_tools(page)
        headings.add(page.inner_text('#m81-title'))
        assert_layout(page)
        click(page, 'groups')
        assert_layout(page)
        click(page, 'money')
        assert_layout(page)
        pw.expect(page.locator('[data-bill=due] b')).to_have_text(re.compile(r'^66[.,]67 TMT$'))
        page.fill('#m81-paid', '10,55')
        pw.expect(page.locator('[data-bill=due] b')).to_contain_text('56')
        page.fill('#m81-proposed','0')
        page.fill('#m81-paid','0')
        pw.expect(page.locator('[data-bill=refund] b')).to_contain_text('100')
        page.fill('#m81-left','31')
        pw.expect(page.locator('[data-bill]')).to_have_count(0)
        page.fill('#m81-left','0')
        pw.expect(page.locator('[data-bill=due] b')).to_contain_text('0')
        click(page, 'history')
        pw.expect(page.locator('#m81-list')).to_be_visible()
        assert_layout(page)
        click(page, 'trash')
        pw.expect(page.locator('[data-m81=restore]')).to_have_count(1)
        assert_layout(page)
        click(page, 'close')
    assert len(headings) == len(LABELS)
    assert all(c == {'action':'overview'} for c in commands)


def test_preview_preserves_reference_history_undo_and_confirmation(panel):
    page, _ = panel
    commands = setup(page)
    open_tools(page)
    page.select_option('#m81-kind', 'pause')
    page.locator('#m81-list input').first.check()
    page.click('#m81-pager button:last-child')
    page.locator('#m81-list input').first.check()
    click(page, 'picked')
    pw.expect(page.locator('#m81-list input:checked')).to_have_count(2)
    click(page, 'review')
    pw.expect(page.locator('#m81-review .m81-result')).to_have_count(2)
    assert_layout(page)
    assert commands == [dict(action='preview', kind='pause',
                             members=[dict(username=f'member{i:02d}', profile_token=f'{i:043d}') for i in [0,10]])]
    assert not page.locator('#management81').evaluate('(dlg)=>dlg.innerHTML.includes("0".repeat(43))')
    assert page.is_visible('#management81 .notice.warning')
    click(page, 'apply')
    pw.expect(page.locator('#m81-results .m81-result')).to_have_count(2)
    assert page.is_visible('#management81 .notice.warning')
    click(page, 'records')
    page.fill('#m81-search','member10')
    page.click('#m81-list summary')
    pw.expect(page.locator('#m81-list .m81-result')).to_have_count(1)
    click(page, 'undo')
    pw.expect(page.locator('#m81-review .m81-result')).to_have_count(2)
    assert commands[-1] == dict(action='preview', kind='undo', id='9'*32)
    assert_layout(page)
    click(page, 'apply')
    pw.expect(page.locator('#m81-results')).to_be_visible()
    assert [c['kind'] for c in commands if c['action']=='apply'] == ['pause','undo']


def test_groups_dealer_limits_and_stale_review(panel):
    page, _ = panel
    commands = setup(page, conflict=True)
    page.evaluate("""() => {cachedState.users[0].group='<i>name</i>'; cachedState.users[0].dealer='Dealer 1'}""")
    open_tools(page)
    click(page, 'groups')
    page.fill('#m81-search','<i>')
    pw.expect(page.locator('#m81-list i')).to_have_count(0)
    page.click('#m81-list button')
    pw.expect(page.locator('#m81-list input')).to_have_count(1)
    click(page, 'selectAll')
    page.fill('#m81-value', '<b>New</b>')
    click(page,'review')
    pw.expect(page.locator('#m81-review')).to_contain_text('<i>name</i> → <b>New</b>')
    pw.expect(page.locator('#m81-review i')).to_have_count(0)
    click(page, 'back')
    page.select_option('#m81-kind','dealer')
    page.check('#m81-remove')
    click(page, 'review')
    pw.expect(page.locator('#m81-review')).to_be_visible()
    assert commands[-1]['value'] == '' and commands[-1]['kind']=='dealer'
    click(page, 'back')
    page.select_option('#m81-kind','limit')
    page.fill('#m81-value','2')
    click(page, 'review')
    pw.expect(page.locator('#m81-review')).to_be_visible()
    pw.expect(page.locator('[data-m81=apply]')).to_have_count(0)
    click(page, 'back')
    page.select_option('#m81-kind','resume')
    click(page, 'review')
    click(page, 'apply')
    pw.expect(page.locator('#m81-alert')).to_contain_text('Yenile')
    pw.expect(page.locator('[data-m81=apply]')).to_be_disabled()
    assert [c['kind'] for c in commands if c['action']=='apply']==['resume']


def test_trash_confirm_and_password_does_not_persist(panel):
    page, _ = panel
    commands = setup(page)
    open_tools(page)
    click(page,'trash')
    click(page,'purge')
    click(page,'back')
    click(page,'restore')
    assert_layout(page)
    assert all(c['action']=='overview' for c in commands)
    page.fill('#m81-password','synthetic-password')
    click(page,'confirm')
    pw.expect(page.locator('#m81-list')).to_contain_text('Reused')
    assert [c for c in commands if c['action']!='overview']==[
        {'action':'restore','id':'8'*32,'password':'synthetic-password'}]
    assert page.evaluate("""() => ![document.body.innerHTML, JSON.stringify(localStorage),
                              JSON.stringify(sessionStorage)].join('').includes('synthetic-password')""")


def test_100_account_batch_limit_and_pagination(panel):
    page, _ = panel
    commands = setup(page)
    page.evaluate("""() => {
        cachedState.users=Array.from({length:101},(_,i)=>({username:'user'+i,profile_token:String(i).padStart(43,'0'),
            status:'active',max_same_clients:1,group:i<100?'Group 1':'Group 2'}));
    }""")
    open_tools(page)
    pw.expect(page.locator('[data-m81=selectAll]')).to_be_disabled()
    page.fill('#m81-search','Group 1')
    click(page,'selectAll')
    page.fill('#m81-search','Group 2')
    pw.expect(page.locator('#m81-list input')).to_be_disabled()
    page.fill('#m81-value','15')
    click(page,'review')
    pw.expect(page.locator('#m81-review .m81-result')).to_have_count(100)
    assert_layout(page)
    click(page,'apply')
    pw.expect(page.locator('#m81-results .m81-result')).to_have_count(100)
    assert [len(c['members']) for c in commands] == [100,100]
    assert all(c['value']==15 and c['kind']=='extend' for c in commands)
