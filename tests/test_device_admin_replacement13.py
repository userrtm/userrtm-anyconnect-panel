"""V14 and V15 admin inventory separates Userrtm certificates from concurrent sessions."""
import json
import time
from types import SimpleNamespace

import pytest

from test_diagnostics37 import BASE, HEADERS, login, web
from test_ui_browser import LABELS, browser, dashboard, fits, panel, pw, render


PROFILE = 'P' * 43
CODE = '01234567'
URI = '**/api/users/*/device-login'


def test_legacy_admin_grants_rejected_and_inventory_pinned_and_private(web):
    uri = '/api/users/Userrtm/device-login'
    body = dict(action='replace', expected_profile=PROFILE, device_id='a'*40)
    assert login(web, name=None).post(uri, base_url=BASE, headers=HEADERS, json=body).status_code == 401
    client = login(web)
    assert client.post(uri, base_url=BASE, json=body).status_code == 400
    assert client.post(uri, base_url=BASE.replace('https:', 'http:'), headers=HEADERS, json=body).status_code in (401, 403)
    for path in (uri.replace('Userrtm', 'userrtm'), uri.replace('Userrtm', 'sam'), uri+'?action=replace'):
        assert client.post(path, base_url=BASE, headers=HEADERS, json=body).status_code == 400
    for change in (dict(expected_profile=''), dict(device_id='a'*39), dict(device_id=None),
                   dict(device_id='A'*40), dict(replacement_code=CODE), dict(username='Userrtm')):
        assert client.post(uri, base_url=BASE, headers=HEADERS, json={**body, **change}).status_code == 400
    duplicate = json.dumps(body)[:-1] + ', "device_id":"' + 'b'*40 + '"}'
    assert client.post(uri, base_url=BASE, headers=HEADERS, data=duplicate, content_type='application/json').status_code == 400
    web.helper.assert_not_called()
    for request in (body, dict(action='allow', expected_profile=PROFILE), dict(action='cancel', expected_profile=PROFILE)):
        assert client.post(uri, base_url=BASE, headers=HEADERS, json=request).status_code == 400
    web.helper.assert_not_called()
    web.helper.return_value = dict(self_service=True, ready=True, devices=[], limit=6, until=0)
    result = client.post(uri, base_url=BASE, headers=HEADERS, json=dict(action='list', expected_profile=PROFILE))
    assert result.status_code == 200 and result.get_json() == web.helper.return_value
    assert 'no-store' in result.headers['Cache-Control']
    web.helper.assert_called_once_with(dict(op='device_list', username='Userrtm', expected_profile=PROFILE))


@pytest.fixture
def inventory(panel):
    page, _ = panel
    dashboard(page)
    if page.viewport_size['width'] < 500:
        page.set_viewport_size(dict(width=320, height=650))
    state = page.evaluate('cachedState')
    state['users'][2].update(username='Userrtm', profile_token=PROFILE, max_same_clients=6)
    page.route('**/api/state', lambda r: r.fulfill(json=state))
    page.route('**/api/customers', lambda r: r.fulfill(json=dict(users=state['users'])))
    page.evaluate('load()')
    devices = [dict(id=f'{i:040x}', label='<img src=x>' + 'Ç'*48, expires_at=1900000000) for i in range(1, 7)]
    data = dict(ready=True, limit=6, devices=devices, until=0, self_service=True,
                issuer_refs={devices[4]['id']: 'Ab3d_5-6'})
    calls = []

    def intercept(route):
        req = route.request
        assert req.method == 'POST' and req.headers['x-csrf-token'] == 'mock'
        body = req.post_data_json
        calls.append(body)
        assert body['action'] == 'list'
        route.fulfill(json=data)

    page.route(URI, intercept)
    box = page.locator('#device-login-dialog')
    content = box.locator('#device-login-panel')
    rows = content.locator('.cert-device-row')

    def show(username='Userrtm'):
        page.fill('#customer-search', username)
        row = page.locator(f'details[data-user="{username}"]')
        if not row.evaluate('e=>e.open'):
            row.locator('summary').click()
        row.locator('[data-menu-toggle]').click()
        classic = row.locator('[data-action=device-login]')
        pw.expect(row.locator('[data-action=server-access]')).to_be_visible()
        if username == 'Userrtm':
            pw.expect(classic).to_have_count(0)
            row.locator('[data-menu-toggle]').click()
            row.locator('[data-action=clients]').click()
            page.locator('#client-certificates').click()
        else:
            pw.expect(classic).to_be_visible()
            pw.expect(classic.locator('svg path')).to_have_count(1)
            row.locator('[data-menu-toggle]').click()
            row.locator('[data-action=clients]').click()
            pw.expect(page.locator('#client-certificates')).to_be_hidden()
            page.evaluate("document.getElementById('client-certificates').click()")
            pw.expect(box).to_be_hidden()
            page.locator('#client-history-dialog button[type=submit]').click()
            pw.expect(page.locator('#client-history-dialog')).to_be_hidden()
            row.locator('[data-menu-toggle]').click()
            classic.click()
        pw.expect(content.locator('button').last).to_be_visible()
        pw.expect(rows).to_have_count(len(devices))
        assert not box.locator('img').count() and box.evaluate('el=>el.scrollWidth <= el.clientWidth')

    def close():
        page.locator('#device-login-close').click()
        pw.expect(box).to_be_hidden()
        if page.locator('#client-history-dialog').is_visible():
            page.locator('#client-history-dialog button[type=submit]').click()
            pw.expect(page.locator('#client-history-dialog')).to_be_hidden()

    def label(key):
        return page.evaluate('key=>t(key)', key)

    def refresh():
        with page.expect_response(URI):
            content.locator('button').last.click()
        pw.expect(content.locator('button').last).to_be_enabled()

    return SimpleNamespace(page=page, data=data, calls=calls, show=show, close=close, label=label,
                           box=box, content=content, rows=rows, refresh=refresh)


def test_seven_records_and_six_sessions_are_independent_in_all_languages(inventory):
    v = inventory
    target = v.data['devices'][4]
    v.data['devices'].append(dict(id='a'*40, label='iPhone', expires_at=1900000000))
    for lang in LABELS:
        v.page.evaluate('lang=>{ language=lang; applyLanguage(); }', lang)
        v.show()
        pw.expect(v.box.locator('h2')).to_have_text(v.label('deviceCertificates'))
        pw.expect(v.rows.locator('button')).to_have_count(0)
        pw.expect(v.content.locator('button')).to_have_text([v.label('deviceReload13')])
        text = v.content.inner_text()
        assert '7 / 6' not in text and '6 / 6' not in text and PROFILE not in text
        if lang == 'tr':
            assert 'Kayıtlı sertifika sayısı · 7' in text and 'Aynı anda bağlantı sınırı · 6' in text
        assert v.label('deviceRegistered14') + ' · 7' in text
        assert v.label('deviceConcurrent14') + ' · 6' in text
        assert v.label('deviceSelfService14') in text and v.label('deviceRevInfo98') not in text
        assert target['label'] in text and '#' + target['id'][-8:] in text and 'CA …Ab3d_5-6' in text
        assert v.label('deviceDirect15') not in text
        v.data.update(direct=True)
        v.refresh()
        note = v.label('deviceDirect15')
        pw.expect(v.content.get_by_text(note, exact=True)).to_be_visible()
        text = v.content.inner_text()
        assert 'VPN' in note and v.label('deviceSelfService14') not in text
        if lang == 'tr':
            assert 'Abonelik bağlantısını gizli tut' in note
            assert 'VPN parolası veya yönetici onayı olmadan' in note
        assert v.label('deviceRegistered14') + ' · 7' in text
        assert v.label('deviceConcurrent14') + ' · 6' in text
        pw.expect(v.content.locator('button')).to_have_text([v.label('deviceReload13')])
        assert v.box.evaluate('el=>el.scrollWidth <= el.clientWidth')
        assert v.calls[-1] == dict(action='list', expected_profile=PROFILE)
        del v.data['direct']
        v.close()
        fits(v.page)


def test_pilot_never_offers_legacy_actions_above_or_below_session_limit(inventory):
    v = inventory
    v.show()
    assert v.label('deviceRegistered14') + ' · 6' in v.content.inner_text()
    assert '6 / 6' not in v.content.inner_text()
    for limit in (1, 2, 10):
        v.data.update(limit=limit)
        v.refresh()
        pw.expect(v.content.get_by_text(v.label('deviceConcurrent14') + ' · ' + str(limit), exact=True)).to_be_visible()
        pw.expect(v.content.locator('button')).to_have_text([v.label('deviceReload13')])
    existing = v.data['devices']
    v.data.update(devices=[], ready=False)
    v.refresh()
    pw.expect(v.rows).to_have_count(0)
    assert v.label('deviceRegistered14') + ' · 0' in v.content.inner_text()
    assert v.label('deviceWait98') in v.content.inner_text()
    assert v.label('deviceSelfService14') not in v.content.inner_text()
    pw.expect(v.content.locator('button')).to_have_text([v.label('deviceReload13')])
    v.data.update(devices=existing, ready=True)
    v.data.update(direct='true')
    v.refresh()
    assert v.label('deviceDirect15') not in v.content.inner_text()
    assert v.label('deviceSelfService14') in v.content.inner_text()
    del v.data['self_service']
    v.data.update(direct=True)
    v.refresh()
    assert v.label('deviceDirect15') in v.content.inner_text()
    assert v.label('deviceConcurrent14') + ' · 10' in v.content.inner_text()
    del v.data['direct']
    # Old server responses must not restore enrollment, replacement or cancellation.
    v.data.update(limit=6, pilot_target=v.data['devices'][4]['id'], replacement_id='')
    for change in ({}, dict(until=int(time.time())+600, replacement_id=v.data['pilot_target']),
                   dict(devices=[], until=0, replacement_id='')):
        v.data.update(change)
        v.refresh()
        pw.expect(v.content.locator('button')).to_have_text([v.label('deviceReload13')])
        assert v.label('deviceSelfService14') not in v.content.inner_text()
        assert v.label('deviceConcurrent14') not in v.content.inner_text()
    assert all(c == dict(action='list', expected_profile=PROFILE) for c in v.calls)


def test_server_status_and_activation_remain_available(inventory):
    v = inventory
    v.data['activation'] = dict(targets='a'*64, names=['gateway', 'example'], states=['ready', 'pending'],
                                ready=1, manual=[False, True], scheduled=False, eligible=True)
    v.show()
    assert v.label('deviceReady99') + ' · 1 / 2' in v.content.inner_text()
    assert v.label('devicePartial101') in v.content.inner_text()
    pw.expect(v.content.locator('button')).to_have_text([v.label(k) for k in (
        'deviceNow100', 'deviceSchedule99', 'deviceReload13')])
    v.content.get_by_text(v.label('deviceSchedule99'), exact=True).click()
    pw.expect(v.page.locator('#action-dialog')).to_contain_text(v.label('deviceConfirm14'))
    assert v.label('deviceConfirm99') not in v.page.locator('#action-dialog').inner_text()
    v.page.locator('#cancel-action').click()
    assert v.calls == [dict(action='list', expected_profile=PROFILE)]


def test_other_accounts_keep_legacy_workflow(inventory):
    v = inventory
    v.show()
    v.close()
    # Even an accidental flag on another account cannot change the legacy controls.
    v.data.update(direct=True)
    v.show('member00')
    assert v.calls == [dict(action='list', expected_profile=PROFILE), dict(action='list', expected_profile='0'*43)]
    pw.expect(v.box.locator('h2')).to_have_text(v.label('deviceTitle98'))
    pw.expect(v.rows.locator('button.danger')).to_have_count(6)
    assert 'member00 · 6 / 6' in v.content.inner_text()
    assert v.label('deviceRevInfo98') in v.content.inner_text()
    assert v.label('deviceSelfService14') not in v.content.inner_text()
    assert v.label('deviceDirect15') not in v.content.inner_text()
    del v.data['self_service'], v.data['direct']
    v.data['devices'].pop()
    v.refresh()
    pw.expect(v.content.locator('button.primary')).to_have_text(v.label('deviceAllow98'))
    v.data.update(until=int(time.time())+600)
    v.refresh()
    pw.expect(v.content.get_by_text(v.label('deviceCancel98'), exact=True)).to_be_visible()
    pw.expect(v.rows.locator('button.danger')).to_have_count(5)


def test_legacy_dashboard_without_certificates_button_still_opens_history_and_menu(panel):
    page, _ = panel
    html = '\n'.join(line for line in render('index.html').splitlines() if 'id="client-certificates"' not in line)
    page.route(BASE + '/', lambda r: r.fulfill(content_type='text/html', body=html))
    dashboard(page)
    assert not page.locator('#client-certificates').count()
    page.fill('#customer-search', 'member00')
    row = page.locator('details[data-user="member00"]')
    if not row.evaluate('e=>e.open'):
        row.locator('summary').click()
    row.locator('[data-action=clients]').click()
    page.locator('#client-history-dialog button[type=submit]').click()
    pw.expect(page.locator('#client-history-dialog')).to_be_hidden()
    row.locator('[data-menu-toggle]').click()
    pw.expect(row.locator('[data-action=device-login]')).to_be_visible()


def test_stale_account_cannot_refresh_another_profiles_inventory(inventory):
    v = inventory
    v.show()
    v.page.evaluate("cachedState.users.find(u=>u.username==='Userrtm').profile_token='X'.repeat(43)")
    v.content.locator('button').last.click()
    pw.expect(v.box.locator('#device-login-error')).to_be_visible()
    assert [c['action'] for c in v.calls] == ['list']


def test_classic_more_menu_rejects_recycled_profile(inventory):
    v = inventory
    v.page.fill('#customer-search', 'member00')
    row = v.page.locator('details[data-user="member00"]')
    if not row.evaluate('e=>e.open'):
        row.locator('summary').click()
    row.locator('[data-menu-toggle]').click()
    v.page.evaluate("""cachedState.users = cachedState.users.map(u =>
        u.username === 'member00' ? {...u, profile_token:'X'.repeat(43)} : u)""")
    row.locator('[data-action=device-login]').click()
    pw.expect(v.page.locator('#toast')).to_have_text(v.label('deleteRefresh'))
    pw.expect(v.box).to_be_hidden()
    assert v.calls == []


def test_link_enrollment_controls_require_authorized_pilot_and_pin(web):
    path = '/api/users/Userrtm/device-login'
    client = login(web)
    web.helper.return_value = {'direct':True}
    for action in ('pilot_on','pilot_off'):
        body = dict(action=action, expected_profile=PROFILE, targets='b'*64)
        for url,req in ((path.replace('Userrtm','userrtm'),body),(path,dict(body,targets='short')),
                        (path,dict(body,direct=True))):
            assert client.post(url,base_url=BASE,headers=HEADERS,json=req).status_code==400
        web.helper.assert_not_called()
        assert client.post(path,base_url=BASE,headers=HEADERS,json=body).status_code==200
        web.helper.assert_called_once_with(dict(op='device_'+action,username='Userrtm',
                                                expected_profile=PROFILE,targets='b'*64))
        web.helper.reset_mock()


def test_link_enrollment_confirmation_separate_from_node_activation(inventory):
    v = inventory
    v.data.update(pilot_control='c'*64, self_service=False)
    v.show()
    v.content.get_by_text(v.label('pilotOn'), exact=True).click()
    pw.expect(v.page.locator('#action-dialog')).to_contain_text(v.label('pilotConfirm'))
    v.page.locator('#cancel-action').click()
    assert v.calls == [dict(action='list', expected_profile=PROFILE)]
    v.data.update(self_service=True,direct=True)
    v.refresh()
    pw.expect(v.content.get_by_text(v.label('pilotOff'),exact=True)).to_be_visible()


def test_selected_idle_request_is_admin_and_pilot_only(web):
    uri = '/api/users/Userrtm/device-login'
    body = dict(action='schedule',expected_profile=PROFILE,index=1,targets='a'*64)
    client = login(web)
    assert login(web,name=None).post(uri,base_url=BASE,headers=HEADERS,json=body).status_code==401
    assert client.post(uri,base_url=BASE,json=body).status_code==400
    assert client.post(uri.replace('Userrtm','sam'),base_url=BASE,headers=HEADERS,json=body).status_code==400
    for extra in (dict(index=True),dict(index=-1),dict(index=33),dict(force=True),dict(action='unschedule')):
        assert client.post(uri,base_url=BASE,headers=HEADERS,json=dict(body,**extra)).status_code==400
    web.helper.assert_not_called()
    web.helper.return_value = dict(devices=[],until=0,limit=1,ready=False)
    assert client.post(uri,base_url=BASE,headers=HEADERS,json=body).status_code==200
    web.helper.assert_called_once_with(dict(op='device_schedule',username='Userrtm',
        expected_profile=PROFILE,index=1,targets='a'*64))


def test_single_idle_target_confirmation_and_cancel(inventory):
    v=inventory
    page=v.page
    plan=v.data['activation']=dict(names=['Ana VPN','Node 5','Node 6'], states=['pending']*3,
        ready=0,scheduled=False,eligible=True,single=False,running=-1,manual=[True]*3,
        until=0,targets='b'*64,idle_index=-1,idle_pins=[None,'a'*64,'c'*64])
    def respond(route):
        body=route.request.post_data_json
        v.calls.append(body)
        if body['action']=='schedule':
            plan.update(idle_index=1, idle_pins=[],targets='d'*64,manual=[False]*3,
                        scheduled=True,eligible=False,until=int(time.time())+86400)
        if body['action']=='unschedule':
            plan.update(scheduled=False,idle_index=-1)
        route.fulfill(json=v.data)
    page.route(URI,respond)
    v.show()
    row=v.content.locator('.device-targets>div').nth(1)
    row.get_by_role('button',name=v.label('oneIdle105')+' · Node 5',exact=True).click()
    message=page.locator('#action-dialog').inner_text()
    assert 'Node 5' in message and '24' in message and 'Node 6' not in message and 'Ana VPN' not in message
    page.locator('#submit-action').click()
    pw.expect(row).to_contain_text(v.label('oneWait105'))
    assert v.calls[-1]==dict(action='schedule',expected_profile=PROFILE,index=1,targets='a'*64)
    v.content.get_by_role('button',name=v.label('deviceUnschedule99')).click()
    assert 'Node 6' not in page.locator('#action-dialog').inner_text()
    page.locator('#submit-action').click()
    pw.expect(row).not_to_contain_text(v.label('oneWait105'))
    assert v.calls[-1]==dict(action='unschedule',expected_profile=PROFILE,targets='d'*64)
