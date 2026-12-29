"""Network-isolated rollback polling and node eligibility at mobile and desktop widths."""

from test_node_alignment_browser75 import BUTTON, CARD, render, show
from test_ui_browser import BASE, LABELS, browser, dashboard, panel, pw


def test_expired_request_stays_visible_without_blocking_single_batch_or_engine(panel):
    page, calls = panel
    data, node = show(page)
    data['nodes'][1]['status'] = 'offline'
    for status in ('waiting', 'syncing', 'ready', 'expired'):
        node['change'] = dict(id='f' * 24, action='replace', host='other.example.test', status=status)
        render(page, data)
        pw.expect(page.locator(CARD + ' .node-step')).to_contain_text('other.example.test')
        pw.expect(page.locator(CARD + ' [data-node-setup]')).to_be_visible()
        assert page.locator(CARD + ' [data-node-update]').is_enabled() == (status == 'expired')
        assert page.locator(BUTTON).is_visible() == (status == 'expired')
        assert page.locator('#node-batch-open').is_visible() == (status == 'expired')
    messages = set()
    for language in LABELS:
        messages.add(page.evaluate("""lang => {
            language = lang;
            return healthIncident({kind: 'node_sync', reason: 'node_syncing',
                                  domain: 'seven.example.test', state: 'open'}).textContent;
        }""", language))
    assert len(messages) == 4 and any('Güncel müşteri listesi' in msg for msg in messages)
    assert not [path for path, method, _ in calls if method != 'GET']


def start_rollback(page):
    posts = []
    dashboard(page)

    def rollback(route):
        posts.append((route.request.method, route.request.post_data_json))
        route.fulfill(json={'started': True, 'started_at': 300})

    page.route(BASE + '/api/versions/rollback', rollback)
    page.evaluate("""() => {
        const original = window.setTimeout;
        window.setTimeout = (fn, delay, ...args) =>
            original(fn, delay === 2500 ? 10 : delay, ...args);
        renderSnapshots(['1000000000','2000000000'].map(id => ({id,version:'1.8.74',name:'test'})));
        document.querySelectorAll('.rollback-button').forEach(button => button.click());
    }""")
    pw.expect(page.locator('#action-message')).to_have_text(page.evaluate("t('confirmRollback')"))
    page.click('#submit-action')
    return posts


def test_rollback_after_reconnect_excludes_stale_status_and_never_resubmits(panel):
    page, _ = panel
    polls = []

    def status(route):
        polls.append(route.request.method)
        if len(polls) == 1:
            return route.abort('connectionreset')
        if len(polls) == 2:
            return route.fulfill(status=503, body='restarting')
        if len(polls) == 3:
            return route.fulfill(json={'status': {'phase': 'rolled_back', 'updated_at': 299}})
        if len(polls) == 4:
            return route.fulfill(json={'status': {'phase': 'running', 'updated_at': 300}})
        return route.fulfill(json={'status': {'phase': 'failed', 'updated_at': 301, 'error': 'Mock failure'}})

    page.route(BASE + '/api/update/status', status)
    posts = start_rollback(page)
    pw.expect(page.locator('#toast')).to_have_text('Mock failure')
    pw.expect(page.locator('.rollback-button:disabled')).to_have_count(0)
    assert posts == [('POST', {'snapshot_id': '1000000000'})] and polls == ['GET'] * 5


def test_rollback_reloads_when_confirmed_after_failure_to_connect(panel):
    page, _ = panel
    polls = []

    def status(route):
        polls.append(route.request.method)
        if len(polls) == 1:
            return route.abort()
        return route.fulfill(json={'status': {'phase': 'rolled_back', 'updated_at': 302}})

    page.route(BASE + '/api/update/status', status)
    posts = start_rollback(page)
    pw.expect(page.locator('.rollback-button')).to_have_count(0)
    assert posts == [('POST', {'snapshot_id': '1000000000'})] and polls == ['GET', 'GET']


def test_unconfirmed_rollback_stops_polling_at_deadline_without_repeating_post(panel):
    page, _ = panel
    polls = []

    def status(route):
        polls.append(route.request.method)
        # Simulate the tab resuming after a long interruption.
        page.evaluate('() => {const old = Date.now(); Date.now = () => old + 310000}')
        route.abort()

    page.route(BASE + '/api/update/status', status)
    posts = start_rollback(page)
    pw.expect(page.locator('#toast')).to_have_text(page.evaluate("t('backupStatusUnknown')"))
    pw.expect(page.locator('.rollback-button:disabled')).to_have_count(0)
    assert posts == [('POST', {'snapshot_id': '1000000000'})] and polls == ['GET']


def test_expired_change_preserves_mobile_video_and_return_actions(panel):
    page, calls = panel
    data, node = show(page)
    data['local_engine']['build'] = 'mobile-recovery'
    node.update(engine_platform='ubuntu22', version='1.8.80',
                change=dict(id='a'*24, action='address', host='other.example.test', status='expired'))
    for profile, build in [('video','mobile-recovery'), ('restore','mobile-adaptive')]:
        node.update(engine=dict(data['local_engine'], build=build),
                    engine_sync=dict(available=False, phase='', profile=profile))
        for status in ('waiting', 'expired'):
            node['change']['status'] = status
            render(page, data)
            assert page.locator(BUTTON).is_visible() == (status == 'expired')
    assert all(method == 'GET' for _, method, _ in calls)
