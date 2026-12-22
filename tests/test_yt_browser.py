"""Private DNS administration in Chromium with the real Flask/helper and temporary files.

Only the public control-plane traffic is simulated. These are not live routing tests.
"""
import base64
import time
from types import SimpleNamespace

import pytest

from test_restore_integration import load_module
from test_tunnel_policy import call, customer, hub, installed
from test_ui_browser import BASE, LABELS, browser, fits, panel, pw


@pytest.fixture
def youtube(panel, hub, monkeypatch):
    page, _ = panel
    h = hub
    call(h, 'add_user', username='second', password='fixture')
    protected = {p: p.read_bytes() for p in (h.PASSWD, h.CONFIG, h.META, h.TUNNEL)}
    monkeypatch.setenv('PANEL_SECRET_KEY', 'youtube-browser-fixture')
    monkeypatch.setenv('PANEL_DB', str(h.PANEL_DATABASE))
    web = load_module('yt_web', 'app.py')

    def helper(req):
        try:
            return h.locked_action(req)
        except ValueError as exc:
            raise RuntimeError(str(exc)) from exc

    web.helper = helper
    client = web.app.test_client()
    with client.session_transaction(base_url=BASE) as session:
        session.update(admin='alice', csrf='mock', login_at=time.time())
    writes = []

    def intercept(route):
        req = route.request
        if req.method == 'POST':
            writes.append(req.post_data_json)
        response = client.open('/api/youtube', base_url=BASE, method=req.method, json=req.post_data_json,
                               headers={'X-CSRF-Token': req.headers.get('x-csrf-token', '')})
        route.fulfill(status=response.status_code, body=response.data, content_type=response.content_type)

    page.route(BASE + '/api/youtube', intercept)
    page.goto(BASE)
    page.click('#panel-menu > summary')
    assert page.locator('a[href="#youtube"]').count() == 0
    page.click('a[href="#settings"]')
    page.click('#adguard-home > summary')
    page.wait_for_selector('#yt-add')
    yield SimpleNamespace(page=page, client=client, h=h, writes=writes, version=web.PANEL_VERSION)
    assert all(p.read_bytes() == data for p, data in protected.items())


def add_exit(page):
    page.click('#yt-add')
    page.fill('#yt-name', 'Tiran <img src=x onerror=alert(1)>')
    page.fill('#yt-endpoint', '8.8.4.4')
    page.click('#yt-create [type=submit]')
    page.wait_for_selector('#yt-detail')
    assert not page.locator('#adguard-home img').count()
    assert page.get_attribute('#yt-toggle', 'aria-checked') == 'false'
    assert page.is_disabled('#yt-toggle')


def save_pilot(page):
    page.check('#yt-sources input[value=main]')
    page.fill('#yt-sources input[type=text]', '9.9.9.9')
    page.check('#yt-users input[value=alice]')
    page.click('#yt-save')
    page.wait_for_selector('[data-pair=main]')


def sync(client, role, public, secret, state):
    report = dict(role=role, public_key=public, state=state, sessions=1, ping_ms=37,
                  rx_bps=12000000, tx_bps=2000000, day_bytes=1000000000,
                  month_bytes=54000000000, version='1.8.41', dns_only=True)
    response = client.post('/api/youtube/sync', base_url=BASE, json=report,
                           headers={'Authorization': 'Bearer ' + secret})
    assert response.status_code == 200
    return response.json['config']


def pair_host(ui, machine, role, index):
    page, client = ui.page, ui.client
    page.click(f'[data-pair="{machine}"]')
    page.wait_for_selector('#yt-code')
    code = page.input_value('#yt-code')
    assert code
    page.click('#yt-copy-command')
    command = page.evaluate('window.copied')
    assert '--adguard-' + role in command and 'v' + ui.version in command
    assert BASE in command and code not in command
    page.click('#yt-copy-code')
    assert page.evaluate('window.copied') == code
    assert code not in page.url + page.evaluate('JSON.stringify([localStorage,sessionStorage])')
    fits(page)
    page.click('#yt-pair [type=submit]')
    pw.expect(page.locator('#yt-code')).to_have_value('')
    public = base64.b64encode(bytes([index]) * 32).decode()
    response = client.post('/api/youtube/enroll', base_url=BASE, json=dict(role=role, public_key=public),
                           headers={'Authorization': 'Bearer ' + code})
    assert response.status_code == 200
    params = client, role, public, response.json['key']
    assert not sync(*params, 'off')['enabled']
    return params


def test_youtube_setup_single_customer_telemetry_and_opt_in(youtube):
    ui = youtube
    page = ui.page
    add_exit(page)
    save_pilot(page)
    assert ui.writes[-1]['users'] == ['alice']
    assert not ui.writes[-1]['enabled']
    bridge = pair_host(ui, 'exit', 'exit', 1)
    germany = pair_host(ui, 'main', 'source', 2)
    page.click('#yt-refresh')
    page.click('#yt-toggle')
    page.click('#submit-action')
    toggle = page.locator('#yt-toggle')
    pw.expect(toggle).to_have_attribute('aria-checked', 'true')
    assert page.is_disabled('[data-pair=exit]')
    assert page.is_disabled('#yt-delete')
    assert sync(*bridge, 'ready')['enabled']
    assert sync(*germany, 'ready')['users'] == ['alice']
    page.click('#yt-refresh')
    stats = page.locator('#yt-links dl:visible dd')
    pw.expect(stats).to_have_text(['37 ms', '1', '12 Mbps', '2 Mbps', '1 GB', '54 GB'])
    fits(page)
    sync(*germany, 'fallback')
    page.click('#yt-refresh')
    pw.expect(page.locator('.yt-status').last).to_have_text(page.evaluate("t('ytFallback')"))
    pw.expect(stats.first).to_have_text('—')
    page.click('#yt-toggle')
    pw.expect(toggle).to_have_attribute('aria-checked', 'false')
    page.check('#yt-users input[value=second]')
    page.click('#yt-save')
    page.wait_for_selector('#yt-tested')
    assert toggle.is_disabled()
    page.check('#yt-tested')
    page.click('#yt-toggle')
    page.click('#submit-action')
    pw.expect(toggle).to_have_attribute('aria-checked', 'true')
    assert ui.writes[-1]['tested'] is True
    assert set(sync(*germany, 'ready')['users']) == {'alice', 'second'}
    page.click('#yt-toggle')
    pw.expect(toggle).to_have_attribute('aria-checked', 'false')
    page.click('#yt-cleanup summary')
    page.click('#yt-copy-uninstall')
    assert page.evaluate('window.copied').endswith('--remove')
    page.click('#yt-delete')
    page.click('#submit-action')
    pw.expect(page.locator('#yt-detail')).to_be_hidden()
    assert not call(ui.h, 'youtube_view')['exits']


def test_youtube_edit_survives_poll_and_stale_state(youtube):
    ui = youtube
    page = ui.page
    add_exit(page)
    page.check('#yt-sources input[value=main]')
    page.fill('#yt-sources input[type=text]', '9.9.9.9')
    page.check('#yt-users input[value=alice]')
    page.evaluate('ytPanel.load()')
    assert page.is_checked('#yt-users input[value=alice]')
    for code in LABELS:
        page.click('#panel-menu > summary')
        page.select_option('#language-select', code)
        page.click('#theme-toggle')
        page.click('#panel-menu > summary')
        assert page.inner_text('#view-title') == page.evaluate("t('settings')")
        assert page.input_value('#yt-sources input[type=text]') == '9.9.9.9'
        assert page.is_checked('#yt-users input[value=alice]')
        fits(page)
    # A second exit in another tab invalidates the form. Never apply silently.
    current = call(ui.h, 'youtube_view')
    call(ui.h, 'youtube_admin', data=dict(op='add', revision=current['revision'], name='Second',
                                         endpoint='1.0.0.1', port=51986))
    page.evaluate('ytPanel.load()')
    pw.expect(page.locator('#yt-error')).to_have_text(page.evaluate("t('ytStale')"))
    assert page.is_disabled('#yt-save')
    assert page.input_value('#yt-sources input[type=text]') == '9.9.9.9'
    page.click('#yt-refresh')
    page.click('#submit-action')
    pw.expect(page.locator('#yt-select option')).to_have_count(2)
    assert not page.is_checked('#yt-users input[value=alice]')
    assert page.is_disabled('#yt-save')
    assert [op['op'] for op in ui.writes] == ['add']

def test_public_preset_is_not_a_global_save(youtube):
    page = youtube.page
    writes = []
    page.on('request', lambda request: writes.append(request.url) if request.method == 'POST' else None)
    page.click('#adguard-preset')
    assert page.input_value('#dns-input').splitlines() == ['94.140.14.14', '94.140.15.15']
    assert not any('/api/dns' in url for url in writes)
    assert not youtube.writes
    assert 'YouTube' not in page.inner_text('#settings')
    fits(page)


def test_migration_copies_correct_update_without_reenroll(youtube):
    ui, page = youtube, youtube.page
    add_exit(page)
    save_pilot(page)
    pair_host(ui, 'exit', 'exit', 1)
    pair_host(ui, 'main', 'source', 2)
    import json
    state = json.loads(ui.h.YT_RUNTIME.read_bytes())
    for slot in state.values():
        slot['stats'].pop('dns_only', None)
        slot['stats']['version'] = '1.8.40'
    ui.h.YT_RUNTIME.write_text(json.dumps(state))
    page.click('#yt-refresh')
    pw.expect(page.locator('[data-pair=exit]')).to_have_attribute('data-upgrade', 'exit')
    assert page.is_disabled('#yt-toggle')
    size = len(ui.writes)
    for name, role in [('exit', 'exit'), ('main', 'source')]:
        page.click(f'[data-pair={name}]')
        copied = page.evaluate('window.copied')
        assert '--adguard-' + role + ' ' + BASE in copied
        assert '--reenroll' not in copied and 'v1.8.41' in copied
        assert not page.locator('#yt-pair').is_visible()
    assert len(ui.writes) == size
    fits(page)
