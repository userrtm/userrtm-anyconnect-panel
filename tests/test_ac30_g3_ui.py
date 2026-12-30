"""Offline large-list, delayed background poll and scoped access regressions."""
from test_customer_access_browser90 import open_editor, sample
from test_ui_browser import BASE, browser, dashboard, fits, panel, pw


def test_opening_customer_validator_is_scoped_to_that_snapshot(panel):
    page, _ = panel
    page.add_init_script("localStorage.setItem('oc-customer-refresh','0')")
    customer = dict(username='one', status='active', profile_token='a'*43)
    state = dict(users=[customer], settings={})
    opening, seen = [], []

    def load(route):
        opening.append(route.request.headers.get('x-panel-view'))
        route.fulfill(json=state, headers={'X-Customer-ETag':'"users"', 'ETag':'"not-the-customers"'})

    def refresh(route):
        seen.append(route.request.headers.get('if-none-match'))
        if seen[-1] == '"users"':
            return route.fulfill(status=304)
        route.fulfill(json={'users': [dict(customer, status='disabled')]})

    page.route(BASE + '/api/state', load)
    page.route(BASE + '/api/customers', refresh)
    page.goto(BASE)
    page.evaluate('openingState')
    assert page.evaluate('syncCustomers()')
    assert seen == ['"users"']
    assert page.evaluate('cachedState.users[0].status') == 'active'
    page.evaluate('load()')
    assert opening == ['customers', 'customers']
    page.evaluate('cachedState.users = []')
    assert page.evaluate('syncCustomers()')
    assert seen == ['"users"', None]
    pw.expect(page.locator('.customer-detail')).to_have_attribute('data-account-status','disabled')


def test_large_list_paging_menu_and_unchanged_telemetry_do_not_rescan_accounts(panel):
    page, _ = panel
    page.add_init_script("localStorage.setItem('oc-customer-refresh','0')")
    dashboard(page)
    counts = page.evaluate(r"""async () => {
        const first = cachedState.users[0], now = Math.floor(Date.now()/1000);
        const rows = Array.from({length:10000}, (_,i) => ({...first,
            username:i ? 'other'+i : first.username, profile_token:String(i).padStart(43,'0'),
            created_at:now-i, expires_at:i===0 ? now+120 : null}));
        let visits = 0;
        const users = new Proxy(rows, {get(array,key) {
            if (typeof key === 'string' && /^\d+$/.test(key)) ++visits;
            return array[key];
        }});
        renderState({...cachedState,users});
        await refreshTelemetry();
        visits = 0;
        goToCustomerPage(2);
        showView('logs');
        showView('customers');
        await refreshTelemetry();
        const repeated = visits;
        // Move server time across the nearest expiry, then back. New
        // samples can change the observed offset in either direction.
        serverOffset = 180;
        refreshCustomerRows();
        const expired = $('#overview-expired').textContent;
        const closing = $('#metric-closing').hidden;
        serverOffset = 0;
        refreshCustomerRows();
        const current = [repeated,expired,closing,$('#overview-expired').textContent,$('#metric-closing').hidden];
        // An unseen name is not a customer. A new customer session and
        // changes to existing session counts must be visible immediately.
        telemetry.users = {other77:{sessions:2}, unknown:{sessions:3}};
        refreshCustomerRows();
        current.push($('#metric-online').textContent);
        telemetry.users.member00 = {sessions:1};
        refreshCustomerRows();
        current.push($('#metric-online').textContent);
        return current;
    }""")
    assert counts == [0, '1', False, '0', True, '1', '2']
    fits(page)


def test_late_poll_cannot_destroy_unrelated_edits_or_reuse_replaced_profile(panel):
    page, calls = panel
    view = sample(page)
    page.evaluate("""() => {
        const send = api;
        api = (path,...args) => path === '/api/customers' ?
            new Promise(resolve => window.finishPoll = resolve) : send(path,...args);
        window.pendingPoll = syncCustomers();
    }""")
    editor = open_editor(page, 'member00')
    pw.expect(editor).to_have_attribute('aria-busy','false')
    editor.locator('input[name=tunnel_all]').check()
    editor.locator('input[type=search]').fill('amsterdam')
    page.evaluate("""() => {
        const data = structuredClone(cachedState);
        data.users[0].note = 'unrelated note changed by another admin';
        finishPoll(data);
        return pendingPoll;
    }""")
    assert editor.count() == 1
    pw.expect(editor.locator('input[name=tunnel_all]')).to_be_checked()
    pw.expect(editor.locator('input[type=search]')).to_have_value('amsterdam')
    pw.expect(editor.locator('.customer-access-list strong')).to_have_text(view['nodes'][0]['name'])
    page.evaluate("""() => {
        const data = structuredClone(cachedState);
        data.users[0].profile_token = 'b'.repeat(43);
        data.users[0].favorite_id = 'c'.repeat(64);
        const replacement = syncCustomers({force:true});
        finishPoll(data);
        return replacement;
    }""")
    pw.expect(editor).to_have_count(0)
    assert not page.locator('#users-body details[open]').count()
    assert all(method == 'GET' for _,method,_ in calls)
    fits(page)
