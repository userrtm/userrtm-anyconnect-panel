"""Run the setting in an isolated mobile and desktop dashboard."""
from test_settings59 import go, set_language, tr
from test_ui_browser import BASE, LABELS, browser, dashboard, fits, panel, pw


def test_retention_confirmation_impact_cancel_apply_and_stop(panel):
    page, calls = panel
    view = dict(days=0, due3=9, due7=4)
    posts = []
    def submit(route):
        req = route.request
        assert req.headers.get('x-csrf-token') == 'mock'
        posts.append(req.post_data_json)
        view['days'] = req.post_data_json['days']
        route.fulfill(json=view)
    page.route(BASE + '/api/settings/expiry-retention', submit)
    dashboard(page)
    page.evaluate('v => renderState({...cachedState, expiry_retention:v})', view)
    go(page, 'settings')
    page.fill('#settings-search', 'süresi dolan')
    page.press('#settings-search', 'Enter')
    select = page.locator('#retention-days')
    save = page.locator('#retention-save')
    pw.expect(select).to_be_visible()
    pw.expect(select).to_have_value('0')
    pw.expect(save).to_be_disabled()
    for lang in LABELS:
        set_language(page, lang)
        pw.expect(page.locator('#settings-retention > summary')).to_contain_text(tr(page, 'retentionManual'))
        fits(page)
    select.select_option('3')
    save.click()
    pw.expect(page.locator('#action-message')).to_contain_text('9')
    page.click('#cancel-action')
    pw.expect(select).to_have_value('3')
    assert posts == []
    for old, new, due in [(0, 3, 9), (3, 7, 4), (7, 0, 0)]:
        select.select_option(str(new))
        save.click()
        if due:
            pw.expect(page.locator('#action-message')).to_contain_text(str(due))
        else:
            pw.expect(page.locator('#action-message')).to_contain_text(tr(page, 'retentionCancel'))
        page.click('#submit-action')
        pw.expect(select).to_be_enabled()
        pw.expect(save).to_be_disabled()
        assert posts[-1] == {'expected_days':old, 'days':new, 'due':due}
    assert len(posts) == 3


def test_old_helper_or_stale_count_cannot_accidentally_enable_deletion(panel):
    page, calls = panel
    dashboard(page)
    go(page, 'settings')
    page.click('#settings-retention > summary')
    select = page.locator('#retention-days')
    pw.expect(select).to_be_disabled()
    page.evaluate('renderState({...cachedState,expiry_retention:{days:0,due3:8,due7:2}})')
    page.route(BASE + '/api/settings/expiry-retention', lambda r:r.fulfill(status=409,json={'code':'retention_changed'}))
    select.select_option('7')
    page.click('#retention-save')
    page.click('#submit-action')
    pw.expect(select).to_be_disabled()
    pw.expect(page.locator('#retention-impact')).to_have_text(tr(page,'retentionFailed'))
