"""Operator-initiated engine changes on synthetic offline node cards."""

from test_ui_browser import BASE, LABELS, browser, dashboard, fits, panel, pw


NODE = 'a' * 24
OTHER = 'b' * 24
CARD = f'[data-node="{NODE}"]'
BUTTON = CARD + ' [data-node-align]'
STATUS = CARD + ' .node-engine-action [role=status]'


def show(page):
    node = dict(id=NODE, name='Node 7', host='seven.example.test', port=443, status='ready',
                engine_sync=dict(available=True, phase=''), engine_comparison='different',
                engine=dict(version='1.3.0', build='system'), version='1.8.75')
    data = dict(local_engine=dict(version='1.6.1', build='mobile-adaptive'),
                nodes=[node, dict(node, id=OTHER, host='other.example.test', engine_sync=None)],
                active='local', standby=OTHER)
    page.route(BASE + '/api/nodes', lambda r: r.fulfill(json=data))
    page.route(BASE + '/api/update*', lambda r: r.fulfill(json=dict(current='1.8.75', latest='1.8.76')))
    dashboard(page)
    page.evaluate("showView('nodes')")
    pw.expect(page.locator(BUTTON)).to_be_visible()
    return data, node


def render(page, data):
    page.evaluate('result => {nodeRouting=result; renderNodes()}', data)


def test_confirm_exact_node_and_refresh_without_agent_update(panel):
    page, calls = panel
    data, node = show(page)
    requests = []

    def align(route):
        req = route.request
        requests.append((req.url, req.method, req.post_data_json, req.headers['x-csrf-token']))
        node['engine_sync'].update(phase='queued', available=False)
        route.fulfill(json={'ok': True})

    page.route(BASE + '/api/nodes/*/align-engine', align)
    pw.expect(page.locator('[data-node-align]')).to_have_count(1)
    pw.expect(page.locator(CARD + ' [data-node-update]')).to_be_enabled()
    messages = set()
    for language in LABELS:
        page.evaluate("lang => {language = lang; applyLanguage()}", language)
        page.click(BUTTON)
        dialog = page.locator('#action-dialog')
        pw.expect(dialog).to_be_visible()
        msg = page.inner_text('#action-message')
        assert all(text in msg for text in ('Node 7', node['host'], '1.6.1', 'mobile-adaptive'))
        assert 'other.example.test' not in msg and '1.8.76' not in msg and '{build}' not in msg
        messages.add(msg)
        assert dialog.evaluate('el => el.scrollWidth <= el.clientWidth')
        page.click('#cancel-action')
        pw.expect(dialog).to_be_hidden()
    assert len(messages) == 4 and not requests
    page.click(BUTTON)
    page.click('#submit-action')
    pw.expect(page.locator(STATUS)).to_have_attribute('data-phase', 'queued')
    pw.expect(page.locator(BUTTON)).to_have_count(0)
    pw.expect(page.locator(CARD + ' [data-node-update]')).to_be_disabled()
    assert requests == [(BASE + f'/api/nodes/{NODE}/align-engine', 'POST', {}, 'mock')]
    assert not [path for path, method, _ in calls if method != 'GET']


def test_alignment_is_explicit_and_never_targets_replaced_or_busy_nodes(panel):
    page, calls = panel
    data, node = show(page)
    for event in ('changed', 'main', 'offline', 'removed'):
        page.click(BUTTON)
        if event == 'changed':
            node['host'] = 'replacement.example.test'
        elif event == 'main':
            data['local_engine']['build'] = 'mobile'
        elif event == 'offline':
            node['status'] = 'offline'
        else:
            data['nodes'].remove(node)
        render(page, data)
        page.click('#submit-action')
        pw.expect(page.locator('#action-dialog')).to_be_hidden()
        pw.expect(page.locator('#toast')).to_contain_text('Kayıtlar değişti')
        page.evaluate('async () => {if (nodeRequest) await nodeRequest}')
        node['status'] = 'ready'
        render(page, data)
    data['nodes'].append(node)
    for extra in [dict(status='pending'), dict(status='vpn'), dict(status='offline'),
                  dict(update=dict(phase='verifying')), dict(change=dict(id='waiting')),
                  dict(engine_sync=dict(phase='running', available=True)),
                  dict(engine_sync=dict(phase='', available=False)), dict(engine_sync=None)]:
        data['nodes'][-1] = dict(node, **extra)
        render(page, data)
        pw.expect(page.locator('[data-node-align]')).to_have_count(0)
    assert not [path for path, method, _ in calls if method != 'GET']


def test_alignment_status_localized_on_narrow_cards_and_stale_results(panel):
    page, calls = panel
    data, node = show(page)
    states = ('queued', 'running', 'installed', 'unchanged', 'expired', 'busy', 'rolled_back', 'failed')
    texts = {phase: set() for phase in states}
    for language in LABELS:
        page.evaluate('lang => {language=lang; applyLanguage()}', language)
        for phase in states:
            node['engine_sync'].update(phase=phase, available=phase in ('busy', 'failed', 'rolled_back'))
            render(page, data)
            pw.expect(page.locator(STATUS)).to_have_attribute('data-phase', phase)
            texts[phase].add(page.inner_text(STATUS))
            pw.expect(page.locator(BUTTON)).to_have_count(int(node['engine_sync']['available']))
            fits(page)
            assert page.locator(CARD).evaluate('el => el.scrollWidth <= el.clientWidth')
    assert all(len(messages) == 4 for messages in texts.values())
    node.update(status='offline', engine_sync=dict(phase='installed', available=True))
    render(page, data)
    pw.expect(page.locator(STATUS)).to_have_attribute('data-phase', 'unknown')
    pw.expect(page.locator(BUTTON)).to_have_count(0)
    assert not [path for path, method, _ in calls if method != 'GET']
