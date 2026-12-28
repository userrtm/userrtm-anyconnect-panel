"""Offline responsive fleet view and customer list benchmarks with synthetic data."""
import json
import time

from test_telegram_api import admin
from test_customer_integrity import customer, installed
from test_ui_browser import BASE, LABELS, browser, dashboard, fits, panel, pw


def test_fleet_status_filter_no_write_and_expired_data(panel):
    page, calls = panel
    now = int(time.time())
    metrics = dict(at=now, since=now-120, used=11, peak=23, limit=100, samples=4, spare=77)
    node = dict(id='b'*24, host='n1.example.test', name='Node 7', status='ready',
                version='1.8.80', port=443, capacity=metrics)
    model = dict(measured_at=now, local_capacity=metrics, nodes=[
        node, dict(node, id='c'*24, name='Node 8', status='offline', update=dict(phase='failed',version='1.8.81')),
        dict(node, id='d'*24, name='N 9 <b>test</b>', version='1.8.81',capacity=None),
        dict(node, id='e'*24, name='Node 10', update=dict(phase='queued',version='1.8.81'))],
        active='local', standby='')
    page.route(BASE+'/api/nodes',lambda r: r.fulfill(json=model))
    page.route(BASE+'/api/update*',lambda r: r.fulfill(json=dict(current='1.8.81',latest='1.8.81')))
    dashboard(page)
    page.evaluate("showView('nodes')")
    page.locator('#fleet81 summary').click()
    pw.expect(page.locator('#fleet81-batch')).to_be_visible()
    rows = page.locator('.fleet-row')
    pw.expect(rows).to_have_count(5)
    assert '77' in rows.nth(1).inner_text() and '77' not in rows.nth(2).inner_text()
    assert '<b>test</b>' in rows.nth(3).inner_text()
    translations = set()
    for lang in LABELS:
        page.evaluate('l=>{language=l; applyLanguage()}',lang)
        title = page.inner_text('#fleet81 summary')
        translations.add(title)
        assert '{' not in title and 'fleetTitle' not in title
        assert page.evaluate("document.getElementById('fleet81-list').scrollWidth <= document.getElementById('fleet81-list').clientWidth")
        fits(page)
    assert len(translations) == 4
    page.fill('#fleet81-find','Node 8')
    pw.expect(rows).to_have_count(1)
    page.fill('#fleet81-find','')
    page.check('#fleet81-outdated')
    pw.expect(rows).to_have_count(3)
    page.click('#fleet81-batch')
    pw.expect(page.locator('#node-batch-list input')).to_have_count(1)
    page.keyboard.press('Escape')
    page.evaluate('fleetReadAt = performance.now()-70000; renderFleet81()')
    assert all('77' not in text for text in rows.all_inner_texts())
    assert all(method=='GET' for _,method,_ in calls)


def test_large_list_time_and_account_isolation(panel):
    page, _ = panel
    page.add_init_script("localStorage.setItem('oc-customer-refresh','0')")
    dashboard(page)
    result = page.evaluate("""() => {
      const first = cachedState.users[0];
      const make = i => ({username:'acct'+String(i).padStart(6,'0'),status:'active',
          profile_token:String(i).padStart(43,'0'),created_at:first.created_at-i, max_same_clients:2,
          group:i%4 ? 'Standard':'VIP',dealer:i%17 ? 'A':'Balkan'});
      const users = Array.from({length:100000},(_,i)=>make((i*7919)%100000));
      cachedState.users = users;
      customerPageSize = 25;
      const t = {};
      function measure(name,f){
        const start = performance.now();
        const value = f();
        document.body.getBoundingClientRect();
        t[name] = Math.round((performance.now()-start)*10)/10;
        return value;
      }
      measure('first_render_ms',()=>renderUsers(users));
      measure('page_ms',()=>goToCustomerPage(4000));
      const last = document.querySelectorAll('#users-body details')[24].dataset.user;
      const find = value => {
        document.querySelector('#customer-search').value = value;
        document.querySelector('#customer-search').dispatchEvent(new Event('input'));
        return currentCustomerPage(users).total;
      };
      const count = measure('search_ms',()=>find('Balkan'));
      const exact = find('ACCT099999');
      const group = find('vip');
      const snapshot = users.map(u=>({...u}));
      const same = measure('refresh_compare_ms',()=>sameCustomerRecords(users,snapshot));
      snapshot[0].profile_token = 'X'.repeat(43);
      snapshot[0].dealer = 'New';
      const changed = !sameCustomerRecords(users,snapshot);
      cachedState.users = snapshot;
      document.querySelector('#customer-search').value = 'New';
      measure('replace_render_ms',()=>renderUsers(snapshot));
      const replaced = customerRows.get(document.querySelector('#users-body details')) === snapshot[0];
      return {t,count,exact,group,same,changed,last,replaced};
    }""")
    print('100k', page.viewport_size['width'],json.dumps(result,sort_keys=True))
    assert result['same'] and result['changed'] and result['replaced']
    assert result['count'] == 5883 and result['exact'] == 1 and result['group'] == 25000
    assert result['last'] == 'acct099999'
    fits(page)


def test_conditional_sync_reuses_only_current_list(panel):
    page, _ = panel
    page.add_init_script("localStorage.setItem('oc-customer-refresh','0')")
    dashboard(page)
    headers = []
    def reply(route):
        tag = route.request.headers.get('if-none-match')
        headers.append(tag)
        if tag == '"snapshot"':
            return route.fulfill(status=304,headers={'ETag':tag,'Cache-Control':'no-store'})
        return route.fulfill(json={'users':[dict(username='only',profile_token='x'*43,status='active')]},
                             headers={'ETag':'"snapshot"','Cache-Control':'no-store'})
    page.route(BASE+'/api/customers',reply)
    assert page.evaluate('syncCustomers({force:true})')
    assert page.evaluate('syncCustomers({force:true})')
    assert page.evaluate('cachedState.users[0].username') == 'only'
    page.evaluate('cachedState.users = []')
    assert page.evaluate('syncCustomers({force:true})')
    assert headers == [None,'"snapshot"',None]


def test_admin_browser_through_flask_and_account_files(panel, admin, customer, monkeypatch):
    from test_management_browser81 import click, open_tools
    from test_telegram_api import HEADERS
    from test_tunnel_policy import call
    page, _ = panel
    p, client = admin
    h = customer
    h.snapshot(h.load_meta())
    call(h,'add_user',username='customer_b', password='synthetic', days=20)
    monkeypatch.setattr(p,'helper',h.locked_action)
    page.add_init_script("localStorage.setItem('oc-customer-refresh','0')")
    dashboard(page)
    def forward(route):
        req = route.request
        resource = req.url[len(BASE):]
        assert req.headers.get('x-csrf-token') == 'mock'
        headers = dict(HEADERS)
        if req.headers.get('if-none-match'):
            headers['If-None-Match'] = req.headers['if-none-match']
        r = client.open(resource,method=req.method,base_url=BASE,headers=headers,
                        json=req.post_data_json if req.method=='POST' else None)
        route.fulfill(status=r.status_code,body=r.data,content_type='application/json',
                      headers={k:v for k,v in r.headers if k.lower() in ('etag','cache-control')})
    for path in ('/api/customers','/api/management81'):
        page.route(BASE+path, forward)
    assert page.evaluate('syncCustomers({force:true})')
    open_tools(page)
    page.select_option('#m81-kind','dealer')
    page.fill('#m81-value','Täze topar')
    click(page,'selectAll')
    click(page,'review')
    pw.expect(page.locator('#m81-review .m81-result')).to_have_count(2)
    assert not h.load_meta()['users']['alice'].get('dealer')
    click(page,'apply')
    pw.expect(page.locator('#m81-results')).to_be_visible()
    page.wait_for_function("() => cachedState.users.every(u=>u.dealer==='Täze topar')")
    assert all(r['dealer']=='Täze topar' for r in h.load_meta()['users'].values())
    click(page,'records')
    page.click('#m81-list summary')
    click(page,'undo')
    click(page,'apply')
    pw.expect(page.locator('#m81-results')).to_be_visible()
    page.wait_for_function("() => cachedState.users.every(u=>!u.dealer)")
    assert all(not r.get('dealer') for r in h.load_meta()['users'].values())
