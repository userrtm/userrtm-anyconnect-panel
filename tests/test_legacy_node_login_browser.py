"""No node operation without an explicit confirmation, including on mobile."""
from test_ui_browser import BASE, LABELS, browser, fits, panel, pw
from test_node_alignment_browser75 import BUTTON, CARD, NODE, STATUS, show, render


def test_single_form_only_targets_legacy_node_and_not_hub(panel):
    page, calls = panel
    data, node = show(page)
    data['local_engine']['build'] = 'mobile-relay'
    node.update(legacy_prompt=True, engine_platform='ubuntu24',
                engine_sync=dict(available=False, phase='', profile='login'))
    render(page, data)
    requests = []

    def align(route):
        req = route.request
        requests.append((req.url, req.method, req.post_data_json, req.headers['x-csrf-token']))
        node['engine_sync'] = dict(phase='queued', available=False)
        route.fulfill(json={'ok': True})

    page.route(BASE + '/api/nodes/*/align-engine', align)
    hint = page.locator(CARD + ' .node-login-hint')
    pw.expect(page.locator(CARD + ' .node-engines')).to_contain_text('1.6.1 · mobile-relay')
    prompts = set()
    for lang in LABELS:
        page.evaluate('lang => {language = lang; applyLanguage()}', lang)
        pw.expect(page.locator('[data-node-align]')).to_have_count(1)
        pw.expect(hint).to_contain_text('OneConnect')
        fits(page)
        page.click(BUTTON)
        message = page.inner_text('#action-message')
        assert node['host'] in message and '1.6.1' in message and 'mobile-recovery' in message
        assert 'mobile-relay' not in message and 'OneConnect' in message and '{build}' not in message
        assert page.locator('#action-dialog').evaluate('el => el.scrollWidth <= el.clientWidth')
        prompts.add(message)
        page.click('#cancel-action')
    assert len(prompts) == 4 and not requests
    page.click(BUTTON)
    node.update(legacy_prompt=False)
    render(page, data)
    page.click('#submit-action')
    pw.expect(page.locator('#action-dialog')).to_be_hidden()
    pw.expect(page.locator('#toast')).to_contain_text(page.evaluate("t('node_changed')"))
    page.evaluate('async () => {if (nodeRequest) await nodeRequest}')
    pw.expect(page.locator(BUTTON)).to_have_count(0)
    pw.expect(hint).to_have_count(0)
    assert not requests
    node.update(legacy_prompt=True)
    render(page, data)
    page.click(BUTTON)
    page.click('#submit-action')
    pw.expect(page.locator(STATUS)).to_have_attribute('data-phase', 'queued')
    pw.expect(page.locator(BUTTON)).to_have_count(0)
    assert requests == [(BASE + f'/api/nodes/{NODE}/align-engine', 'POST', {'profile':'login'}, 'mock')]
    assert not [path for path, method, _ in calls if method != 'GET']
