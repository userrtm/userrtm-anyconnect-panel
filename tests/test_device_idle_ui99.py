"""The web admin can only opt in for the server set shown in the confirmation."""
import json
import time

import pytest

from test_diagnostics37 import web, login, HEADERS, BASE
from test_ui_browser import browser, dashboard, fits, LABELS, panel, pw

URI = '/api/users/sam/device-login'
PIN = '0123456789abcdef' * 4


@pytest.mark.parametrize('action', ['schedule', 'unschedule'])
def test_device_server_activation_is_admin_only_and_pinned(web, action):
    client = login(web)
    body = dict(action=action, expected_profile='P' * 43, targets=PIN)
    assert login(web, name=None).post(URI, base_url=BASE, headers=HEADERS, json=body).status_code == 401
    assert client.get(URI, base_url=BASE).status_code == 405
    assert client.post(URI, base_url=BASE, json=body).status_code == 400
    assert client.post(URI, base_url=BASE.replace('https:', 'http:'), headers=HEADERS, json=body).status_code in (401, 403)
    assert client.post(URI + '?targets=*', base_url=BASE, headers=HEADERS, json=body).status_code == 400
    malformed = [dict(body, targets=t) for t in (None, '', False, 0, [PIN], {}, PIN[:-1], PIN + 'a', PIN.upper(),
                                                'x' * 64, PIN + '\n')]
    malformed += [dict(body, **changes) for changes in (dict(expected_profile=''), dict(expected_profile='p' * 129),
                  dict(username='others'), dict(action='allow'), dict(action='list'), dict(action='revoke'),
                  dict(action='enable'), dict(device_id='a' * 40), dict(names=['all']), dict(force=True), dict(until=1))]
    for key in body:
        malformed.append({k: v for k, v in body.items() if k != key})
        dup = json.dumps(body)[:-1] + ',' + json.dumps({key: body[key]})[1:]
        assert client.post(URI, base_url=BASE, headers=HEADERS, data=dup,
                           content_type='application/json').status_code == 400
    for bad in malformed:
        assert client.post(URI, base_url=BASE, headers=HEADERS, json=bad).status_code == 400
    web.helper.assert_not_called()
    reply = dict(devices=[], until=0, ready=False, limit=1, activation=dict(
        targets=PIN, names=['Main', 'Node 2'], ready=1, scheduled=action == 'schedule',
        until=int(time.time()) + 86400 if action == 'schedule' else 0, eligible=True))
    web.helper.return_value = reply
    result = client.post(URI, base_url=BASE, headers=HEADERS, json=body)
    assert result.status_code == 200 and result.get_json() == reply
    assert 'no-store' in result.headers['Cache-Control']
    web.helper.assert_called_once_with(dict(op='device_' + action, username='sam',
                                            expected_profile=body['expected_profile'], targets=PIN))


def test_device_server_idle_flow_confirms_names_only_and_preserves_enrollment(panel):
    page, _ = panel
    plan = dict(targets=PIN, names=['Ana VPN', '<img src=x>' + 'Ç' * 68], ready=1, scheduled=False,
                until=0, eligible=True, states=['ready', 'pending'])
    data = dict(devices=[], until=0, ready=False, limit=2, activation=plan)
    calls = []

    def intercept(route):
        body = route.request.post_data_json
        calls.append(body)
        if body['action'] == 'schedule':
            plan.update(scheduled=True, until=int(time.time()) + 86400, eligible=False, targets='b' * 64)
        elif body['action'] == 'unschedule':
            plan.update(scheduled=False, until=0, eligible=True, targets=PIN)
        route.fulfill(json=data)

    page.route('**/api/users/member00/device-login', intercept)
    dashboard(page)
    if page.viewport_size['width'] < 500:
        page.set_viewport_size(dict(width=320, height=650))
    page.fill('#customer-search', 'member00')
    row = page.locator('details[data-user="member00"]')
    if not row.evaluate('e=>e.open'):
        row.locator('summary').click()
    box = page.locator('#device-login-dialog')
    content = box.locator('#device-login-panel')
    action = page.locator('#action-dialog')
    expected = dict(expected_profile='0' * 43)
    for lang in LABELS:
        calls.clear()
        data.update(ready=False, activation=plan)
        plan.update(ready=1, eligible=True)
        page.evaluate("lang=>{ language=lang; applyLanguage(); }", lang)
        row.locator('[data-menu-toggle]').click()
        row.locator('[data-action=device-login]').click()
        start = content.locator('button.primary')
        pw.expect(start).to_be_visible()
        assert '1 / 2' in content.inner_text() and '24' in content.inner_text()
        assert 'deviceSchedule99' not in box.inner_text() and PIN not in box.inner_text()
        assert not box.locator('img').count() and box.evaluate('el=>el.scrollWidth <= el.clientWidth')
        start.click()
        pw.expect(action).to_be_visible()
        assert not action.locator('img').count() and action.evaluate('el=>el.scrollWidth <= el.clientWidth')
        assert all(name in action.inner_text() for name in plan['names'])
        assert '24' in action.inner_text() and 'VPN' in action.inner_text() and PIN not in action.inner_text()
        page.locator('#cancel-action').click()
        pw.expect(start).to_be_enabled()
        assert calls == [dict(action='list', **expected)]
        start.click()
        page.locator('#submit-action').click()
        pw.expect(start).to_have_count(0)
        assert calls[-1] == dict(action='schedule', targets=PIN, **expected)
        stop = content.locator('button').first
        assert 'deviceUnschedule99' not in box.inner_text()
        stop.click()
        pw.expect(action).to_be_visible()
        assert all(name in action.inner_text() for name in plan['names'])
        assert 'Node' in action.inner_text()
        page.locator('#submit-action').click()
        pw.expect(start).to_be_visible()
        assert calls[-1] == dict(action='unschedule', targets='b' * 64, **expected)
        assert len(calls) == 3
        refresh = content.locator('button').last
        if lang == 'tr':
            data['activation'] = dict(plan, failed=True, eligible=False, states=['failed','upgrade'], other_request=True)
            refresh.click()
            pw.expect(content.locator('.modal-error')).to_contain_text('etkinleştirme tamamlanamadı')
            pw.expect(content).to_contain_text('Node ajanını güncelle')
            pw.expect(content).to_contain_text('Başka bir hesap')
            pw.expect(content).to_contain_text('Etkinleştirilemedi')
            for inactive in (None, dict(plan, eligible=False), dict(plan, targets='x'), dict(plan, names=[])):
                data['activation'] = inactive
                with page.expect_response('**/api/users/member00/device-login'):
                    refresh.click()
                pw.expect(content.locator('button')).to_have_count(1)
                pw.expect(content).to_contain_text('Hesap ve atanmış sunucular')
            data.update(ready=True, activation=dict(plan, ready=2))
            refresh.click()
            pw.expect(start).to_have_text('10 dakikalık izin ver')
            assert all(call['action'] == 'list' for call in calls[3:])
        box.locator('#device-login-close').click()
        pw.expect(box).to_be_hidden()
        fits(page)
