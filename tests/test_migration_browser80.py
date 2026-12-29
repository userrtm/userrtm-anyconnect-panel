"""Use the actual dashboard with intercepted HTTPS requests and synthetic backups."""
from test_ui_browser import BASE, LABELS, browser, dashboard, fits, panel, pw


ROOT = BASE + '/api/backups/migration/'
KEY = 'temporary laboratory passphrase'
FILE = dict(name='source.ugbackup', mimeType='application/octet-stream', buffer=b'UGMIGRAT\x01\x01fixture')
REVIEW = dict(panel_version='1.8.80', users=50000, tunnels=7, nodes=3, limits=38, usage_rows=15,
              hub=True, files=9876, bytes=12345678, ready=True, token='b' * 64, blockers=[])


def open_wizard(page, target=False):
    dashboard(page)
    page.evaluate("openSetting('telegram-backups')")
    page.click('#migration > summary')
    if target:
        page.click('[aria-controls="migration-target"]')
        page.set_input_files('#migration-file', FILE)


def trial(page):
    page.fill('#migration-key', KEY)
    page.click('#migration-preview')
    pw.expect(page.locator('#migration-review')).to_be_visible()
    assert not page.input_value('#migration-key')


def check_private(page):
    view = page.evaluate('JSON.stringify([cachedState,localStorage,sessionStorage,document.body.innerText])')
    assert KEY not in view and REVIEW['token'] not in view and 'internal details' not in view


def test_download_has_separate_password_and_never_uses_telegram(panel):
    page, calls = panel
    requested = []
    filename = 'userrtm-migration-20261229-123456.ugbackup'

    def download(route):
        requested.append((route.request.method, route.request.headers.get('x-csrf-token'), route.request.post_data_json))
        route.fulfill(content_type=FILE['mimeType'], body=FILE['buffer'],
                      headers={'Content-Disposition': 'attachment; filename="' + filename + '"'})

    page.route(ROOT + 'export', download)
    open_wizard(page)
    for password, confirm in [('1' * 11, '1' * 11), (KEY, 'different')]:
        page.fill('#migration-new-key', password)
        page.fill('#migration-repeat-key', confirm)
        page.click('#migration-export')
        assert not requested
    page.fill('#migration-repeat-key', KEY)
    with page.expect_download() as result:
        page.click('#migration-export')
    assert result.value.suggested_filename == filename
    assert result.value.path().read_bytes() == FILE['buffer']
    assert requested == [('POST', 'mock', {'passphrase': KEY})]
    assert not page.input_value('#migration-new-key') and not page.input_value('#migration-repeat-key')
    assert not any(path.startswith('/api/backups/') for path, _, _ in calls)
    check_private(page)
    fits(page)


def test_dry_run_blocks_restore_and_invalidates_changed_input(panel):
    page, calls = panel
    reply = dict(REVIEW, ready=False, token='',
                 blockers=['sessions', 'not_empty', 'version', 'disk', 'unknown_sessions', 'hub_conflict'])
    page.route(ROOT + 'preview', lambda r: r.fulfill(json=reply))
    open_wizard(page, target=True)
    trial(page)
    for language in LABELS:
        page.evaluate("code => {language = code; applyLanguage()}", language)
        pw.expect(page.locator('#migration-blockers li')).to_have_count(6)
        assert page.inner_text('#migration-result') == page.evaluate("t('migrationBlocked')")
        assert not page.is_visible('#migration-restore')
        assert page.locator('#migration').evaluate('el => el.scrollWidth <= el.clientWidth')
        fits(page)
    reply.update(REVIEW)
    trial(page)
    page.fill('#migration-restore-key', KEY)
    page.set_input_files('#migration-file', {**FILE, 'name': 'other.ugbackup'})
    assert not page.is_visible('#migration-review') and not page.input_value('#migration-restore-key')
    assert page.is_disabled('#migration-restore')
    trial(page)
    page.click('#migration > summary')
    pw.expect(page.locator('#migration-file')).to_have_value('')
    assert page.evaluate('migrationReview === null')
    assert not any(method == 'POST' for _, method, _ in calls)
    check_private(page)


def test_restore_bound_to_review_and_explicit_confirmation(panel):
    page, _ = panel
    posted = []

    def migrate(route):
        req = route.request
        posted.append((req.url.split('/')[-1], req.method, req.headers.get('x-csrf-token'), req.post_data_buffer))
        if req.url.endswith('preview'):
            return route.fulfill(json=REVIEW)
        if len(posted) == 2:
            return route.fulfill(status=409, json={'code':'migration_stale', 'error':'internal details'})
        return route.fulfill(json={'started':True, 'restore_id':'d' * 16})

    page.route(ROOT + '*', migrate)
    page.route(BASE + '/api/maintenance', lambda r: r.fulfill(json={
        'restore_status':{'id':'d' * 16, 'phase':'failed', 'error_code':'restore_rolled_back'}}))
    open_wizard(page, target=True)
    trial(page)
    assert page.is_disabled('#migration-restore')
    assert '1.8.80' in page.inner_text('#migration-stats')
    assert page.is_visible('#migration-hub-next')
    page.fill('#migration-restore-key', KEY)
    page.click('#migration-restore')
    pw.expect(page.locator('#action-message')).to_contain_text(page.evaluate("t('migrationOffline')"))
    pw.expect(page.locator('#action-message')).to_contain_text(page.evaluate("t('migrationConfirm')"))
    page.click('#cancel-action')
    assert page.input_value('#migration-restore-key') == KEY
    assert len(posted) == 1
    page.click('#migration-restore')
    page.click('#submit-action')
    pw.expect(page.locator('#migration-status')).to_have_text(page.evaluate("t('migrationExpired')"))
    assert not page.is_visible('#migration-review')
    assert not page.input_value('#migration-file') and not page.input_value('#migration-restore-key')
    page.set_input_files('#migration-file', FILE)
    trial(page)
    page.fill('#migration-restore-key', KEY)
    page.click('#migration-restore')
    page.click('#submit-action')
    pw.expect(page.locator('#migration-status')).to_have_text(page.evaluate("t('restoreRolledBack')"), timeout=8500)
    assert [op for op, *_ in posted] == ['preview','restore','preview','restore']
    for action, method, csrf, body in posted:
        assert method == 'POST' and csrf == 'mock'
        assert FILE['buffer'] in body and KEY.encode() in body
        assert (REVIEW['token'].encode() in body) == (action == 'restore')
        assert (b'name="confirm"\r\n\r\ntrue' in body) == (action == 'restore')
    check_private(page)
    fits(page)


def test_storage_warning_and_retention_are_independent_of_rollback(panel):
    page, calls = panel
    state = dict(free_bytes=1000000, used_bytes=99000000, total_bytes=100000000,
                 snapshot_count=18, snapshot_bytes=123456, keep=0, warning=True)
    writes = []

    def storage(route):
        req = route.request
        if req.method == 'POST':
            writes.append((req.post_data_json,req.headers.get('x-csrf-token')))
            state.update(req.post_data_json)
        route.fulfill(json=state)

    page.route(BASE + '/api/versions/storage', storage)
    dashboard(page)
    page.evaluate("showView('settings')")
    page.click('#storage-alert button')
    assert page.is_visible('#storage-warning')
    assert page.input_value('#storage-keep') == '0' and page.is_disabled('#storage-save')
    assert '18' in page.inner_text('#storage-summary')
    assert not writes
    page.select_option('#storage-keep','10')
    page.click('#storage-save')
    pw.expect(page.locator('#storage-status')).to_have_text(page.evaluate("t('storageSaved')"))
    assert writes == [({'keep':10},'mock')]
    state.update(warning=False, free_bytes=50000000, used_bytes=50000000)
    page.click('#storage-refresh')
    pw.expect(page.locator('#storage-warning')).to_be_hidden()
    assert not page.is_visible('#storage-alert') and page.input_value('#storage-keep') == '10'
    assert not any(method == 'POST' for _, method, _ in calls)
    fits(page)


def test_new_destination_does_not_inherit_displayed_success(panel):
    page, calls = panel
    status = dict(configured=True, encryption_ready=True, interval_hours='off', chat_id='1234',
                  summary=dict(last_success_at=1740000000, last_success_kind='automatic'))
    page.route(BASE + '/api/maintenance', lambda r: r.fulfill(json={'telegram_backup':status}))
    open_wizard(page)
    pw.expect(page.locator('#backup-last-success')).to_have_attribute('data-tone','success')
    page.fill('#telegram-chat-id','5678')
    assert page.is_visible('#backup-destination-change')
    status.update(chat_id='5678', summary={'last_success_at':None})
    page.route(BASE + '/api/backups/configure', lambda r: r.fulfill(json=status))
    page.click('#save-backup-settings')
    pw.expect(page.locator('#backup-last-success .backup-value')).to_have_text(page.evaluate("t('backupNoneSent')"))
    assert not page.is_visible('#backup-destination-change')
    assert not [path for path, _, _ in calls if path == '/api/backups/send']
