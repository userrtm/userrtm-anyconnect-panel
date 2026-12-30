"""Language refresh must translate labels without restoring cached settings over drafts."""
from test_quality_browser37 import set_language
from test_ui_browser import BASE, LABELS, browser, fits, panel, pw


def settings_page(page, *, saved_backup=False):
    settings = dict(domain='vpn.example.test', primary_host='primary.example.test', primary_port=443,
                    backup_host='standby.example.test' if saved_backup else '', backup_port=9443,
                    active_endpoint='backup' if saved_backup else 'primary',
                    subscription_base_url=BASE, auth_file_exists=True, dns=['192.0.2.1'],
                    dns_routing={'enabled': False, 'default_upstreams': ['192.0.2.2'], 'rules': []},
                    endpoints=[{'host': 'published.example.test', 'port': 443}])
    page.route(BASE + '/api/state', lambda route: route.fulfill(json={
        'service': {'active': 'active'}, 'users': [], 'settings': settings}))
    page.goto(BASE + '/#settings')
    pw.expect(page.locator('#subscription-base')).to_have_value(BASE)
    return settings


def test_language_changes_keep_unfinished_dns_and_profile_drafts(panel):
    page, calls = panel
    settings_page(page, saved_backup=True)
    page.click('#settings-network > summary')
    page.fill('#dns-input', '192.0.2.9\n2001:db8::55\n')
    page.click('[data-i18n=smartDnsTitle]')
    page.fill('#dns-routing-defaults', 'https://dns.example.test/resolve\n')
    page.fill('#dns-routing-rules', '[{"domains":["example.test"],')
    page.click('#settings-sub > summary')
    page.fill('#subscription-base', 'https://new.example.test')
    page.fill('#primary-host', 'other.example.test')
    page.fill('#primary-port', '8443')
    page.fill('#backup-host', 'new-backup.example.test')
    page.fill('#backup-port', '5443')
    page.select_option('#active-endpoint', 'primary')
    for lang in LABELS:
        set_language(page, lang)
        assert page.input_value('#dns-input') == '192.0.2.9\n2001:db8::55\n'
        assert page.input_value('#dns-routing-defaults') == 'https://dns.example.test/resolve\n'
        assert page.input_value('#dns-routing-rules') == '[{"domains":["example.test"],'
        assert page.input_value('#subscription-base') == 'https://new.example.test'
        assert page.input_value('#primary-host') == 'other.example.test'
        assert page.input_value('#primary-port') == '8443'
        assert page.input_value('#backup-host') == 'new-backup.example.test'
        assert page.input_value('#backup-port') == '5443'
        assert page.input_value('#active-endpoint') == 'primary'
        assert page.text_content('#node-published-address') == 'published.example.test'
        assert page.text_content('#smart-dns-status') == page.evaluate("t('smartDnsDisabled')")
        assert page.text_content('#settings-sub .setting-status') == 'panel.example.test'
        fits(page)
    assert not [path for path, method, _ in calls if method != 'GET']


def test_first_backup_enables_order_before_single_explicit_save(panel):
    page, calls = panel
    settings = settings_page(page)
    requests = []

    def save(route):
        req = route.request
        requests.append((req.method, req.post_data_json))
        settings.update(req.post_data_json)
        route.fulfill(json={'ok': True})

    page.route(BASE + '/api/profile-settings', save)
    page.click('#settings-sub > summary')
    choice = page.locator('#active-endpoint')
    pw.expect(choice).to_be_disabled()
    page.fill('#backup-host', '  ')
    pw.expect(choice).to_be_disabled()
    page.fill('#backup-host', 'standby.example.test')
    pw.expect(choice).to_be_enabled()
    choice.select_option('backup')
    set_language(page, 'ru')
    pw.expect(choice).to_have_value('backup')
    page.fill('#backup-host', '')
    pw.expect(choice).to_be_disabled()
    pw.expect(choice).to_have_value('primary')
    page.fill('#backup-host', ' standby.example.test ')
    choice.select_option('backup')
    page.fill('#backup-port', '8443')
    set_language(page, 'en')
    assert not requests
    with page.expect_response(BASE + '/api/state'):
        page.click('#save-profile-settings')
    assert requests == [('POST', dict(subscription_base_url=BASE, primary_host='primary.example.test',
                                     primary_port=443, backup_host='standby.example.test',
                                     backup_port=8443, active_endpoint='backup'))]
    pw.expect(choice).to_have_value('backup')
    pw.expect(choice).to_be_enabled()
    assert not [path for path, method, _ in calls if method != 'GET']
    fits(page)
