"""Replacement and retry dialogs use real Flask commands against an isolated registry."""
from types import SimpleNamespace

import pytest

from admin_fixture import bind_admin_session
from test_ac30_offline_replace import HOST, IP, fleet, gated, installed, offline, stage
from test_node_isolation import panel as node_call
from test_node_setup74 import setup
from test_ui_browser import BASE, LABELS, browser, dashboard, fits, panel, pw


@pytest.fixture
def operator(panel, gated, offline):
    page, _ = panel
    h, _, _, web = gated
    ctx = offline
    before = h.META.read_bytes(), h.PASSWD.read_bytes()
    admin = web.app.test_client()
    with admin.session_transaction(base_url=BASE) as session:
        bind_admin_session(web, session, 'admin', 'mock')
    requests = []

    def forward(route):
        req = route.request
        if req.method == 'POST':
            requests.append(req.post_data_json)
        response = admin.open(req.url.removeprefix(BASE), base_url=BASE, method=req.method,
                              json=req.post_data_json, headers={'X-CSRF-Token': req.headers['x-csrf-token']})
        route.fulfill(status=response.status_code, body=response.data, content_type=response.content_type)

    page.route(BASE + '/api/nodes', forward)
    page.route(f'{BASE}/api/nodes/{ctx.old.id}/setup', forward)
    dashboard(page)
    page.evaluate("showView('nodes')")
    card = page.locator(f'[data-node="{ctx.old.id}"]')
    pw.expect(card).to_be_visible()
    yield SimpleNamespace(ctx=ctx, h=h, page=page, requests=requests, card=card)
    assert before == (h.META.read_bytes(), h.PASSWD.read_bytes())
    assert h.load_nodes()['nodes'][ctx.old.id]['ip'] == '1.1.1.1'
    assert all('N1-' not in str(body) for body in requests)


def open_action(op, button):
    page = op.page
    page.evaluate('reloadAfterNodeWrite()')
    op.card.locator('[data-node-options]').click()
    page.click('#' + button)
    pw.expect(page.locator('#node-install')).to_be_visible()


def copied(page, selector):
    page.evaluate("window.copied = ''")
    page.click(selector)
    return page.evaluate('window.copied')


def verify_commands(op):
    page = op.page
    pw.expect(page.locator('#node-copy-code')).to_be_visible()
    pw.expect(page.locator('#node-renew-replace')).to_be_hidden()
    installer = copied(page, '#node-copy-command')
    assert " --node '" + BASE + "'" in installer and 'N1-' not in installer
    page.click('#node-retry-guide > summary')
    pw.expect(page.locator('#node-retry-guide p')).to_contain_text('401')
    retry = copied(page, '#node-copy-retry')
    assert retry == f"sudo /usr/local/sbin/any-node enroll '{BASE}' && sudo /usr/local/sbin/any-node sync"
    code = copied(page, '#node-copy-code')
    assert code.startswith('N1-' + op.ctx.old.id + '.') and code not in page.content()
    assert code not in page.evaluate('JSON.stringify([localStorage,sessionStorage])')
    assert code not in installer + retry and op.ctx.old.key not in installer + retry
    assert page.locator('#node-install').evaluate('d => d.scrollWidth <= d.clientWidth')
    fits(page)
    return code


def test_ip_only_can_be_changed_to_new_vps_without_cancelling_first(operator):
    op = operator
    page = op.page
    open_action(op, 'node-edit-ip')
    pw.expect(page.locator('#node-address-hint')).to_contain_text('aynı VPS')
    page.fill('#node-install [name=ip]', IP)
    page.click('#node-install-submit')
    pw.expect(page.locator('#node-renew-replace')).to_have_text('Yeni VPS’e geç')
    pw.expect(page.locator('#node-copy-code')).to_be_hidden()
    change = op.h.load_nodes()['nodes'][op.ctx.old.id]['change']
    assert change['action'] == 'address' and change['ip'] == IP
    page.click('#node-renew-replace')
    pw.expect(page.locator('#action-message')).to_contain_text(HOST)
    pw.expect(page.locator('#action-message')).to_contain_text(IP)
    page.click('#cancel-action')
    pw.expect(page.locator('#action-dialog')).to_be_hidden()
    assert len(op.requests) == 1
    assert op.h.load_nodes()['nodes'][op.ctx.old.id]['change'] == change
    page.click('#node-renew-replace')
    page.click('#submit-action')
    code = verify_commands(op)
    assert op.requests[1:] == [dict(action='renew_replace', change_id=change['id'])]
    staged = node_call(op.h, 'node_enroll', key=code[3:])
    assert staged['staged'] and staged['host'] == HOST
    page.evaluate('reloadAfterNodeWrite()')
    for item in ('copy-code', 'copy-command', 'retry-guide', 'renew-replace'):
        pw.expect(page.locator('#node-' + item)).to_be_hidden()


def test_explicit_cancellation_warns_then_new_setup_uses_the_same_node(operator):
    op = operator
    page = op.page
    stage(op.ctx)
    open_action(op, 'node-continue-setup')
    pw.expect(page.locator('#node-install-submit')).to_have_text('Güvenli geçiş')
    pw.expect(page.locator('#node-install-immediate')).to_have_text('Hemen geçir')
    page.click('#node-install-cancel')
    pw.expect(page.locator('#action-message')).to_contain_text('geçersiz')
    page.click('#cancel-action')
    pw.expect(page.locator('#action-dialog')).to_be_hidden()
    assert not op.requests
    page.click('#node-install-cancel')
    page.click('#submit-action')
    pw.expect(page.locator('#node-install')).to_be_hidden()
    assert node_call(op.h, 'sync_node', key=op.ctx.key) is None
    open_action(op, 'node-new-vps')
    pw.expect(page.locator('#node-install [name=operation]')).to_be_hidden()
    pw.expect(page.locator('#node-install [name=host]')).to_have_value(HOST)
    pw.expect(page.locator('#node-install [name=ip]')).to_have_value('')
    page.fill('#node-install [name=ip]', IP)
    page.click('#node-install-submit')
    code = verify_commands(op)
    assert [r['action'] for r in op.requests] == ['cancel', 'replace']
    assert 'scope' not in op.requests[-1]
    assert node_call(op.h, 'node_enroll', key=code[3:])['staged']


@pytest.mark.parametrize('expired', [False, True])
def test_one_time_code_lost_or_expired_can_be_reissued_once(operator, expired):
    op = operator
    page = op.page
    ticket = setup(op.h, op.ctx.old, 'replace', host=HOST, ip=IP)
    if expired:
        assert node_call(op.h, 'node_enroll', key=ticket['code'][3:])['staged']
        op.ctx.now += 3601
    open_action(op, 'node-continue-setup')
    for language in LABELS:
        page.evaluate('code => {language = code; applyLanguage()}', language)
        strings = page.evaluate('words[language]')
        pw.expect(page.locator('#node-install-help')).to_have_text(
            strings['nodeReplaceExpired' if expired else 'nodeCodeLost'])
        pw.expect(page.locator('#node-renew-replace')).to_have_text(strings['nodeRenew'])
        pw.expect(page.locator('#node-copy-command')).to_be_hidden()
        pw.expect(page.locator('#node-copy-code')).to_be_hidden()
        assert page.locator('#node-install').evaluate('d => d.scrollWidth <= d.clientWidth')
    page.click('#node-renew-replace')
    page.click('#submit-action')
    new_code = verify_commands(op)
    assert op.requests == [dict(action='renew_replace', change_id=ticket['change']['id'])]
    assert new_code != ticket['code']
    assert node_call(op.h, 'node_enroll', key=ticket['code'][3:]) is None
    assert node_call(op.h, 'node_enroll', key=new_code[3:])['staged']
    assert node_call(op.h, 'node_enroll', key=new_code[3:]) is None


def test_stale_review_cannot_revoke_a_just_exchanged_ticket(operator):
    op = operator
    page = op.page
    ticket = setup(op.h, op.ctx.old, 'replace', host=HOST, ip=IP)
    open_action(op, 'node-continue-setup')
    page.click('#node-renew-replace')
    pw.expect(page.locator('#action-dialog')).to_be_visible()
    enrolled = node_call(op.h, 'node_enroll', key=ticket['code'][3:])
    page.evaluate('reloadAfterNodeWrite()')
    page.click('#submit-action')
    pw.expect(page.locator('#node-install .modal-error')).to_contain_text('İstek değişti')
    assert not op.requests
    assert node_call(op.h, 'sync_node', key=enrolled['key'])['staged']


def test_safe_wait_keeps_ready_request_when_old_heartbeat_expires(operator):
    op = operator
    page = op.page
    stage(op.ctx, age=1)
    open_action(op, 'node-continue-setup')
    pw.expect(page.locator('#node-renew-replace')).to_be_hidden()
    page.click('#node-install-submit')
    page.click('#submit-action')
    error = page.locator('#node-install .modal-error')
    pw.expect(error).to_be_hidden()
    pw.expect(page.locator('#node-install-help')).to_contain_text('Oturumların bitmesi bekleniyor')
    pw.expect(page.locator('#node-install-immediate')).to_be_visible()
    assert not op.requests
    op.ctx.now += 66
    assert node_call(op.h, 'sync_node', key=op.ctx.key, **op.ctx.health)['staged']
    page.evaluate('reloadAfterNodeWrite()')
    pw.expect(page.locator('#node-install-submit')).to_be_hidden()
    pw.expect(page.locator('#node-install-immediate')).to_have_text('Hemen geçir')
    pw.expect(page.locator('#node-install-help')).to_contain_text('Oturumların bitmesi bekleniyor')
    pw.expect(error).to_be_hidden()
    pw.expect(page.locator('#node-renew-replace')).to_be_hidden()
    assert not op.requests
