"""Offline administrator UI. No permission, assignment or restart outside this fixture."""
import time
from types import SimpleNamespace

import pytest

from test_ui_browser import browser, dashboard, fits, LABELS, panel, pw

URI = '**/api/users/member00/device-login'
PIN = 'a' * 64
PROFILE = '0' * 43
PROOF = 'c' * 64


@pytest.fixture
def manual(panel):
    page, _ = panel
    plan = dict(names=['Ana VPN', 'Node <img src=x> · ' + 'ç' * 66], states=['pending', 'pending'],
                ready=0, scheduled=False, eligible=True, single=False, running=-1, manual=[True, True],
                until=0, targets=PIN)
    data = dict(devices=[], until=0, ready=False, limit=6, activation=plan)
    calls, patch = [], {}

    def intercept(route):
        body = route.request.post_data_json
        calls.append(body)
        if body['action'] == 'preview':
            if 'code' in patch:
                return route.fulfill(status=patch.get('status', 400),
                                     json={'code': patch['code'], 'error': 'private details'})
            i = body['index']
            preview = dict(name=plan['names'][i], sessions=3 if i else 0, proof=PROOF,
                           sampled=int(time.time()), remote=bool(i))
            return route.fulfill(json={**preview, **patch})
        if body['action'] == 'now':
            plan.update(single=not plan['scheduled'], scheduled=True, running=body['index'],
                        until=int(time.time()) + 60, eligible=False, manual=[False, False])
        if body['action'] == 'allow':
            data['until'] = int(time.time()) + 600
        if body['action'] == 'cancel':
            data['until'] = 0
        route.fulfill(json=data)

    page.route(URI, intercept)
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

    def show():
        row.locator('[data-menu-toggle]').click()
        row.locator('[data-action=device-login]').click()
        pw.expect(content.locator('button').last).to_be_enabled()
        assert box.evaluate('el=>el.scrollWidth <= el.clientWidth')
        assert not box.locator('img').count() and PIN not in box.inner_text()

    return SimpleNamespace(page=page, plan=plan, data=data, calls=calls, patch=patch, show=show,
                           box=box, content=content, action=action, now=content.locator('.device-targets button'),
                           submit=page.locator('#submit-action'), cancel=page.locator('#cancel-action'),
                           close=page.locator('#device-login-close'))


def test_manual_busy_node_named_two_confirmations_and_cancel(manual):
    v = manual
    v.plan.update(eligible=False, scheduled=True, until=int(time.time()) + 86000, manual=[False, True])
    for language in LABELS:
        v.page.evaluate('lang=>{ language=lang; applyLanguage(); }', language)
        v.show()
        pw.expect(v.now).to_have_count(1)
        v.now.click()
        pw.expect(v.action).to_be_visible()
        assert v.plan['names'][1] in v.action.inner_text() and '3' in v.action.inner_text()
        assert 'VPN' in v.action.inner_text() and '60' in v.action.inner_text()
        assert v.page.evaluate("t('deviceLocalReview106')") not in v.action.inner_text()
        assert not v.action.locator('img').count() and PROOF not in v.action.inner_text()
        assert v.calls[-1] == dict(action='preview', expected_profile=PROFILE, targets=PIN, index=1)
        v.submit.click()
        pw.expect(v.action.locator('#submit-action.danger')).to_be_visible()
        assert v.plan['names'][1] in v.action.inner_text() and '3' in v.submit.inner_text()
        assert v.action.evaluate('el=>el.scrollWidth <= el.clientWidth')
        v.cancel.click()
        pw.expect(v.now).to_be_enabled()
        assert {c['action'] for c in v.calls} == {'preview', 'list'}
        v.close.click()
        pw.expect(v.box).to_be_hidden()
        fits(v.page)
    v.page.evaluate("language='tr'; applyLanguage()")
    v.show()
    v.now.click()
    v.submit.click()
    pw.expect(v.submit).to_have_text('3 oturumu kes ve etkinleştir')
    v.submit.click()
    pw.expect(v.content).to_contain_text('Etkinleştirme sonucu bekleniyor')
    pw.expect(v.content).to_contain_text('Başlamamış işlemleri durdur')
    assert [c['action'] for c in v.calls].count('now') == 1
    call = v.calls[-1]
    assert call == dict(action='now', expected_profile=PROFILE, targets=PIN, index=1, sessions=3,
                        proof=PROOF, sampled=call['sampled'], interrupt=True)
    assert not v.content.get_by_role('button', name='10 dakikalık izin ver', exact=True).count()
    assert v.now.count() == 0


def test_local_preview_accounts_for_sign_ins_and_changes_in_every_language(manual):
    v = manual
    v.patch.update(sessions=4)
    hints = {'tr': ('Giriş yapmaya', 'iptal edilir'), 'en': ('signing in', 'Any session change'),
             'ru': ('входит в систему', 'отменит активацию'), 'tk': ('ulgama girýänler', 'ýatyrylýar')}
    for lang in LABELS:
        v.page.evaluate('lang=>{ language=lang; applyLanguage(); }', lang)
        v.show()
        v.now.first.click()
        for fragment in ('Ana VPN', '4', '60', *hints[lang]):
            pw.expect(v.action).to_contain_text(fragment)
        assert v.action.evaluate('el=>el.scrollWidth <= el.clientWidth')
        v.cancel.click()
        pw.expect(v.now.first).to_be_enabled()
        v.close.click()
        pw.expect(v.box).to_be_hidden()
    assert {call['action'] for call in v.calls} == {'list', 'preview'}


def test_local_preview_errors_show_only_known_localized_reasons(manual):
    v = manual
    error = v.box.locator('#device-login-error')
    hints = {'tr': ('değiştirilmedi', 'oturum sayısı', 'bakım'),
             'en': ('unchanged', 'session count', 'Maintenance'),
             'ru': ('без изменений', 'сеансов', 'обслуживание'),
             'tk': ('üýtgedilmedi', 'seanslaryň sanyny', 'tehniki hyzmat')}
    for lang in LABELS:
        v.page.evaluate('lang=>{ language=lang; applyLanguage(); }', lang)
        v.show()
        for reason, fragment in zip(('config', 'inventory', 'transition'), hints[lang]):
            v.patch.update(code='device_local_' + reason, status=400)
            v.now.first.click()
            pw.expect(error).to_contain_text(fragment)
            assert 'private details' not in error.inner_text()
            assert not v.action.is_visible()
            assert v.box.evaluate('el=>el.scrollWidth <= el.clientWidth')
        for code, status in (('device_local_config', 500), ('device_local_unknown', 400)):
            v.patch.update(code=code, status=status)
            v.now.first.click()
            pw.expect(v.now.first).to_be_enabled()
            pw.expect(error).to_have_text(v.page.evaluate("t('deviceRetry100')"))
        v.close.click()
        pw.expect(v.box).to_be_hidden()
    assert {call['action'] for call in v.calls} == {'list', 'preview'}


def test_idle_preview_single_request_and_list_only_polling(manual):
    v = manual
    v.show()
    pw.expect(v.content).to_contain_text('Boşken etkinleştir')
    pw.expect(v.now).to_have_count(2)
    v.now.first.click()
    pw.expect(v.action).to_contain_text('Ana VPN')
    pw.expect(v.action).to_contain_text('Açık oturum sayısı · 0')
    v.cancel.click()
    pw.expect(v.now.first).to_be_enabled()
    assert [c['action'] for c in v.calls] == ['list', 'preview']
    v.now.first.click()
    pw.expect(v.submit).to_have_text('Şimdi etkinleştir')
    v.submit.click()
    pw.expect(v.content).to_contain_text('Etkinleştirme sonucu bekleniyor')
    call = v.calls[-1]
    assert call == dict(action='now', expected_profile=PROFILE, targets=PIN, index=0, sessions=0,
                        proof=PROOF, sampled=call['sampled'], interrupt=False)
    assert '24 saat' not in v.content.inner_text() and 'boşalması' not in v.content.inner_text()
    assert not v.content.get_by_role('button', name='10 dakikalık izin ver', exact=True).count()
    v.plan.update(states=['ready', 'ready'], ready=2, running=-1, single=False, scheduled=False)
    v.data['ready'] = True
    pw.expect(v.content.locator('button.primary')).to_have_text('10 dakikalık izin ver', timeout=9500)
    assert v.calls[-1] == dict(action='list', expected_profile=PROFILE)
    assert [c['action'] for c in v.calls] == ['list', 'preview', 'preview', 'now', 'list']


def test_invalid_previews_never_reach_confirmation(manual):
    v = manual
    v.show()
    for change in (dict(name='other'), dict(sessions=-1), dict(sessions=True), dict(proof='C' * 64),
                   dict(remote=1), dict(sampled=0)):
        v.patch.clear()
        v.patch.update(change)
        with v.page.expect_response(URI):
            v.now.first.click()
        pw.expect(v.box.locator('#device-login-error')).to_be_visible()
        assert not v.action.is_visible()
    assert all(c['action'] in ('list', 'preview') for c in v.calls)


def test_expired_review_and_closed_status_cannot_send(manual):
    v = manual
    v.page.clock.install()
    v.show()
    v.now.first.click()
    pw.expect(v.action).to_be_visible()
    v.page.clock.fast_forward(61000)
    v.submit.click()
    pw.expect(v.box.locator('#device-login-error')).to_be_visible()
    assert [call['action'] for call in v.calls] == ['list', 'preview']
    v.plan.update(eligible=False, single=True, scheduled=True, running=0, manual=[False, False])
    v.content.locator('button').last.click()
    pw.expect(v.content).to_contain_text('Etkinleştirme sonucu bekleniyor')
    v.close.click()
    pw.expect(v.box).to_be_hidden()
    v.page.clock.fast_forward(120000)
    assert [call['action'] for call in v.calls] == ['list', 'preview', 'list']


def test_partial_enrollment_keeps_manual_and_scheduled_actions_separate(manual):
    v = manual
    v.plan.update(ready=1, states=['pending', 'ready'], manual=[True, False])
    v.data['ready'] = True
    hints = {'tr': 'aynı sertifika', 'en': 'same certificate', 'ru': 'тот же сертификат', 'tk': 'şol sertifikat'}
    for lang in LABELS:
        v.page.evaluate('lang=>{ language=lang; applyLanguage(); }', lang)
        v.show()
        pw.expect(v.content).to_contain_text('1 / 2')
        pw.expect(v.content).to_contain_text(hints[lang])
        pw.expect(v.now).to_have_count(1)
        assert 'Ana VPN' in v.now.get_attribute('aria-label')
        for key in ('deviceAllow98', 'deviceSchedule99'):
            label = v.page.evaluate('key=>t(key)', key)
            pw.expect(v.content.get_by_role('button', name=label, exact=True)).to_be_enabled()
        v.close.click()
        pw.expect(v.box).to_be_hidden()
        fits(v.page)
    assert all(c['action'] == 'list' for c in v.calls)

    v.page.evaluate("language='tr'; applyLanguage()")
    deadline = int(time.time()) + 86400
    v.plan.update(scheduled=True, eligible=False, until=deadline)
    v.show()
    stop = v.content.get_by_role('button', name='Başlamamış işlemleri durdur')
    allow = v.content.get_by_role('button', name='10 dakikalık izin ver')
    pw.expect(stop).to_be_enabled()
    v.now.click()
    pw.expect(v.action).to_contain_text('Ana VPN')
    v.cancel.click()
    pw.expect(allow).to_be_enabled()
    allow.click()
    pw.expect(stop).to_be_enabled()
    pw.expect(v.now).to_be_enabled()
    v.content.get_by_role('button', name='İzni kapat').click()
    pw.expect(allow).to_be_enabled()
    pw.expect(stop).to_be_enabled()
    assert v.calls[-2:] == [dict(action=a, expected_profile=PROFILE) for a in ('allow', 'cancel')]
    assert v.plan['scheduled'] and v.plan['until'] == deadline
    assert {c['action'] for c in v.calls} == {'list', 'preview', 'allow', 'cancel'}


def test_one_ready_does_not_override_denial_or_hide_single_target_status(manual):
    v = manual
    v.plan.update(ready=1, states=['ready', 'pending'], manual=[False, False],
                  scheduled=True, single=True, running=1, eligible=False, until=int(time.time()) + 80)
    v.show()
    allow = v.content.get_by_role('button', name='10 dakikalık izin ver')
    pw.expect(allow).to_have_count(0)
    pw.expect(v.content).to_contain_text('Etkinleştirme sonucu bekleniyor')
    v.data['ready'] = True
    v.content.locator('button').last.click()
    pw.expect(allow).to_be_enabled()
    pw.expect(v.content).to_contain_text('Etkinleştirme sonucu bekleniyor')
    pw.expect(v.content).to_contain_text('Başlamamış işlemleri durdur')
    pw.expect(v.now).to_have_count(0)
    v.plan.update(scheduled=False, single=False, running=-1, other_request=True)
    v.content.locator('button').last.click()
    pw.expect(v.content).to_contain_text('Başka bir hesap')
    pw.expect(allow).to_be_enabled()
    pw.expect(v.now).to_have_count(0)
    assert all(c['action'] == 'list' for c in v.calls)
