"""Customer isolation and refresh stability with desktop and mobile Chromium."""
import time

from test_ui_browser import BASE, browser, fits, panel, pw, show_customer_info, tunnel_dashboard


def start(page):
    page.add_init_script("localStorage.setItem('oc-customer-refresh', '0')")
    policy = tunnel_dashboard(page)
    page.evaluate("refreshTelemetry()")
    return policy


def test_bulk_inherits_search_status_and_tunnel_and_needs_explicit_expansion(panel):
    page, _ = panel
    start(page)
    page.evaluate("""() => {
      const first = cachedState.users[0];
      cachedState.users = Array.from({length:100}, (_,i) => ({
          ...first, username:'client'+(100+i), profile_token:'token'+i,
          note:i < 4 ? 'test note' : 'different',
          status:i < 2 ? 'disabled' : 'active',
          tunnel:i ? 'old' : 'next', tunnels:[i ? 'old' : 'next']
      }));
      renderUsers(cachedState.users);
    }""")
    page.fill('#customer-search','TEST NOTE')
    page.select_option('#customer-filter','disabled')
    page.select_option('#tunnel-filter','old')
    pw.expect(page.locator('.customer-detail')).to_have_count(1)
    page.click('#customer-bulk-access')
    assert page.input_value('#access-search') == 'TEST NOTE'
    assert page.input_value('#access-status') == 'disabled'
    assert page.input_value('#access-filter') == 'old'
    pw.expect(page.locator('#access-members label')).to_have_count(1)
    pw.expect(page.locator('#access-members')).to_contain_text('test note')
    page.fill('#access-search','')
    page.select_option('#access-status','all')
    page.select_option('#access-filter','')
    page.click('#access-select')
    pw.expect(page.locator('#access-members input:checked')).to_have_count(1)
    assert 'client101' in page.inner_text('#access-members')
    page.click('#access-expand')
    pw.expect(page.locator('#access-members label')).to_have_count(100)
    pw.expect(page.locator('#access-members input:checked')).to_have_count(1)
    fits(page)
    page.click('#access-cancel')
    assert page.input_value('#customer-search') == 'TEST NOTE'
    pw.expect(page.locator('.customer-detail')).to_have_count(1)


def test_open_card_and_history_survive_array_snapshots_edits_and_reordering(panel):
    page, _ = panel
    policy = start(page)
    page.select_option('#customer-page-size', '25')
    page.route(BASE + '/api/users/member08/disconnects', lambda r: r.fulfill(json={'available': True, 'events': []}))
    row = page.locator('details[data-user=member08]')
    row.locator('summary').click()
    show_customer_info(row)
    row.locator('.disconnect-toggle').click()
    pw.expect(row.locator('.disconnect-history')).to_have_text(page.evaluate("t('disconnectNone')"))
    page.evaluate("""() => {
      const row = $('#users-body details[open]');
      row.scrollIntoView({block:'center',behavior:'instant'});
      window.saved77 = {row, section:row.querySelector('.customer-expanded'),
        history:row.querySelector('.disconnect-history'), y:row.getBoundingClientRect().top};
    }""")
    users = page.evaluate('cachedState.users')
    for user in users:
        user.update(nodes=[], node_names=[], tunnels=[user['tunnel']] if user.get('tunnel') else [])
    page.route(BASE + '/api/customers', lambda r: r.fulfill(json={'users':users, 'tunnel_policy':policy}))
    assert page.evaluate('syncCustomers()')
    assert page.evaluate("""() => {
        const {row,history} = saved77;
        saved77.section = row.querySelector('.customer-expanded');
        return row.open && row.isConnected && row.querySelector('.disconnect-history') === history
          && !history.hidden && sameCustomerRecords(cachedState.users, structuredClone(cachedState.users));
    }""")
    users[2]['created_at'] = 1
    users[3]['note'] = 'another edit'
    assert page.evaluate('syncCustomers()')
    assert page.evaluate("""() => {
        const {row,history,section,y} = saved77;
        return [row.open,row.isConnected,row.querySelector('.customer-expanded') === section,
                !history.hidden,history.isConnected,Math.round(y-row.getBoundingClientRect().top)];
    }""") == [True,True,True,True,True,0]
    users[8]['profile_token'] = 'Z' * 43
    assert page.evaluate('syncCustomers()')
    assert page.evaluate("!saved77.row.isConnected && !saved77.history.isConnected")
    assert not row.evaluate("el=>el.open")


def test_direct_transfer_stops_to_review_active_session_and_clears_stale_confirmation(panel):
    page, _ = panel
    start(page)
    posted = []
    token = 'b'*72

    def transfer(route):
        posted.append(route.request.post_data_json)
        if len(posted) == 1:
            return route.fulfill(json={'review_required':True,
                'changes':[{'username':'member00','before':['old'],'after':['next']}],
                'disconnect_count':1,'preview_token':token,'expires_at':int(time.time())+120})
        route.fulfill(status=409,json={'code':'tunnel_changed'})

    page.route(BASE + '/api/users/member00/tunnel',transfer)
    row = page.locator('details[data-user=member00]')
    row.locator('summary').click()
    # Exercise the legacy tunnel-only path independently of the mixed editor.
    page.evaluate("openTunnelAccess(undefined,'member00')")
    page.select_option('#access-target','next')
    page.click('#access-submit')
    pw.expect(page.locator('#access-changes')).to_be_visible()
    pw.expect(page.locator('#access-impact')).to_contain_text('1 oturum')
    assert len(posted) == 1 and posted[0]['preview'] is True
    page.click('#submit-action')
    pw.expect(page.locator('#access-error')).to_have_text(page.evaluate("t('tunnel_changed')"))
    assert posted[1] == dict({k: v for k, v in posted[0].items() if k != 'preview'},preview_token=token)
    assert page.is_hidden('#access-changes') and page.input_value('#access-target') == 'next'


def test_customer_confirmation_dismissal_keeps_target_and_double_submit_writes_once(panel):
    page, calls = panel
    start(page)
    page.evaluate("openTunnelAccess(undefined,'member00')")
    page.select_option('#access-target', 'next')
    assert not page.locator('#access-confirm,#node-confirm,#access-last,#migration-offline').count()
    for dismiss in ('Escape', 'cancel'):
        page.click('#access-submit')
        pw.expect(page.locator('#action-title')).to_have_text('Bu işlemi onaylıyor musun?')
        pw.expect(page.locator('#submit-action')).to_have_text('Onaylıyorum')
        pw.expect(page.locator('#access-change-list')).to_contain_text('published.example.test → next.example.test')
        if dismiss == 'Escape':
            page.keyboard.press('Escape')
        else:
            page.click('#cancel-action')
        pw.expect(page.locator('#access-submit')).to_be_enabled()
        assert page.input_value('#access-target') == 'next'
        assert all(body['preview'] for path, method, body in calls if method == 'POST' and path.endswith('/tunnel'))
    page.click('#access-submit')
    pw.expect(page.locator('#submit-action')).to_be_visible()
    page.evaluate("""() => {
        const form = document.querySelector('#action-form');
        form.requestSubmit();
        form.requestSubmit();
    }""")
    pw.expect(page.locator('#access-dialog')).to_be_hidden()
    posts = [body for path, method, body in calls if method == 'POST' and path.endswith('/tunnel')]
    assert len(posts) == 4 and [b.get('preview') for b in posts] == [True,True,True,None]
    assert posts[-1]['preview_token'] == 'b'*72 and posts[-1]['tunnel'] == 'next'
