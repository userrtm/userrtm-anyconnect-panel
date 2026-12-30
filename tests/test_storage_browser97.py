"""Different disk mounts and protection states on the mobile and desktop dashboard."""
from test_ui_browser import BASE, LABELS, browser, dashboard, fits, panel, pw


def test_main_meter_staging_warning_and_backup_protection(panel):
    page, calls = panel
    data = dict(total_bytes=10**9, free_bytes=1, used_bytes=10**9-1, warning=True, keep=0,
                snapshot_count=7, snapshot_bytes=100000, local_count=14, local_zip_count=3,
                local_bytes=1000000, local_encrypted_count=11, local_quarantine_count=6, local_protection='encrypted')
    for prefix, total, free in [('main', 10**10, 8*10**9), ('data', 10**10, 6*10**9),
                                ('backup', 10**10, 3*10**9), ('staging', 10**9, 1)]:
        data.update({prefix+'_total_bytes': total, prefix+'_free_bytes': free,
                     prefix+'_used_bytes': total-free, prefix+'_warning': free == 1})
    page.route(BASE + '/api/versions/storage', lambda r: r.fulfill(json=data))
    dashboard(page)
    page.evaluate("showView('settings')")
    page.click('#storage-alert button')
    warning = page.locator('#storage-warning')
    protection = page.locator('#storage-protection')
    assert page.eval_on_selector('#storage-meter', 'm => [m.value,m.max]') == [2*10**9, 10**10]
    assert page.locator('#storage-volumes > div').count() == 3
    for language in LABELS:
        page.evaluate("code => {language = code; applyLanguage()}", language)
        pw.expect(warning).to_contain_text(page.evaluate("t('storageStaging')"))
        assert page.evaluate("t('storageMain')") not in warning.inner_text()
        assert '11' in page.inner_text('#storage-local') and 'ZIP' in page.inner_text('#storage-local')
        pw.expect(protection).to_contain_text(page.evaluate("t('storageKeyReady')"))
        pw.expect(protection).to_contain_text(page.evaluate("t('storageExistingZip')"))
        pw.expect(protection).to_contain_text(page.evaluate("fill('storageQuarantine',{count:6})"))
        fits(page)
    data.update(local_zip_count=0, local_count=11, local_quarantine_count=0)
    page.click('#storage-refresh')
    pw.expect(page.locator('#storage-key')).to_be_hidden()
    for state, key in [('unavailable', 'storageKeyUnavailable'), ('private', 'storageKeyMissing')]:
        data.update(local_protection=state)
        page.click('#storage-refresh')
        pw.expect(protection).to_have_text(page.evaluate("key => t(key)", key))
        fits(page)
    page.click('#storage-key')
    pw.expect(page.locator('#backup-passphrase')).to_be_focused()
    assert all(method != 'POST' for _, method, _ in calls)
