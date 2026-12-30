"""Public-only and local diagnostics, stale health and concurrent operator changes."""
from test_monitor_browser53 import URL, tr
from test_quality_browser37 import settings
from test_ui57 import observed
from test_ui_browser import BASE, LABELS, browser, dashboard, fits, panel, pw


def test_local_mobile_relay_and_endpoint_only_checks(panel):
    page, calls = panel
    node = 'a'*24
    targets = {key:dict(host='fixture.example.test',port=443,name=key) for key in
               ['local', 'primary', 'backup', 'tunnel:edge', node]}
    data = dict(engine=dict(version='1.6.1', build='mobile-relay'), local_exit=True)
    page.route(BASE + '/api/diagnostics/targets', lambda r:r.fulfill(json=targets))
    page.route(BASE + '/api/diagnostics?target=*', lambda r:r.fulfill(json=data))
    settings(page)
    rows = page.locator('#diagnostic-list')
    def check(key):
        page.select_option('#diagnostic-target', key)
        page.click('#run-diagnostics')
        pw.expect(rows.locator('li').first).to_be_visible()
    for key in ('local', 'tunnel:edge'):
        check(key)
        pw.expect(rows).to_contain_text('1.6.1 · mobile-relay')
    check(node)
    pw.expect(rows).not_to_contain_text('mobile-relay')
    data.clear()
    data.update(endpoint_tcp=True,endpoint_tls=False,endpoint_dns=True)
    for key in ('primary','backup'):
        check(key)
        pw.expect(rows.locator('li')).to_have_count(3)
        pw.expect(rows.locator('b[data-result="false"]')).to_have_count(1)
        for lang in LABELS:
            page.evaluate("lang=>{ language=lang; applyLanguage(); }",lang)
            pw.expect(page.locator('#diagnostic-note')).to_have_text(tr(page,'endpointChecks97'))
            fits(page)
    assert not [p for p, method, _ in calls if method != 'GET']


def test_visible_poll_only_preserves_edits_and_never_doubles_reads(panel):
    page, _ = panel
    data = observed()
    reads = []
    page.route(URL, lambda r:reads.append(r.request.method) or r.fulfill(json=data))
    dashboard(page)
    page.evaluate("showView('overview')")
    pw.expect(page.locator('#overview-alerts')).to_have_text('1')
    page.evaluate('refreshVisibleHealth()')
    assert reads == ['GET']
    data.update(alerts=[])
    page.evaluate('async()=>{healthLoadedAt-=61000; await Promise.all([refreshVisibleHealth(),refreshVisibleHealth()])}')
    pw.expect(page.locator('#overview-alerts')).to_have_text('0')
    page.evaluate("showView('settings')")
    page.click('#settings-speed > summary')
    page.fill('#slowdown-duration','17')
    data['slowdown']['windows'] = 268
    page.evaluate('async()=>{healthPageSize=16;healthLoadedAt-=35000;await refreshVisibleHealth()}')
    pw.expect(page.locator('#slowdown-counts')).to_contain_text('268')
    assert page.input_value('#slowdown-duration') == '17'
    assert page.evaluate('healthPageSize') == 16
    page.evaluate("async()=>{showView('customers');healthLoadedAt-=90000;await refreshVisibleHealth()}")
    assert reads == ['GET']*3


def test_poll_failure_keeps_sample_age_then_retries_and_admin_wins(panel):
    page, _ = panel
    data = observed()
    requests = []
    def fetch(route):
        requests.append(1)
        if len(requests)==2:
            return route.fulfill(status=503,json={'error':'unavailable'})
        route.fulfill(json=data)
    page.route(URL,fetch)
    dashboard(page)
    page.evaluate("showView('overview')")
    pw.expect(page.locator('#overview-alerts')).to_have_text('1')
    page.evaluate('async()=>{healthLoadedAt-=65000;await refreshVisibleHealth();await refreshVisibleHealth()}')
    assert len(requests)==2
    assert page.evaluate('Date.now()-healthLoadedAt')>=65000
    pw.expect(page.locator('#overview-alerts')).to_have_text('1')
    page.evaluate('()=>{healthLoadedAt-=185000;renderHealth()}')
    pw.expect(page.locator('#overview-alerts')).to_have_text('—')
    data.update(alerts=[])
    page.evaluate('async()=>{healthRetryAfter=0;await refreshVisibleHealth()}')
    pw.expect(page.locator('#overview-alerts')).to_have_text('0')
    assert len(requests)==3
    # Delayed background response must not replace the operator's newer request.
    assert page.evaluate('''async()=>{
      const real=api, older={...healthReport,alerts:[{kind:'cpu'}]};
      let finish;
      api=(path,...args)=>(path==='/api/diagnostics/health' && args[2]?.signal) ?
        new Promise(resolve=>{finish=resolve}) : real(path,...args);
      try {
        healthLoadedAt-=61000;
        const old=refreshVisibleHealth();
        await loadHealth();
        finish(older);
        await old;
        return healthReport.alerts.length===0 && healthPolling===null;
      } finally {api=real}
    }''')


def test_confirmed_route_has_same_revision_at_write(panel):
    page, calls = panel
    rows=[dict(id=k*24,name=k,host=k+'.example.test',port=443,status='ready') for k in ('a','b')]
    data=dict(nodes=rows,active=rows[0]['id'],standby=rows[1]['id'],routing_revision='c'*64)
    page.route('**/api/nodes',lambda r:r.fulfill(json=data))
    dashboard(page)
    page.evaluate("showView('nodes')")
    page.click('#general-access > summary')
    pw.expect(page.locator('#node-auto-guide')).to_have_text(tr(page, 'nodeAutoReady97'))
    page.click('#node-auto')
    with page.expect_response('**/api/nodes/failover'):
        page.click('#submit-action')
    assert [payload for path,method,payload in calls if path=='/api/nodes/failover']==[
        {'enabled':True,'routing_revision':'c'*64}]


def test_public_profile_shows_actual_second_address_not_empty_selector(panel):
    page, calls = panel
    dashboard(page)
    def render(endpoints):
        page.evaluate('endpoints => renderState({...cachedState,settings:{...cachedState.settings,endpoints}})', endpoints)
    first = {'host':'primary.example.test','port':443}
    render([first])
    assert page.text_content('#node-published-backup') == tr(page,'profileNoBackup97')
    render([first,{'host':'2001:db8::1','port':4444}])
    assert page.text_content('#node-published-address')=='primary.example.test'
    assert page.text_content('#node-published-backup')=='[2001:db8::1]:4444'
    render([])
    assert page.text_content('#node-published-address')==''
    assert '2001:db8' not in page.text_content('#node-published-backup')
    assert not [p for p, method, _ in calls if method != 'GET']
