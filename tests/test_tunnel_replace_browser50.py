"""Switch the entry address of a customer-restricted automatic gateway in Chromium."""
from test_tunnel_dashboard import dashboard15
from test_tunnel_policy import ONE, call, card, customer, hub, installed
from test_ui_browser import LABELS, browser, fits, panel, pw


def test_change_ip_and_prepare_new_vps_without_touching_assignments(dashboard15):
    page, h = dashboard15.page, dashboard15.h
    original = h.TUNNEL.read_bytes()
    current_key = call(h, 'tunnel_key', gateway=ONE)['key']
    h.gateway_ip_matches = lambda host, ip: host == ONE and ip == '1.1.1.1'
    try:
        page.click(f'[data-tunnel-id="{ONE}"]')
        form = page.locator('#tunnel-replace-form')
        address = form.locator('input')
        current = page.locator('#tunnel-current-ip')
        pw.expect(current).to_have_text('8.8.8.8')
        page.click('#tunnel-replace > summary')
        address.fill('9.9.9.9')
        page.click('#tunnel-replace-submit')
        page.click('#submit-action')
        pw.expect(page.locator('#tunnel-replace-error')).to_have_text(page.evaluate("t('tunnel_ip_dns')"))
        assert h.TUNNEL.read_bytes() == original
        address.fill('1.1.1.1')
        page.click('#tunnel-replace-submit')
        pw.expect(page.locator('#action-message')).to_contain_text(ONE)
        page.click('#submit-action')
        pw.expect(current).to_have_text('1.1.1.1')
        assert call(h, 'tunnel_key', gateway=ONE)['key'] == current_key
        page.click('#tunnel-replace > summary')
        form.locator('select').select_option('vps')
        address.fill('1.1.1.1')
        for lang in LABELS:
            page.evaluate("lang => { language = lang; applyLanguage(); }", lang)
            pw.expect(address).to_have_value('1.1.1.1')
            pw.expect(page.locator('#tunnel-replace-mode')).to_contain_text('443')
            fits(page)
        page.click('#tunnel-replace-submit')
        pw.expect(page.locator('#action-message')).to_contain_text(page.evaluate("t('gatewayStageConfirm')"))
        page.click('#submit-action')
        pw.expect(page.locator('#action-copy')).to_be_visible()
        new_key = page.input_value('#action-copy')
        assert new_key != current_key and new_key == call(h, 'tunnel_key', gateway=ONE)['key']
        page.click('#submit-action')
        pw.expect(page.locator('#action-copy')).to_have_value('')
        pw.expect(page.locator('#tunnel-replacement')).to_contain_text('1.1.1.1')
        pw.expect(page.locator('#tunnel-change-domain')).to_be_hidden()
        page.click('#tunnel-copy-gateway')
        page.wait_for_function("() => (window.copied || '').includes('--gateway')")
        assert new_key not in page.evaluate('window.copied') and new_key not in page.content()
        fits(page)
        page.click('#tunnel-replace-cancel')
        page.click('#submit-action')
        pw.expect(page.locator('#tunnel-replacement')).to_be_hidden()
        pw.expect(page.locator('#tunnel-replace > summary')).to_be_visible()
        assert call(h, 'tunnel_key', gateway=ONE)['key'] == current_key
        assert card(h, ONE)['count'] == 15
        assert {path for method, path, _ in dashboard15.requests if method == 'POST'} == {'/api/tunnel/replace'}
    finally:
        h.TUNNEL.write_bytes(original)
