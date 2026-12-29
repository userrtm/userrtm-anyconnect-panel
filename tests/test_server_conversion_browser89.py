"""Role changes in a local browser. All registration requests are intercepted."""
import time

import pytest

from test_ui_browser import BASE, LABELS, browser, dashboard, fits, panel, pw


NODE = 'a' * 24
GATEWAY = 'old.example.test'
HOSTS = {'gateway': 'published.example.test', 'node': 'north.example.test'}
CODE = 'R1-' + 'Z' * 43
ENDPOINT = BASE + '/api/servers/conversion-code'


def show_servers(page):
    dashboard(page)
    state = page.evaluate('cachedState')
    state['tunnel_policy'] = dict(revision='a', hook_ready=True, gateways=[
        dict(id=GATEWAY, domain=HOSTS['gateway'], alias='West', managed=True, ready=True, count=3),
        dict(id='manual', domain='manual.example.test', managed=True, ready=True, count=1)])
    state['tunnel_editors'] = {
        GATEWAY: dict(mode='automatic', registration='34', applied=dict(domain=HOSTS['gateway'])),
        'manual': dict(mode='manual', applied=dict(domain='manual.example.test'))}
    node = dict(id=NODE, name='North', host=HOSTS['node'], port=443, status='ready', node_revision='one')
    nodes = [node, dict(node, id='b'*24, port=444), dict(node, id='c'*24, maintenance=True),
             dict(node, id='d'*24, status='offline'), dict(node, id='e'*24, change=dict(status='waiting'))]
    for path in ('/api/state', '/api/customers'):
        page.route(BASE + path, lambda r: r.fulfill(json=state))
    page.route(BASE + '/api/nodes', lambda r: r.fulfill(json=dict(nodes=nodes, active='local')))
    page.evaluate('load()')
    page.evaluate("showView('nodes')")
    pw.expect(page.locator('[data-convert-gateway]')).to_have_count(1)
    pw.expect(page.locator('[data-convert-node]')).to_have_count(1)
    for kind, key in [('node', NODE), ('tunnel', GATEWAY)]:
        page.click(f'[data-server-key="{kind}:{key}"] .server-tools > summary')


def reply(source='gateway', **changes):
    data = dict(code=CODE, source=source, target='gateway' if source == 'node' else 'node',
                host=HOSTS[source], port=443, expires_at=int(time.time()) + 600)
    return dict(data, **changes)


@pytest.mark.parametrize('source', ['gateway', 'node'])
def test_confirm_specific_server_and_copy_code_separately(panel, source):
    page, calls = panel
    requests = []

    def issue(route):
        req = route.request
        requests.append((req.method, req.post_data_json, req.headers.get('x-csrf-token')))
        route.fulfill(json=reply(source))

    page.route(ENDPOINT, issue)
    show_servers(page)
    selector = '[data-convert-' + source + ']'
    dialog = page.locator('#server-convert')
    code = page.locator('#conversion-code')
    for lang in LABELS:
        page.evaluate("code => {language = code; applyLanguage()}", lang)
        page.click(selector)
        pw.expect(dialog).to_be_visible()
        pw.expect(page.locator('#conversion-source')).to_have_text(
            ('North' if source == 'node' else 'West') + ' · ' + HOSTS[source] + ':443')
        pw.expect(page.locator('#conversion-warning')).to_have_text(page.evaluate("t('conversionWarning89')"))
        pw.expect(code).to_be_hidden()
        assert dialog.evaluate('d => d.scrollWidth <= d.clientWidth')
        page.click('#server-convert [data-close]')
        pw.expect(dialog).to_be_hidden()
        fits(page)
    assert not requests
    page.click(selector)
    page.click('#server-convert [type=submit]')
    pw.expect(code).to_have_value(CODE)
    pw.expect(page.locator('#server-convert [type=submit]')).to_be_hidden()
    assert dialog.evaluate('d => d.scrollWidth <= d.clientWidth')
    assert CODE not in page.content() and CODE not in page.url
    page.click('#conversion-copy-command')
    command = page.evaluate('window.copied')
    assert command.endswith("--" + reply(source)['target'] + " '" + BASE + "'")
    assert CODE not in command and 'install.sh' in command
    page.click('#conversion-copy-code')
    assert page.evaluate('window.copied') == CODE
    page.keyboard.press('Escape')
    pw.expect(dialog).to_be_hidden()
    pw.expect(code).to_have_value('')
    assert requests == [('POST', dict(source=source, id=NODE if source == 'node' else GATEWAY,
                                     host=HOSTS[source]), 'mock')]
    assert not [path for path, method, _ in calls if method != 'GET']


def test_conflicting_invalid_expired_and_stale_conversions(panel):
    page, _ = panel
    responses = [(409, dict(code='conversion_busy', error='busy')),
                 (200, reply(host='wrong.example.test')), (200, reply(expires_at=1))]
    requests = []

    def issue(route):
        requests.append(route.request.post_data_json)
        status, body = responses[len(requests) - 1]
        route.fulfill(status=status, json=body)

    page.route(ENDPOINT, issue)
    show_servers(page)
    page.click('[data-convert-gateway]')
    for key in ('conversion_busy', 'conversion_changed', 'conversionExpired89'):
        page.click('#server-convert [type=submit]')
        pw.expect(page.locator('#server-convert .modal-error')).to_have_text(page.evaluate('k=>t(k)', key))
        pw.expect(page.locator('#conversion-code')).to_have_value('')
        pw.expect(page.locator('#conversion-copy-command')).to_be_hidden()
    page.evaluate("cachedState.tunnel_policy.gateways[0].domain = 'changed.example.test'")
    page.click('#server-convert [type=submit]')
    pw.expect(page.locator('#server-convert .modal-error')).to_have_text(page.evaluate("t('conversion_changed')"))
    assert len(requests) == 3


def test_conversion_secret_is_erased_on_expiry(panel):
    page, _ = panel
    page.route(ENDPOINT, lambda route: route.fulfill(json=reply(expires_at=int(time.time()) + 3)))
    show_servers(page)
    page.click('[data-convert-gateway]')
    page.click('#server-convert [type=submit]')
    pw.expect(page.locator('#conversion-code')).to_have_value(CODE)
    pw.expect(page.locator('#conversion-code')).to_have_value('')
    pw.expect(page.locator('#conversion-install')).to_be_hidden()
    pw.expect(page.locator('#server-convert .modal-error')).to_have_text(page.evaluate("t('conversionExpired89')"))
    pw.expect(page.locator('#server-convert [type=submit]')).to_be_enabled()
