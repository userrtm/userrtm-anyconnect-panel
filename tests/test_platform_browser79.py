"""Compatibility labels use synthetic API reports and an offline browser."""
from test_node_alignment_browser75 import BUTTON, CARD, render, show
from test_ui_browser import LABELS, browser, fits, panel, pw


HOST = {'os': 'ubuntu', 'release': '26.04', 'arch': 'amd64'}


def test_platforms_in_four_languages_and_engine_guard(panel):
    page, calls = panel
    data, node = show(page)
    box = page.locator('#host-compatibility')
    pw.expect(box).to_be_hidden()
    data.update(local_platform=dict(HOST, release='22.04'))
    node.update(engine_platform='ubuntu26', host_platform=HOST)
    render(page, data)
    gateway = dict(id='old.example.test', domain='old.example.test', ready=True, eligible=True, count=0,
                   host_platform=dict(HOST, release='24.04'))
    page.evaluate('gate => {cachedState.tunnel_policy={hook_ready:true,gateways:[gate]}; renderTunnelCards()}', gateway)
    box.locator('summary').click()
    labels = set()
    for language in LABELS:
        page.evaluate('lang => {language=lang; applyLanguage()}', language)
        labels.add(box.locator('summary span').inner_text())
        pw.expect(box.locator('#panel-platform')).to_contain_text('Ubuntu 22.04 amd64')
        page.click('#tab-tunnels')
        pw.expect(page.locator('.gateway-platform')).to_be_visible()
        pw.expect(page.locator('.gateway-platform')).to_have_text('Ubuntu 24.04 amd64')
        page.click('#tab-nodes')
        pw.expect(page.locator(CARD + ' .node-engine-platform')).to_be_visible()
        pw.expect(page.locator(CARD + ' .node-engine-platform')).to_contain_text('Ubuntu 26.04 amd64')
        pw.expect(page.locator(BUTTON)).to_have_count(0)
        targets = box.locator('#platform-targets section')
        pw.expect(targets).to_have_count(3)
        for i, series in enumerate(['22.04', '24.04', '26.04']):
            pw.expect(targets.nth(i).locator('h4')).to_have_text(f'Ubuntu {series} amd64')
            pw.expect(targets.nth(i).locator('dt')).to_have_count(4)
            pw.expect(targets.nth(i).locator('dd').first).to_have_attribute('data-status', 'platformTrial')
        pw.expect(targets.last.locator('[data-status="platformLabOnly"]')).to_be_visible()
        pw.expect(targets.last.locator('[data-status="platformTrial"]')).to_have_count(3)
        fits(page)
    assert len(labels) == 4
    node.update(engine_platform='ubuntu24', host_platform=dict(HOST, release='24.04', arch='arm64'))
    render(page, data)
    pw.expect(page.locator(CARD + ' .node-engine-platform')).to_contain_text('arm64')
    pw.expect(page.locator(BUTTON)).to_have_count(0)
    node.update(engine_platform='ubuntu24', host_platform=dict(HOST, release='24.04'))
    render(page, data)
    pw.expect(page.locator(BUTTON)).to_be_visible()
    assert not [path for path, method, _ in calls if method != 'GET']
