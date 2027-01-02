"""Review an offline VPS replacement in the real panel UI, with intercepted local HTTP."""
import time

import pytest

from admin_fixture import bind_admin_session
from test_ac30_offline_replace import IP, fleet, gated, installed, offline, preview, stage
from test_node_isolation import panel as node_call
from test_ui_browser import BASE, LABELS, browser, dashboard, fits, panel, pw


NODE = '1' * 24
CHANGE = '2' * 24
REVISION = 'a' * 64
SETUP = BASE + '/api/nodes/' + NODE + '/setup'


@pytest.fixture
def replacement(panel):
    page, _ = panel
    change = dict(action='replace', host='east.example.test', ip='192.0.2.41',
                  status='ready', expires_at=int(time.time()) + 600,
                  id=CHANGE, offline_revision=REVISION)
    node = dict(id=NODE, name='Node 2', host=change['host'], port=443,
                status='offline', count=7, ip='192.0.2.40', change=change)
    posted = []
    page.route(BASE + '/api/nodes', lambda r: r.fulfill(json={'nodes':[node], 'active':NODE}))

    def apply(route):
        assert route.request.method == 'POST'
        assert route.request.headers['x-csrf-token'] == 'mock'
        posted.append(route.request.post_data_json)
        route.fulfill(json={'applied':True})

    page.route(SETUP, apply)
    dashboard(page)
    page.evaluate("showView('nodes')")
    card = page.locator(f'[data-node="{NODE}"]')
    card.locator('.server-tools > summary').click()
    card.locator('[data-node-setup]').click()
    pw.expect(page.locator('#node-install')).to_be_visible()
    return page, node, change, posted


def refresh(page):
    page.evaluate('reloadAfterNodeWrite()')


def test_switch_only_after_specific_consent_in_all_languages(replacement):
    page, _, change, posted = replacement
    submit = page.locator('#node-install-submit')
    for language in LABELS:
        page.evaluate('code => {language = code; applyLanguage()}', language)
        strings = page.evaluate('words[language]')
        pw.expect(submit).to_have_text(strings['nodeSwitchNow'])
        pw.expect(page.locator('#node-install-help')).to_have_text(strings['nodeOfflineHelp'])
        pw.expect(page.locator('#node-same-host')).to_be_hidden()
        pw.expect(page.locator('#node-copy-command')).to_be_hidden()
        assert page.locator('#node-install').evaluate('d => d.scrollWidth <= d.clientWidth')
        submit.click()
        pw.expect(page.locator('#submit-action')).to_have_text(strings['nodeOfflineConfirm'])
        for text in (change['host'], change['ip'], strings['nodeOfflineConsent']):
            pw.expect(page.locator('#action-message')).to_contain_text(text)
        assert page.locator('#action-dialog').evaluate('d => d.scrollWidth <= d.clientWidth')
        assert REVISION not in page.content()
        fits(page)
        page.click('#cancel-action')
        pw.expect(page.locator('#action-dialog')).to_be_hidden()
        assert not posted
    submit.click()
    refresh(page)  # Identical status during confirmation does not invalidate it.
    page.click('#submit-action')
    pw.expect(page.locator('#node-install')).to_be_hidden()
    assert posted == [dict(action='apply_offline', change_id=CHANGE, offline_revision=REVISION)]


def test_recheck_approval_on_source_target_or_proof_change(replacement):
    page, node, change, posted = replacement
    submit = page.locator('#node-install-submit')
    for obj, key, value in [(node, 'status', 'ready'), (change, 'ip', '192.0.2.45'),
                            (change, 'host', 'new.example.test'), (change, 'offline_revision', 'b'*64),
                            (change, 'status', 'expired')]:
        previous = obj[key]
        submit.click()
        pw.expect(page.locator('#submit-action')).to_have_text('Eski VPS kapalı, geçir')
        obj[key] = value
        refresh(page)
        obj[key] = previous
        refresh(page)  # The old approval is stale even when the status flips back.
        page.click('#submit-action')
        pw.expect(page.locator('#action-dialog')).to_be_hidden()
        pw.expect(page.locator('#node-install .modal-error')).to_contain_text('Geçiş yapılmadı')
        assert not posted
    submit.click()
    page.click('#submit-action')
    pw.expect(page.locator('#node-install')).to_be_hidden()
    assert len(posted) == 1


def test_offline_action_not_inferred_from_heartbeat_or_other_modes(replacement):
    page, node, change, posted = replacement
    submit = page.locator('#node-install-submit')
    for obj, key, value in [(node, 'status', 'ready'), (change, 'action', 'address'),
                            (change, 'offline_revision', 'short'), (change, 'offline_revision', None)]:
        previous = obj[key]
        obj[key] = value
        refresh(page)
        pw.expect(submit).to_have_text('Doğrula ve uygula')
        obj[key] = previous
    change['status'] = 'syncing'
    refresh(page)
    pw.expect(submit).to_be_hidden()
    change['status'] = 'ready'
    del change['offline_revision']
    refresh(page)
    pw.expect(page.locator('#node-same-host')).to_be_visible()
    submit.click()
    pw.expect(page.locator('#submit-action')).to_have_text('Onaylıyorum')
    page.click('#submit-action')
    pw.expect(page.locator('#node-install')).to_be_hidden()
    assert posted == [dict(action='apply', change_id=CHANGE)]


def test_cancel_is_separate_and_rejected_switch_never_retries(replacement):
    page, _, change, posted = replacement

    def stale(route):
        posted.append(route.request.post_data_json)
        route.fulfill(status=409, json={'error':'node_offline_changed'})

    page.route(SETUP, stale, times=1)
    page.click('#node-install-submit')
    page.click('#submit-action')
    pw.expect(page.locator('#node-install .modal-error')).to_contain_text('Geçiş yapılmadı')
    pw.expect(page.locator('#node-install-status')).to_contain_text(change['host'])
    assert posted == [dict(action='apply_offline', change_id=CHANGE, offline_revision=REVISION)]
    page.click('#node-install-cancel')
    page.click('#submit-action')
    pw.expect(page.locator('#node-install')).to_be_hidden()
    assert posted[1:] == [dict(action='cancel', change_id=CHANGE)]


@pytest.mark.parametrize('old_returns', [False, True])
def test_browser_to_flask_and_temporary_node_registry(panel, gated, offline, old_returns):
    """Only DNS/TLS and host services use fixtures. HTTP handlers and the commit run for real."""
    page, _ = panel
    h, _, _, web = gated
    ctx = offline
    stage(ctx)
    details = preview(ctx)
    before = h.META.read_bytes(), h.PASSWD.read_bytes()
    client = web.app.test_client()
    with client.session_transaction(base_url=BASE) as session:
        bind_admin_session(web, session, 'admin', 'mock')
    requests = []

    def forward(route):
        req = route.request
        if req.method == 'POST':
            requests.append(req.post_data_json)
            if old_returns:
                assert node_call(h, 'sync_node', key=ctx.old.key)['accounts']
        response = client.open(req.url.removeprefix(BASE), base_url=BASE, method=req.method,
                               json=req.post_data_json, headers={'X-CSRF-Token':req.headers['x-csrf-token']})
        if req.method == 'GET':
            # Simulate the older helper while upgrading the panel. Keep both
            # the original offline approval and the actual POST validation.
            listing = response.get_json()
            for node in listing['nodes']:
                change = node.get('change') or {}
                change.pop('replacement_revision', None)
                change.pop('sessions_in_use', None)
            return route.fulfill(status=response.status_code, json=listing)
        route.fulfill(status=response.status_code, body=response.data, content_type=response.content_type)

    page.route(BASE + '/api/nodes', forward)
    page.route(f'{BASE}/api/nodes/{ctx.old.id}/setup', forward)
    dashboard(page)
    page.evaluate("showView('nodes')")
    card = page.locator(f'[data-node="{ctx.old.id}"]')
    card.locator('.server-tools > summary').click()
    card.locator('[data-node-setup]').click()
    pw.expect(page.locator('#node-install-submit')).to_have_text('Şimdi geçir')
    page.click('#node-install-submit')
    pw.expect(page.locator('#action-message')).to_contain_text(IP)
    assert not requests
    page.click('#submit-action')
    if old_returns:
        pw.expect(page.locator('#node-install .modal-error')).to_contain_text('Geçiş yapılmadı')
        assert h.load_nodes()['nodes'][ctx.old.id]['ip'] == '1.1.1.1'
    else:
        pw.expect(page.locator('#node-install')).to_be_hidden()
        assert h.load_nodes()['nodes'][ctx.old.id]['ip'] == IP
        assert node_call(h, 'sync_node', key=ctx.old.key) is None
        assert set(node_call(h, 'sync_node', key=ctx.key)['accounts']) == {'alice'}
    assert requests == [dict(action='apply_offline', **details)]
    assert before == (h.META.read_bytes(), h.PASSWD.read_bytes())
