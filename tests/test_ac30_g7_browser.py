"""Capacity and low-disk notices in the real dashboard, with local intercepted requests."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, closing
from threading import Event, Timer

import pytest

from test_admin_revocation import installed, panel as webapp, sign_in
from test_ac30_g7_storage import storage
from test_ui_browser import BASE, LABELS, browser, dashboard, fits, panel, pw


def test_capacity_independent_of_disk_and_refresh(panel):
    page, calls = panel
    data = dict(total_bytes=10**10, free_bytes=8*10**9, used_bytes=2*10**9, snapshot_count=4,
                snapshot_bytes=10000, keep=0, warning=False, local_count=8, local_zip_count=2,
                local_bytes=10001, capacity_warning=True, capacity_kind='customer',
                capacity_percent=82, capacity_remaining=18000)
    page.route(BASE + '/api/versions/storage', lambda r: r.fulfill(json=data))
    dashboard(page)
    page.evaluate("showView('settings')")
    page.click('#storage-alert button')
    warning = page.locator('#storage-warning')
    for language in LABELS:
        page.evaluate("code => {language = code; applyLanguage()}", language)
        pw.expect(warning).to_be_visible()
        assert page.evaluate("t('capacityCustomer')") in warning.inner_text()
        assert page.evaluate("t('storageWarning')") not in warning.inner_text()
        assert '82' in page.inner_text('#storage-capacity')
        assert 'ZIP' in page.inner_text('#storage-local')
        fits(page)
    data.update(warning=True, capacity_kind='zip', capacity_percent=95)
    page.click('#storage-refresh')
    pw.expect(warning).to_contain_text(page.evaluate("t('storageWarning')"))
    assert page.evaluate("t('capacityZip')") in warning.inner_text()
    data.update(warning=False, capacity_kind='unknown')
    page.click('#storage-refresh')
    pw.expect(warning).to_have_text(page.evaluate("t('capacityUnknown')"))
    assert not page.is_visible('#storage-capacity')
    data.update(capacity_warning=False, capacity_kind='file', capacity_percent=10)
    page.click('#storage-refresh')
    pw.expect(warning).to_be_hidden()
    assert not page.is_visible('#storage-alert')
    assert all(method != 'POST' for _, method, _ in calls)


@pytest.mark.parametrize("journal", ["wal", "delete"])
def test_two_browser_profiles_lose_backup_access_on_password_change(browser, webapp, installed, journal):
    check_profiles(browser, webapp, installed, journal)


def diagnose_slow_admin_database_copy(browser, webapp, installed):
    """Run separately. A rollback-journal reader outlives the admin write timeout."""
    check_profiles(browser, webapp, installed, "delete", stalled=True)


def check_profiles(browser, webapp, installed, journal, stalled=False):
    """Cookie stores belong to Chromium. All HTTP requests terminate in the temporary Flask app."""
    h = installed
    with closing(webapp.db()) as con:
        assert con.execute("PRAGMA journal_mode=" + journal).fetchone()[0] == journal
    h.META.write_text('{"users":{"alice":{"status":"active","max_same_clients":1}}}')
    h.PASSWD.write_text('alice:*:fixture\n')
    (h.USER_CONFIG_DIR / 'alice').write_text('max-same-clients = 1\n')
    webapp.helper = lambda payload: storage(h) if payload == {'op': 'snapshot_storage'} else {}
    endpoint = BASE + '/api/versions/storage'
    name = webapp.app.config['SESSION_COOKIE_NAME']
    admin = webapp.app.test_client(use_cookies=False)

    def serve(route):
        req = route.request
        if req.url not in (endpoint, BASE + '/api/admin/password'):
            return route.abort()
        headers = {n: v for n, v in req.all_headers().items()
                   if n in ('cookie', 'x-csrf-token', 'content-type')}
        reply = admin.open(req.url[len(BASE):], base_url=BASE, method=req.method,
                           headers=headers, data=req.post_data_buffer)
        return route.fulfill(status=reply.status_code, headers=dict(reply.headers), body=reply.data)

    copying, finish = Event(), Event()
    copy = h.backup_database_bytes

    def pause(path, **kwargs):
        if path == h.PANEL_DATABASE:
            copying.set()
            assert finish.wait(20)
        return copy(path, **kwargs)

    h.backup_database_bytes = pause
    key = h.telegram_key({'encryption': h.new_telegram_key('fixture-only')})
    with ExitStack() as stack, ThreadPoolExecutor(max_workers=1) as pool:
        profiles = []
        for width in (360, 1440):
            context = stack.enter_context(browser.new_context(viewport={'width': width, 'height': 850}))
            signed, token = sign_in(webapp)
            cookie = signed.get_cookie(name, domain='panel.example.test')
            context.add_cookies([dict(name=name, value=cookie.value, url=BASE, secure=True, httpOnly=True)])
            context.route('**/*', serve)
            page = context.new_page()
            page.set_default_timeout(15000)
            profiles.append((page, token))
        job = pool.submit(h.create_backup, live=True, telegram_encryption=key)
        try:
            assert copying.wait(5)
            for page, _ in profiles:
                assert page.goto(endpoint).status == 200
            first, csrf = profiles[0]
            if journal == 'delete' and not stalled:
                # The default rollback journal lets the writer commit after the reader finishes.
                timer = Timer(0.35, finish.set)
                timer.start()
                stack.callback(timer.cancel)

            def change():
                return first.evaluate("""async token => (await fetch('/api/admin/password', {
                method:'POST', headers:{'X-CSRF-Token':token, 'Content-Type':'application/json'},
                body:JSON.stringify({current:'before', new:'Testing-only-2026!'})
            })).status""", csrf)

            status = change()
            if status != 200:
                finish.set()
                job.result(timeout=10)
                assert change() == 200  # A retry succeeds once the reader is gone.
            for page, _ in profiles:
                assert page.goto(endpoint).status == 401
            assert status == 200, "The initial password change failed while SQLite was being copied"
            if journal == 'wal':
                assert not job.done()
        finally:
            finish.set()
        path, data = job.result(timeout=10)
        assert path.suffix == '.ugbackup' and path.read_bytes() == data
