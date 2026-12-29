"""Source-based reassignment and retirement in Chromium with isolated panel files."""
import time

import pytest

from test_multi_tunnel51 import access
from test_tunnel_dashboard import dashboard15
from test_tunnel_policy import ONE, TWO, assign, call, card, customer, hub, installed, policy, publish, ref
from test_ui_browser import BASE, LABELS, browser, fits, panel, pw, tunnel_dashboard


@pytest.fixture
def source(dashboard15):
    """Two single grants, one backup grant and one wildcard on the second gateway."""
    page, h = dashboard15.page, dashboard15.h
    before = {path: path.read_bytes() for path in (h.META, h.TUNNEL)}
    try:
        enrollment = call(h, 'tunnel_enroll', domain=TWO, public_ip='1.1.1.1', automatic=True)
        call(h, 'tunnel_sync', key=enrollment['key'], wireguard_key='B' * 43 + '=',
             forwarding_ready=True, checks={'wg_handshake': True, 'wg_handshake_at': int(time.time())})
        publish(h, TWO)
        assign(h, TWO, 'paid02', 'paid03')
        access(h, 'add', [TWO], names=['paid04'])
        access(h, 'all', names=['paid05'])
        assert card(h, TWO)['count'] == 4
        posts = []
        page.on('request', lambda req: posts.append((req.url.removeprefix(BASE), req.post_data_json))
                if req.method == 'POST' else None)
        page.click('#refresh-nodes')
        pw.expect(page.locator(f'[data-source-id="{TWO}"]')).to_be_enabled()
        page.click(f'[data-server-key="tunnel:{TWO}"] .server-tools > summary')
        yield page, h, posts
    finally:
        for path, data in before.items():
            path.write_bytes(data)


def member(page, name):
    return page.locator('#access-members label').filter(has_text=name).locator('input[type=checkbox]')


def preview(page):
    page.click('#access-submit')
    pw.expect(page.locator('#access-changes')).to_be_visible()
    pw.expect(page.locator('#action-title')).to_have_text('Bu işlemi onaylıyor musun?')
    pw.expect(page.locator('#submit-action')).to_have_text('Onaylıyorum')


def commit(page):
    page.click('#submit-action')
    pw.expect(page.locator('#access-dialog')).to_be_hidden()


def test_filtered_transfer_preserves_other_members_and_rechecks_after_edit(source):
    page, h, posts = source
    before = h.load_meta()['users']
    revision = policy(h)['revision']
    page.click(f'[data-source-id="{TWO}"]')
    pw.expect(page.locator('#access-members input')).to_have_count(4)
    assert not page.locator('#access-members input:checked').count()
    assert page.input_value('#access-source-mode') == 'transfer'
    assert page.input_value('#access-destination') == ''
    page.fill('#access-search', 'paid02')
    page.click('#access-select')
    page.fill('#access-search', '')
    assert page.locator('#access-members input:checked').count() == 1
    assert '1' in page.inner_text('#access-count')
    page.select_option('#access-destination', ONE)
    preview(page)
    assert posts == [('/api/tunnel-access', dict(mode='transfer', tunnels=[TWO, ONE], preview=True,
                      general_if_last=False, members=[ref(h, 'paid02')], revision=revision))]
    assert h.load_meta()['users'] == before
    page.click('#cancel-action')
    member(page, 'paid03').check()
    assert page.is_hidden('#access-changes') and member(page, 'paid02').is_checked()
    preview(page)
    pw.expect(page.locator('#access-change-list li')).to_have_count(2)
    for text in ('paid02', 'paid03', ONE, TWO):
        assert text in page.inner_text('#access-change-list')
    commit(page)
    token = posts[-1][1]['preview_token']
    assert len(token) == 72
    assert posts[-1][1] == dict(posts[-2][1], preview=False, preview_token=token)
    assert [path for path, _ in posts] == ['/api/tunnel-access'] * 3
    assert (card(h, TWO)['count'], card(h, ONE)['count']) == (2, 15)
    after = h.load_meta()['users']
    assert after.keys() == before.keys()
    for name in before:
        if name in ('paid02', 'paid03'):
            assert after[name] == dict(before[name], tunnel=ONE)
        else:
            assert after[name] == before[name]


def test_detach_keeps_other_grants_and_includes_last_grant_consent(source):
    page, h, posts = source
    page.click(f'[data-tunnel-id="{TWO}"]')
    pw.expect(page.locator('#tunnel-empty')).to_be_visible()
    assert not page.is_visible('#tunnel-retire')
    page.click('#tunnel-empty')
    page.select_option('#access-source-mode', 'detach')
    member(page, 'paid04').check()
    preview(page)
    assert posts[-1][1]['general_if_last'] is False
    assert page.is_hidden('#access-last-text')
    page.click('#cancel-action')
    member(page, 'paid02').check()
    preview(page)
    pw.expect(page.locator('#access-last-text')).to_contain_text('1 müşteri genel VPN erişimine geçecek')
    page.keyboard.press('Escape')
    pw.expect(page.locator('#access-submit')).to_be_enabled()
    assert len(posts) == 2 and all(body['preview'] for _, body in posts)
    assert card(h, TWO)['count'] == 4
    assert member(page, 'paid02').is_checked() and member(page, 'paid04').is_checked()
    preview(page)
    assert posts[-1][1]['mode'] == 'detach' and posts[-1][1]['tunnels'] == [TWO]
    assert posts[-1][1]['general_if_last'] is True
    assert page.evaluate("t('tunnelReleased')") in page.inner_text('#access-change-list')
    commit(page)
    accounts = h.load_meta()['users']
    assert not accounts['paid02'].get('tunnel')
    assert accounts['paid03']['tunnel'] == TWO
    assert h.selected_tunnels(accounts['paid04']) == [ONE]
    assert accounts['paid05']['tunnel_all']


def test_preview_is_invalid_after_another_admin_changes_the_policy(source):
    page, h, posts = source
    page.click(f'[data-source-id="{TWO}"]')
    page.click('#access-select')
    pw.expect(page.locator('#access-wildcard-warning')).to_be_visible()
    page.click('#access-clear')
    assert not page.locator('#access-members input:checked').count()
    assert page.is_hidden('#access-wildcard-warning')
    member(page, 'paid02').check()
    page.select_option('#access-destination', ONE)
    preview(page)
    access(h, 'add', [TWO], names=['paid07'])
    page.evaluate('load()')
    page.click('#submit-action')
    pw.expect(page.locator('#access-error')).to_have_text(page.evaluate("t('tunnel_changed')"))
    assert len(posts) == 1 and posts[0][1]['preview']
    assert page.is_hidden('#access-changes') and card(h, TWO)['count'] == 5


def test_wildcard_only_retirement_does_not_unrestrict_or_delete_customers(source):
    page, h, posts = source
    page.click(f'[data-source-id="{TWO}"]')
    page.click('#access-direct')
    assert page.locator('#access-members input:checked').count() == 3
    assert not member(page, 'paid05').is_checked()
    assert page.is_hidden('#access-wildcard-warning')
    page.select_option('#access-destination', ONE)
    preview(page)
    commit(page)
    revision = policy(h)['revision']
    page.wait_for_function('revision => cachedState.tunnel_policy.revision === revision', arg=revision)
    assert card(h, TWO)['count'] == 1
    state = h.load_tunnels()['gateways'][TWO]
    customers = h.load_meta()['users']
    assert customers['paid05']['tunnel_all']
    page.click(f'[data-tunnel-id="{TWO}"]')
    page.click('#tunnel-retire')
    pw.expect(page.locator('#action-message')).to_contain_text(TWO)
    page.click('#cancel-action')
    assert len(posts) == 2 and card(h, TWO)['managed']
    page.click('#tunnel-retire')
    with page.expect_response(BASE + '/api/tunnel/remove') as response:
        page.click('#submit-action')
    assert response.value.status == 200
    assert [path for path, _ in posts] == ['/api/tunnel-access'] * 2 + ['/api/tunnel/remove']
    assert posts[-1][1] == dict(gateway=TWO, force=False, registration=h.tunnel_registration(state),
                                revision=revision, retire=True)
    assert h.load_meta()['users'] == customers
    assert card(h, ONE)['count'] == 15
    gateway = h.load_tunnels()['gateways'].get(TWO)
    assert gateway is None or gateway['removing']


def test_unavailable_source_only_offers_other_ready_managed_targets_in_all_languages(panel):
    page, calls = panel
    registry = tunnel_dashboard(page)
    registry['gateways'][0].update(ready=False, eligible=True)
    page.evaluate('load()')
    page.evaluate("showView('nodes')")
    page.click('[data-server-key="tunnel:old"] .server-tools > summary')
    translations = set()
    for language in LABELS:
        page.click('#panel-menu > summary')
        page.select_option('#language-select', language)
        page.click('#panel-menu > summary')
        page.click('[data-source-id="old"]')
        translations.add(page.inner_text('#access-source-mode'))
        assert page.locator('#access-destination option:enabled').evaluate_all(
            'options => options.map(o=>o.value).filter(Boolean)') == ['next']
        page.click('#access-select')
        assert page.locator('#access-members input:checked').count() == 12
        page.select_option('#access-source-mode', 'detach')
        fits(page)
        assert page.locator('#access-dialog').evaluate('el => el.scrollWidth <= el.clientWidth')
        page.click('#access-cancel')
    assert len(translations) == len(LABELS)
    page.click('#gateway-bulk-access')
    assert page.is_hidden('#access-source-mode') and page.is_hidden('#access-last-text')
    assert page.locator('#access-members input:checked').count() == 0
    assert all(method == 'GET' for _, method, _ in calls)
