"""Operator-initiated engine changes on synthetic offline node cards."""

from test_ui_browser import BASE, LABELS, browser, dashboard, fits, panel, pw


NODE = 'a' * 24
OTHER = 'b' * 24
CARD = f'[data-node="{NODE}"]'
BUTTON = CARD + ' [data-node-align]'
WAIT = CARD + ' [data-node-align-wait]'
CANCEL = CARD + ' [data-node-align-cancel]'
TICKET = 'd' * 24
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
    page.click(CARD + ' .node-tools summary')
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
    states = ('queued', 'waiting', 'running', 'installed', 'unchanged', 'expired', 'busy', 'rolled_back',
              'failed', 'platform', 'release', 'download', 'stage', 'verify', 'launch')
    texts = {phase: set() for phase in states}
    for language in LABELS:
        page.evaluate('lang => {language=lang; applyLanguage()}', language)
        messages = set()
        for phase in states:
            node['engine_sync'].update(phase=phase, available=phase in ('busy', 'failed', 'rolled_back'))
            render(page, data)
            pw.expect(page.locator(STATUS)).to_have_attribute('data-phase', phase)
            message = page.inner_text(STATUS)
            texts[phase].add(message)
            messages.add(message)
            pw.expect(page.locator(BUTTON)).to_have_count(int(node['engine_sync']['available']))
            pw.expect(page.locator(WAIT)).to_have_count(int(phase == 'busy'))
            pw.expect(page.locator(CANCEL)).to_have_count(0)
            fits(page)
            assert page.locator(CARD).evaluate('el => el.scrollWidth <= el.clientWidth')
        assert len(messages) == len(states)
    assert all(len(messages) == 4 for messages in texts.values())
    node.update(status='offline', engine_sync=dict(phase='installed', available=True))
    render(page, data)
    pw.expect(page.locator(STATUS)).to_have_attribute('data-phase', 'unknown')
    pw.expect(page.locator(BUTTON)).to_have_count(0)
    assert not [path for path, method, _ in calls if method != 'GET']


def test_platform_labels_are_optional_and_unsupported_disables_install(panel):
    page, _ = panel
    data, node = show(page)
    platform = page.locator(CARD + ' .node-engine-platform')
    pw.expect(platform).to_have_count(0)
    for code, label in [('ubuntu22', 'Ubuntu 22.04 amd64'), ('ubuntu24', 'Ubuntu 24.04 amd64')]:
        node['engine_platform'] = code
        render(page, data)
        pw.expect(platform).to_have_text(label)
        pw.expect(page.locator(BUTTON)).to_be_visible()
    node['engine_platform'] = 'unknown'
    render(page, data)
    pw.expect(platform).to_have_count(0)
    node.update(engine_platform='unsupported', engine_sync=dict(available=True, phase='busy'))
    render(page, data)
    labels = set()
    for language in LABELS:
        page.evaluate('lang => {language=lang; applyLanguage()}', language)
        labels.add(platform.inner_text())
        pw.expect(page.locator(BUTTON)).to_have_count(0)
        pw.expect(page.locator(WAIT)).to_have_count(0)
        fits(page)
    assert len(labels) == 4


def test_wait_and_cancel_are_separately_confirmed_for_the_busy_node(panel):
    page, calls = panel
    data, node = show(page)
    node.update(engine_platform='ubuntu22', engine_sync=dict(phase='busy', available=True))
    render(page, data)
    requests = []

    def align(route):
        req = route.request
        requests.append((req.url, req.method, req.post_data_json, req.headers['x-csrf-token']))
        if req.post_data_json == {'wait': True}:
            node['engine_sync'] = dict(phase='waiting', available=False, ticket=TICKET)
        else:
            node['engine_sync'] = dict(phase='', available=True)
        route.fulfill(json={'ok': True})

    page.route(BASE + '/api/nodes/*/align-engine', align)
    pw.expect(page.locator(BUTTON)).to_be_visible()
    pw.expect(page.locator(WAIT)).to_have_text('Boşalınca eşitle')
    for action, count in [(WAIT, 0), (CANCEL, 1)]:
        prompts = set()
        for language in LABELS:
            page.evaluate('lang => {language=lang; applyLanguage()}', language)
            page.click(action)
            dialog = page.locator('#action-dialog')
            pw.expect(dialog).to_be_visible()
            message = page.inner_text('#action-message')
            assert node['host'] in message and 'Node 7' in message and TICKET not in message
            if action == WAIT:
                assert all(text in message for text in ('24', '1.6.1', 'mobile-adaptive'))
            prompts.add(message)
            assert dialog.evaluate('el => el.scrollWidth <= el.clientWidth')
            page.click('#cancel-action')
            pw.expect(dialog).to_be_hidden()
        assert len(prompts) == 4 and len(requests) == count
        page.click(action)
        page.click('#submit-action')
        if action == WAIT:
            pw.expect(page.locator(STATUS)).to_have_attribute('data-phase', 'waiting')
            pw.expect(page.locator(BUTTON)).to_have_count(0)
            pw.expect(page.locator(WAIT)).to_have_count(0)
            pw.expect(page.locator(CARD + ' [data-node-update]')).to_be_disabled()
            pw.expect(page.locator(CANCEL)).to_be_visible()
        else:
            pw.expect(page.locator(BUTTON)).to_be_visible()
            pw.expect(page.locator(CANCEL)).to_have_count(0)
        fits(page)
    url = BASE + f'/api/nodes/{NODE}/align-engine'
    assert requests == [(url, 'POST', {'wait': True}, 'mock'), (url, 'POST', {'cancel': TICKET}, 'mock')]
    assert not [path for path, method, _ in calls if method != 'GET']


def test_wait_and_cancel_reject_invalid_tickets_and_changed_requests(panel):
    page, calls = panel
    data, node = show(page)
    for ticket in (None, TICKET.upper(), TICKET[:-1], TICKET + '\n', [TICKET], '<script>'):
        node['engine_sync'] = dict(phase='waiting', available=True, ticket=ticket)
        render(page, data)
        pw.expect(page.locator(CANCEL)).to_have_count(0)
        pw.expect(page.locator(BUTTON)).to_have_count(0)
    for action, change in [(WAIT, 'phase'), (WAIT, 'build'), (CANCEL, 'ticket'),
                           (CANCEL, 'phase'), (CANCEL, 'host')]:
        node['engine_sync'] = dict(phase='busy' if action == WAIT else 'waiting', available=True, ticket=TICKET)
        render(page, data)
        page.click(action)
        if change == 'build':
            data['local_engine']['build'] = 'mobile'
        elif change == 'ticket':
            node['engine_sync']['ticket'] = 'a' * 24
        elif change == 'host':
            node['host'] = 'replacement.example.test'
        else:
            node['engine_sync']['phase'] = 'failed' if action == WAIT else 'running'
        render(page, data)
        page.click('#submit-action')
        pw.expect(page.locator('#action-dialog')).to_be_hidden()
        pw.expect(page.locator('#toast')).to_contain_text('Kayıtlar değişti')
        page.evaluate('async () => {if (nodeRequest) await nodeRequest}')
    assert not [path for path, method, _ in calls if method != 'GET']


def test_mobile_video_action_separate_from_align(panel):
    page, calls = panel
    data, node = show(page)
    requests = []
    data['local_engine']['build'] = 'mobile-recovery'
    node.update(engine_platform='ubuntu22', version='1.8.80',engine=dict(data['local_engine']),
                engine_sync=dict(available=False, phase='',profile='video'),
                video_window=dict(events=2,seconds=40,active=1,links=3))
    def accept(route):
        requests.append(route.request.post_data_json)
        node["engine_sync"]["phase"] = "queued"
        route.fulfill(json={'ok': True})
    page.route(BASE + '/api/nodes/*/align-engine', accept)
    render(page, data)
    pw.expect(page.locator(CARD)).to_contain_text('1/3')
    for lang in LABELS:
        page.evaluate("lang => {language = lang; applyLanguage()}", lang)
        page.click(BUTTON)
        message = page.inner_text('#action-message')
        assert 'mobile-adaptive' in message and 'Node 7' in message and '{build}' not in message
        page.click('#cancel-action')
    page.click(BUTTON)
    page.click('#submit-action')
    pw.expect(page.locator(STATUS)).to_have_attribute('data-phase','queued')
    assert requests == [{'profile':'video'}]
    node['engine_sync']['phase'] = 'busy'
    render(page,data)
    page.click(WAIT)
    page.click('#submit-action')
    pw.expect(page.locator(STATUS)).to_have_attribute('data-phase','queued')
    assert requests[-1] == dict(profile='video',wait=True)
    node.update(engine_sync=dict(available=False, phase='installed', profile='restore'),
                engine=dict(version='1.6.1',build='mobile-adaptive'))
    render(page,data)
    page.click(BUTTON)
    assert 'mobile-recovery' in page.inner_text('#action-message')
    page.click('#submit-action')
    pw.expect(page.locator(STATUS)).to_have_attribute('data-phase','queued')
    assert requests[-1] == dict(profile='restore')
