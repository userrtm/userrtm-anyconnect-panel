"""Offline v1.8.46 rendering checks. Assert work counts instead of machine-dependent timings."""
from test_ui_browser import BASE, browser, dashboard, fits, panel, pw, show_customer_info  # noqa: F401


def manual_dashboard(page):
    page.add_init_script("localStorage.setItem('oc-customer-refresh', '0')")
    dashboard(page)
    page.evaluate("refreshTelemetry()")


def test_large_page_mounts_only_requested_details_and_shows_fresh_traffic(panel):
    page, _ = panel
    manual_dashboard(page)
    page.evaluate("""() => {
        const first = cachedState.users[0];
        cachedState.users = Array.from({length:10000}, (_,i) => ({
            ...first, username:'account'+(10000+i), profile_token:'token'+i,
            created_at:first.created_at-i, expires_at:first.created_at+86400,
            setup_url:'/setup/'+i
        }));
        customerPageSize = 100;
        renderUsers(cachedState.users);
    }""")
    assert page.locator(".customer-detail").count() == 100
    assert page.locator("#users-body *").count() < 2000
    assert not page.locator("#users-body .customer-expanded, #users-body [data-url]").count()
    row = page.locator("details[data-user=account10000]")
    page.evaluate("""() => {
        telemetry.users.account10000 = {sessions:1,dtls:1,download:5000000,upload:1000000};
        refreshCustomerRows();
    }""")
    assert row.locator(".traffic-number").inner_text() == "6 MB"
    row.locator("summary").press("Enter")
    show_customer_info(row)
    assert row.locator(".traffic-detail").inner_text() == "↓ 5 MB · ↑ 1 MB"
    assert row.locator("[data-action=copy-setup]").get_attribute("data-url") == "/setup/0"
    assert page.locator(".customer-expanded").count() == 1
    fits(page)
    row.locator("summary").click()
    page.evaluate("telemetry.users.account10000.download = 8000000; refreshCustomerRows()")
    row.locator("summary").click()
    show_customer_info(row)
    assert row.locator(".traffic-detail").inner_text() == "↓ 8 MB · ↑ 1 MB"
    page.evaluate("""() => {
        const users = cachedState.users.slice();
        users[0] = {...users[0], profile_token:'replacement', setup_url:'/replacement'};
        renderState({...cachedState,users});
    }""")
    assert not row.evaluate("el => el.open")
    assert not row.locator("[data-url]").count()
    row.locator("summary").click()
    assert row.locator("[data-action=copy-setup]").get_attribute("data-url") == "/replacement"


def test_identical_telemetry_skips_sort_and_dom_writes_but_live_filter_changes(panel):
    page, calls = panel
    manual_dashboard(page)
    start = len(calls)
    assert page.evaluate("""async () => {
        const observer = new MutationObserver(records => edits += records.length);
        const original = visibleCustomers;
        let scans = 0, edits = 0;
        visibleCustomers = (...args) => { scans++; return original(...args); };
        observer.observe($('#users-body'), {subtree:true,attributes:true,childList:true,characterData:true});
        await Promise.all([refreshTelemetry(), refreshTelemetry()]);
        edits += observer.takeRecords().length;
        observer.disconnect();
        visibleCustomers = original;
        return [scans, edits];
    }""") == [0, 0]
    assert [path for path, _, _ in calls[start:] if path == "/api/telemetry"] == ["/api/telemetry"]
    page.select_option("#customer-filter", "online")
    assert page.locator(".customer-detail").count() == 2
    page.route(BASE + "/api/telemetry", lambda route: route.fulfill(json={
        "available": True, "users": {"member03": {"sessions": 2, "download": 4000000}},
    }))
    page.evaluate("refreshTelemetry()")
    assert page.locator(".customer-detail").count() == 1
    assert page.locator(".customer-detail").get_attribute("data-user") == "member03"
    assert page.locator(".traffic-number").inner_text() == "4 MB"


def test_hidden_work_deferred_and_current_when_manual_user_returns(panel):
    page, calls = panel
    manual_dashboard(page)
    assert not any(path == "/api/versions/snapshots" for path, _, _ in calls)
    assert page.evaluate("""() => {
        showView('overview');
        const old = currentCustomerPage;
        let scans = 0;
        currentCustomerPage = (...args) => { scans++; return old(...args); };
        const users = cachedState.users.slice(2, 5);
        renderState({...cachedState,users});
        refreshCustomerRows();
        currentCustomerPage = old;
        return scans === 0 && !$('#users-body').childElementCount;
    }""")
    assert page.inner_text("#metric-active") == "3 / 3"
    page.evaluate("showView('customers')")
    assert page.locator(".customer-detail").count() == 3
    assert page.locator(".customer-detail").first.get_attribute("data-user") == "member02"
    with page.expect_response(BASE + "/api/versions/snapshots"):
        page.evaluate("showView('settings')")
    pw.expect(page.locator("#refresh-snapshots")).to_be_enabled()
    fits(page)


def test_customer_poll_compares_all_fields_and_preserves_open_account(panel):
    page, _ = panel
    manual_dashboard(page)
    row = page.locator("details[data-user=member00]")
    row.locator("summary").click()
    assert page.evaluate("""async () => {
        const users = cachedState.users;
        const first = users[0];
        const reordered = Object.fromEntries(Object.entries(first).reverse());
        const copy = [reordered,...users.slice(1)];
        const original = $('#users-body .customer-expanded');
        await syncCustomers();
        return original === $('#users-body .customer-expanded')
            && sameCustomerRecords(users,copy)
            && !sameCustomerRecords(users,copy.slice(1))
            && !sameCustomerRecords(users,copy.slice().reverse())
            && !sameCustomerRecords(users,[{...first,future_field:1},...users.slice(1)])
            && Object.keys(first).every(key => {
                const changed = {...first,[key]:null};
                const removed = {...first};
                delete removed[key];
                return !sameCustomerRecords([first],[changed]) && !sameCustomerRecords([first],[removed]);
            });
    }""")
    users = page.evaluate("cachedState.users")
    users[0]["setup_url"] = BASE + "/updated"
    page.route(BASE + "/api/customers", lambda route: route.fulfill(json={"users": users}))
    assert page.evaluate("syncCustomers()")
    assert row.evaluate("el => el.open")
    assert row.locator("[data-action=copy-setup]").get_attribute("data-url") == BASE + "/updated"
