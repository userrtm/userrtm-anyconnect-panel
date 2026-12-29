"""Card editors must work immediately, even when a gateway read stalls."""
import json

from test_tunnel_dashboard import dashboard15
from test_tunnel_policy import ONE, TWO, call, customer, hub, installed, publish
from test_ui_browser import browser, fits, panel, pw


def hold_tunnel_reads(page):
    page.evaluate("""() => {
      const original = api;
      window.reads = [];
      api = (path, ...args) => path.startsWith('/api/tunnel?gateway=') && !path.endsWith('=')
        ? new Promise(resolve => reads.push({resolve, signal: args[2].signal}))
        : original(path,...args);
    }""")


def test_card_opens_from_snapshot_and_keeps_focused_draft(dashboard15):
    page, h = dashboard15.page, dashboard15.h
    button = page.locator(f'[data-tunnel-id="{ONE}"]')
    pw.expect(button).to_be_visible()
    snapshot = page.evaluate("cachedState.tunnel_editors")
    state = h.load_tunnels()['gateways'][ONE]
    for key in ('key', 'key_hash', 'hub_key'):
        assert state[key] not in json.dumps(snapshot)
    hold_tunnel_reads(page)
    button.evaluate("el => el.scrollIntoView({block:'center'})")
    top = button.bounding_box()['y']
    button.click()
    pw.expect(button).to_have_attribute('aria-expanded', 'true')
    pw.expect(page.locator('.access-card + #tunnel-settings #tunnel-domain')).to_have_text(ONE)
    pw.expect(page.locator('#tunnel-current-ip')).to_have_text('8.8.8.8')
    assert page.evaluate('reads.length') == 1
    page.click('#tunnel-replace > summary')
    address = page.locator('#tunnel-replace-form input')
    address.fill('9.9.9.9')
    page.evaluate("""key => {
      tunnelMetrics.set(key,{...tunnelMetrics.get(key), online:99});
      renderTunnelCards();
      reads[0].resolve(cachedState.tunnel_editors[key]);
    }""", ONE)
    pw.expect(address).to_be_focused()
    pw.expect(address).to_have_value('9.9.9.9')
    fits(page)
    page.click('#tunnel-settings > summary')
    pw.expect(button).to_have_attribute('aria-expanded', 'false')
    assert abs(top - button.bounding_box()['y']) < 3
    assert all(method == 'GET' for method, _, _ in dashboard15.requests)


def test_switch_card_while_reading_then_open_enrollment(dashboard15):
    page, h = dashboard15.page, dashboard15.h
    result = call(h, 'tunnel_enroll', domain=TWO, public_ip='1.1.1.1', automatic=True)
    call(h, 'tunnel_sync', key=result['key'], wireguard_key='B' * 43 + '=', forwarding_ready=True)
    publish(h, TWO)
    page.click('#refresh-nodes')
    other = page.locator(f'[data-tunnel-id="{TWO}"]')
    pw.expect(other).to_be_visible()
    hold_tunnel_reads(page)
    page.click(f'[data-tunnel-id="{ONE}"]')
    page.click('#tunnel-replace > summary')
    address = page.locator('#tunnel-replace-form input')
    address.fill('9.9.9.9')
    other.click()
    assert page.evaluate('reads[0].signal.aborted')
    page.evaluate('key => {reads[0].resolve(cachedState.tunnel_editors[key]);}', ONE)
    pw.expect(page.locator('#tunnel-domain')).to_have_text(TWO)
    pw.expect(page.locator('#tunnel-current-ip')).to_have_text('1.1.1.1')
    pw.expect(address).to_have_value('')
    pw.expect(other).to_have_attribute('aria-expanded', 'true')
    fits(page)
    page.click('#add-server')
    page.click('#add-tunnel')
    assert page.evaluate('reads[1].signal.aborted')
    pw.expect(page.locator('#nodes > #tunnel-settings #tunnel-enroll')).to_be_visible()
    assert all(method == 'GET' for method, _, _ in dashboard15.requests)
