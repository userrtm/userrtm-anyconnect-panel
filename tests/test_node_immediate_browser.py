"""Both VPS replacement choices in Chromium, including real local admin and admission paths."""
import pytest

from admin_fixture import bind_admin_session
from test_ac30_offline_replace import IP, card, fleet, gated, installed, offline, stage
from test_ac30_offline_replace_browser import CHANGE, REVISION, SETUP, refresh, replacement
from test_node_isolation import panel as node_call
from test_session_admission import hook
from test_ui_browser import BASE, LABELS, browser, dashboard, fits, panel, pw


SAFE = '#node-install-submit'
NOW = '#node-install-immediate'
DIALOG = '#node-install'
PROOF = 'd' * 64


@pytest.fixture
def ready(replacement):
    page, node, change, posted = replacement
    node.update(status='ready', telemetry={'sessions': 1})
    change.pop('offline_revision')
    change.update(replacement_revision=PROOF, sessions_in_use=True)
    refresh(page)
    pw.expect(page.locator(SAFE)).to_have_text('Güvenli geçiş')
    pw.expect(page.locator(NOW)).to_have_text('Hemen geçir')
    return replacement


def test_distinct_explicit_consent_all_languages_and_widths(ready):
    page, node, change, posted = ready
    for language in LABELS:
        page.evaluate('code => {language = code; applyLanguage()}', language)
        strings = page.evaluate('words[language]')
        for choice, label in ((SAFE, 'nodeSafe'), (NOW, 'nodeImmediate')):
            pw.expect(page.locator(choice)).to_be_visible()
            pw.expect(page.locator(choice)).to_have_text(strings[label])
        assert page.locator(DIALOG).evaluate('d => d.scrollWidth <= d.clientWidth')
        page.click(NOW)
        pw.expect(page.locator('#submit-action.danger')).to_have_text(strings['nodeImmediateConfirm'])
        for item in (node['ip'], change['ip'], change['host'], strings['nodeImmediateConsent']):
            pw.expect(page.locator('#action-message')).to_contain_text(item)
        assert page.locator('#action-dialog').evaluate('d => d.scrollWidth <= d.clientWidth')
        assert PROOF not in page.content()
        fits(page)
        page.click('#cancel-action')
        pw.expect(page.locator('#action-dialog')).to_be_hidden()
        assert not posted


def test_no_immediate_on_wrong_operation_unready_or_missing_proof(ready):
    page, node, change, posted = ready
    for field, value in [('action', 'address'), ('status', 'syncing'), ('status', 'expired'),
                         ('replacement_revision', 'bad'), ('replacement_revision', None)]:
        previous = change[field]
        change[field] = value
        refresh(page)
        pw.expect(page.locator(NOW)).to_be_hidden()
        change[field] = previous
    # Fresh and stale sessions alike require the new explicit interruption choice.
    node['status'] = 'offline'
    change['offline_revision'] = REVISION
    refresh(page)
    pw.expect(page.locator(SAFE)).to_have_text('Güvenli geçiş')
    pw.expect(page.locator(NOW)).to_have_text('Hemen geçir')
    assert not posted


def test_altered_replacement_cannot_reuse_confirmation(ready):
    page, _, change, posted = ready
    page.click(NOW)
    pw.expect(page.locator('#action-dialog')).to_be_visible()
    change.update(ip='192.0.2.56', replacement_revision='e' * 64)
    refresh(page)
    page.click('#submit-action')
    pw.expect(page.locator('#node-install .modal-error')).to_be_visible()
    assert not posted


def start_wait(page):
    page.click(SAFE)
    pw.expect(page.locator('#action-dialog')).to_be_visible()
    page.click('#submit-action')
    pw.expect(page.locator(SAFE)).to_be_hidden()
    pw.expect(page.locator(NOW)).to_be_visible()
    pw.expect(page.locator('#node-install-help')).to_have_text(page.evaluate("t('nodeSafeWaiting')"))


@pytest.mark.parametrize('stop', ['close', 'changed', 'immediate', 'cancel'])
def test_leaving_safe_wait_disarms_it(ready, stop):
    page, _, change, posted = ready
    start_wait(page)
    refresh(page)
    assert not posted
    if stop == 'close':
        page.click('#node-install [data-close]')
        pw.expect(page.locator(DIALOG)).to_be_hidden()
    elif stop == 'changed':
        change['replacement_revision'] = 'e' * 64
    else:
        page.click(NOW if stop == 'immediate' else '#node-install-cancel')
        pw.expect(page.locator('#action-dialog')).to_be_visible()
    change['sessions_in_use'] = False
    refresh(page)
    if stop in ('immediate', 'cancel'):
        page.click('#cancel-action')
        pw.expect(page.locator(SAFE)).to_be_visible()
    refresh(page)
    assert not posted


def test_idle_safe_choice_has_no_interruption_override(ready):
    page, node, change, posted = ready
    node['telemetry']['sessions'] = 0
    change['sessions_in_use'] = False
    refresh(page)
    page.click(SAFE)
    pw.expect(page.locator('#action-message')).to_contain_text(page.evaluate("t('nodeSafeConsent')"))
    assert not posted
    page.click('#submit-action')
    pw.expect(page.locator(DIALOG)).to_be_hidden()
    assert posted == [dict(action='apply', change_id=CHANGE, replacement_revision=PROOF)]


@pytest.mark.parametrize('error', ['node_in_use', 'node_setup_dns'])
def test_safe_race_only_rechecks_sessions_and_cannot_loop(ready, error):
    page, node, change, posted = ready
    node['telemetry']['sessions'] = 0
    change['sessions_in_use'] = False
    refresh(page)

    def reject(route):
        posted.append(route.request.post_data_json)
        route.fulfill(status=409, json={'error': error})

    page.route(SETUP, reject)
    page.click(SAFE)
    page.click('#submit-action')
    if error == 'node_in_use':
        pw.expect(page.locator('#node-install-help')).to_have_text(page.evaluate("t('nodeSafeWaiting')"))
        assert len(posted) == 1
        refresh(page)
    pw.expect(page.locator('#node-install .modal-error')).to_be_visible()
    refresh(page)
    refresh(page)
    safe = dict(action='apply', change_id=CHANGE, replacement_revision=PROOF)
    assert posted == [safe] * (2 if error == 'node_in_use' else 1)


def test_rejected_immediate_never_retries_or_falls_back(ready):
    page, _, change, posted = ready

    def reject(route):
        posted.append(route.request.post_data_json)
        route.fulfill(status=409, json={'error': 'node_setup_stale'})

    page.route(SETUP, reject, times=1)
    page.click(NOW)
    page.click('#submit-action')
    pw.expect(page.locator('#node-install .modal-error')).to_be_visible()
    change['sessions_in_use'] = False
    refresh(page)
    refresh(page)
    assert posted == [dict(action='apply_immediate', change_id=CHANGE,
                           replacement_revision=PROOF, confirm_disconnect=True)]


@pytest.mark.parametrize('mode', ['immediate', 'safe'])
def test_live_source_to_flask_and_temporary_registry(panel, gated, offline, mode):
    """The old agent is still reporting in the same second as the confirmation."""
    page, _ = panel
    h, _, _, web = gated
    ctx = offline
    stage(ctx, age=0)
    ctx.old.agent.synchronize()
    row = card(ctx)
    assert row['status'] == 'ready' and row['change']['sessions_in_use'] is True
    payload = dict(change_id=ctx.change_id, replacement_revision=row['change']['replacement_revision'])
    before = h.META.read_bytes(), h.PASSWD.read_bytes()
    client = web.app.test_client()
    with client.session_transaction(base_url=BASE) as session:
        bind_admin_session(web, session, 'admin', 'mock')
    posted = []

    def forward(route):
        req = route.request
        if req.method == 'POST':
            posted.append(req.post_data_json)
        response = client.open(req.url.removeprefix(BASE), base_url=BASE, method=req.method,
                               json=req.post_data_json, headers={'X-CSRF-Token': req.headers['x-csrf-token']})
        route.fulfill(status=response.status_code, body=response.data, content_type=response.content_type)

    page.route(BASE + '/api/nodes', forward)
    page.route(f'{BASE}/api/nodes/{ctx.old.id}/setup', forward)
    dashboard(page)
    page.evaluate("showView('nodes')")
    server = page.locator(f'[data-node="{ctx.old.id}"]')
    server.locator('.server-tools > summary').click()
    server.locator('[data-node-setup]').click()
    if mode == 'immediate':
        page.click(NOW)
        pw.expect(page.locator('#action-message')).to_contain_text(IP)
        refresh(page)
        assert not posted
        page.click('#submit-action')
        payload.update(action='apply_immediate', confirm_disconnect=True)
    else:
        start_wait(page)
        refresh(page)
        assert not posted
        assert h.load_nodes()['nodes'][ctx.old.id]['ip'] == '1.1.1.1'
        ctx.old.traffic.live_sessions = lambda: []
        assert hook(ctx.old.traffic, 101, event='disconnect')
        ctx.old.agent.synchronize()
        assert card(ctx)['change']['sessions_in_use'] is False
        refresh(page)
        payload.update(action='apply')
    pw.expect(page.locator(DIALOG)).to_be_hidden()
    refresh(page)
    assert ctx.now == ctx.start and posted == [payload]
    assert h.load_nodes()['nodes'][ctx.old.id]['ip'] == IP
    assert node_call(h, 'sync_node', key=ctx.old.key) is None
    assert set(node_call(h, 'sync_node', key=ctx.key)['accounts']) == {'alice'}
    assert set(node_call(h, 'sync_node', key=ctx.other.key)['accounts']) == {'bob'}
    assert before == (h.META.read_bytes(), h.PASSWD.read_bytes())


def test_safe_choice_completes_on_normal_poll_without_manual_refresh(ready):
    page, _, change, posted = ready
    start_wait(page)
    change['sessions_in_use'] = False
    # A repaint based on the cached node list must never apply a change.
    page.evaluate("renderNodes()")
    assert not posted
    # Let the normal 3s interval run a due read, with no explicit operator action.
    page.evaluate("nextNodePoll = 0")
    pw.expect(page.locator(DIALOG)).to_be_hidden(timeout=10000)
    assert posted == [dict(action='apply', change_id=CHANGE, replacement_revision=PROOF)]
