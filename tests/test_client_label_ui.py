"""Offline administrator UI checks for the optional setup-screen tunnel name."""
from test_ui_browser import LABELS, browser, fits, panel, pw, tunnel_dashboard


def test_private_alias_stays_separate_from_customer_name(panel):
    page, calls = panel
    policy = tunnel_dashboard(page)
    gateway = policy['gateways'][0]
    gateway.update(alias='Operations only', capacity=18, pinned=True)
    posts = []

    def store(route):
        data = route.request.post_data_json
        posts.append(data)
        gateway.update({k: v for k, v in data.items() if k not in ('revision', 'gateway')})
        policy['revision'] = f'rev-{len(posts) + 1}'
        route.fulfill(json=policy)

    page.route('**/api/tunnel-display', store)
    page.evaluate('load()')
    page.evaluate("showView('nodes')")
    edit = page.locator('[data-display-id=old]')
    dialog = page.locator('#gateway-display')
    name = dialog.locator('[name=public_name]')
    alias = dialog.locator('[name=alias]')
    save = dialog.locator('#gateway-display-save')
    hints = set()
    for lang in LABELS:
        page.click('#panel-menu > summary')
        page.select_option('#language-select', lang)
        page.click('#panel-menu > summary')
        edit.click()
        pw.expect(alias).to_have_value('Operations only')
        pw.expect(name).to_have_value('')
        pw.expect(name).to_have_attribute('maxlength', '48')
        pw.expect(dialog.locator('[data-i18n=cardPublicName]')).to_have_text(page.evaluate("t('cardPublicName')"))
        hint = dialog.locator('#gateway-public-hint').inner_text()
        assert '48' in hint
        hints.add(hint)
        fits(page)
        assert dialog.evaluate('el => el.scrollWidth <= el.clientWidth')
        name.fill('vpn.example.test')
        save.click()
        pw.expect(dialog.locator('[role=alert]')).to_have_text(page.evaluate("t('cardPublicInvalid')"))
        dialog.locator('#gateway-display-cancel').click()
    assert len(hints) == len(LABELS) and not posts

    edit.click()
    name.fill('  Aşgabat   2  ')
    save.click()
    pw.expect(dialog).to_be_hidden()
    assert posts == [dict(gateway='old', revision='rev-1', alias='Operations only',
                          capacity=18, pinned=True, public_name='Aşgabat 2')]

    edit.click()
    pw.expect(name).to_have_value('Aşgabat 2')
    alias.fill('Internal 2')
    save.click()
    pw.expect(dialog).to_be_hidden()
    assert posts[1] == dict(gateway='old', revision='rev-2', alias='Internal 2', capacity=18, pinned=True)

    edit.click()
    pw.expect(name).to_have_value('Aşgabat 2')
    name.fill('')
    save.click()
    pw.expect(dialog).to_be_hidden()
    assert posts[2] == dict(gateway='old', revision='rev-3', alias='Internal 2',
                            capacity=18, pinned=True, public_name='')
    assert not [path for path, method, _ in calls if method != 'GET']
