"""Simulated phone measurements. No connections outside the browser fixture."""
from test_quality_browser37 import CLIENT, SAMPLE, live_customer, set_language
from test_ui_browser import LABELS, browser, fits, panel, pw


def test_flow_labels_compare_once_and_clear_on_ambiguity(panel):
    page, _ = panel
    sample = dict(SAMPLE, negotiated='dtls', mtu_ok=False, mtu_received=1, mtu_sent=2,
                  flow=dict(state='down_only', down_bytes=1500000, up_bytes=0, duration_ms=3000,
                            tcp_sent_bytes=322, tcp_received_bytes=253, transport='unknown'))
    reply = dict(status='ok', tested=1, total=1, samples=[sample])
    page.route(CLIENT, lambda r: r.fulfill(json=reply))
    trigger = live_customer(page)
    result = page.locator('#client-probe-result')
    button = page.locator('#client-probe-start')
    def measure():
        with page.expect_request(CLIENT):
            button.click()
        pw.expect(button).to_be_enabled()
    for lang in LABELS:
        set_language(page, lang)
        page.click('[data-presence="online"]')
        trigger.click()
        sample.update(negotiated='dtls')
        sample['flow'].update(state='down_only', down_bytes=1500000)
        measure()
        for key in ['flowPartial', 'flowDown', 'flowNote', 'flowHandshake']:
            pw.expect(result).to_contain_text(page.evaluate('k => t(k)', key))
        pw.expect(result).to_contain_text('1 / 2')
        pw.expect(result).to_contain_text('322 B / 253 B')
        pw.expect(result).not_to_contain_text('Mbps')
        sample.update(negotiated='tls')
        sample['flow'].update(state='idle', down_bytes=0)
        measure()
        pw.expect(result).to_contain_text(page.evaluate("t('flowIdle')"))
        pw.expect(result).to_contain_text('4 Mbps')
        pw.expect(result).to_contain_text('0 Mbps')
        assert page.locator('#client-probe-dialog').evaluate('el => el.scrollWidth <= el.clientWidth')
        reply.update(total=2)
        measure()
        assert page.evaluate('qualityPair === null')
        reply.update(total=1)
        measure()
        pw.expect(result).not_to_contain_text('Mbps')
        page.click('#client-probe-close')
        pw.expect(result).to_be_empty()
        assert page.evaluate('qualityPair === null')
        page.click('#presence-close')
        fits(page)
