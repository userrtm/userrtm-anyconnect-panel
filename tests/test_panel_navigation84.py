"""Measure work instead of wall time for the interactive navigation paths."""
from test_monitor_browser53 import URL
from test_ui58 import dashboard58
from test_ui_browser import BASE, browser, dashboard, fits, panel, pw


def test_navigation_defers_hidden_reports_but_refreshes_visible_summary(panel):
    page, calls = panel
    report = dashboard58()
    report["gateways"] = [
        dict(report["gateways"][0], domain=f"edge{i}.example.test") for i in range(40)
    ]
    reads = []
    page.route(URL, lambda route: reads.append(True) or route.fulfill(json=report))
    page.add_init_script("localStorage.setItem('oc-customer-refresh', '0')")
    dashboard(page)
    page.evaluate("showView('overview')")
    pw.expect(page.locator("#overview-alerts")).to_have_text("1")
    rows = page.locator("#monitor-gateways li")
    table = page.locator("#slowdown-table tbody tr")
    assert rows.count() == table.count() == 0
    page.evaluate("showView('settings')")
    pw.expect(page.locator("#settings-speed > summary")).to_contain_text("23")
    assert rows.count() == table.count() == 0
    page.click("#vpn-health > summary")
    pw.expect(rows).to_have_count(40)
    pw.expect(table).to_have_count(40)
    assert len(reads) == 1
    # Return to the top-level pages. Neither should rebuild off-screen tables.
    assert page.evaluate("""async() => {
        const first = $('#monitor-gateways li');
        const cell = $('#slowdown-table tbody td');
        showView('overview');
        await Promise.resolve();
        showView('settings');
        await Promise.resolve();
        return first.isConnected && cell.isConnected && !reportGroup();
    }""")
    # Simulate the dataset aging without relying on the browser wall clock.
    page.evaluate("() => { healthLoadedAt -= 181000; renderHealth(); }")
    pw.expect(page.locator("#overview-alerts")).to_have_text("—")
    page.click("#vpn-health > summary")
    pw.expect(page.locator("#overview-alerts")).to_have_text("1")
    assert len(reads) == 2
    assert not [p for p, method, _ in calls if method != 'GET']
    fits(page)


def test_taps_show_menu_panel_and_actions_immediately_with_normal_motion(panel):
    page, calls = panel
    page.emulate_media(reduced_motion="no-preference")
    page.add_init_script("localStorage.setItem('oc-customer-refresh', '0')")
    dashboard(page)
    # Inspect the opening frame, before a CSS entrance could finish.
    assert page.evaluate("""() => {
        const ready = el => el.getClientRects().length > 0 &&
          getComputedStyle(el).opacity === '1' &&
          !el.getAnimations().some(a => a instanceof CSSAnimation);
        $('#panel-menu summary').click();
        const menu = ready($('.panel-menu-body'));
        $('.nav-link[href="#logs"]').click();
        const switched = ready($('#logs')) && !$('#panel-menu').open;
        showView('customers');
        $('.customer-summary').click();
        const controls = ready($('.customer-expanded')) && ready($('.customer-actions'));
        return [menu,switched,controls];
    }""") == [True, True, True]
    fits(page)
