"""v1.8.59 customer workflows using the panel templates and synthetic accounts."""
import time

from test_ui_browser import BASE, LABELS, browser, dashboard, fits, panel, pw, show_customer_info  # noqa: F401


def start(page):
    page.add_init_script("localStorage.setItem('oc-customer-refresh', '0')")
    dashboard(page)
    page.evaluate("refreshTelemetry()")


def members(page):
    return page.locator(".customer-detail").evaluate_all("els=>els.map(e=>e.dataset.user)")


def test_exclusive_profiles_keep_selected_row_and_filter_private_notes(panel):
    page, _ = panel
    start(page)
    page.select_option("#customer-page-size", "25")
    page.evaluate("""() => {
        cachedState.users[7].note = 'Тест номера';
        cachedState.users[7].expires_at = Math.floor(Date.now()/1000) + 360000;
        renderUsers(cachedState.users);
    }""")
    first = page.locator("details[data-user=member06]")
    second = page.locator("details[data-user=member07]")
    first.locator("summary").click()
    second.locator("summary").evaluate("el=>el.scrollIntoView({block:'center'})")
    top = second.bounding_box()["y"]
    second.locator("summary").click()
    pw.expect(page.locator("#users-body details[open]")).to_have_count(1)
    assert not first.evaluate("el=>el.open") and second.evaluate("el=>el.open")
    assert abs(second.bounding_box()["y"] - top) < 3
    assert "Kalan" in second.locator(".customer-term").inner_text()
    for lang in LABELS:
        page.evaluate("lang=>{ language=lang; applyLanguage(); }", lang)
        assert second.evaluate("el=>el.open")
        assert second.locator(".customer-action-icon").evaluate_all(
            "buttons=>buttons.every(b=>b.innerText.trim() && b.clientWidth >= b.scrollWidth)")
        fits(page)
    page.fill("#customer-search", "ТЕСТ")
    assert members(page) == ["member07"]
    assert second.evaluate("el=>el.open")
    page.fill("#customer-search", "member00")
    assert members(page) == ["member00"]
    page.fill("#customer-search", "")
    assert not second.evaluate("el=>el.open")
    second.locator("summary").press("Enter")
    first.locator("summary").press("Space")
    assert first.evaluate("el=>el.open") and not second.evaluate("el=>el.open")
    first.locator("summary").press("Enter")
    assert not page.locator("#users-body details[open]").count()


def test_starred_accounts_and_traffic_ordering_do_not_persist_personal_data(panel):
    page, calls = panel
    start(page)
    page.evaluate("""() => {
        cachedState.users[4].favorite_id = 'e'.repeat(64);
        cachedState.users[4].note = 'private note';
        telemetry.users.member05 = {sessions:0,upload:90,download:30};
        telemetry.users.member06 = {sessions:0,upload:0,download:100};
        renderUsers(cachedState.users);
    }""")
    row = page.locator('details[data-user=member04]')
    row.locator("summary").click()
    show_customer_info(row)
    row.locator('[data-action="favorite"]').click()
    assert members(page)[0] == "member04"
    assert page.evaluate("JSON.parse(localStorage.getItem('oc-customer-stars-v1'))") == ["e"*64]
    assert all(v not in page.evaluate("JSON.stringify(localStorage)") for v in
               ("member04", "private note", "/setup/", f"{4:043d}"))
    page.select_option("#customer-filter","favorites")
    assert members(page) == ["member04"]
    page.evaluate("""() => {
        cachedState.users[4].favorite_id = 'd'.repeat(64);
        renderUsers(cachedState.users);
    }""")
    assert not members(page)
    page.select_option("#customer-filter","all")
    page.click("#customer-traffic-sort")
    assert members(page)[:2] == ["member05","member06"]
    page.evaluate("telemetry.users.member06.download = 200; refreshCustomerRows()")
    assert members(page)[:2] == ["member06","member05"]
    page.click("#customer-traffic-sort")
    assert members(page)[0] == "member00"
    assert not [m for _, m, _ in calls if m != "GET"]


def test_inactivity_needs_a_recent_complete_sample_and_a_known_disconnect(panel):
    page, _ = panel
    start(page)
    page.evaluate("""() => {
      const now = Math.floor(Date.now()/1000);
      for (let i=3;i<9;i++) {
        const account = cachedState.users[i];
        account.created_at = now - 20 * 86400;
        telemetry.users[account.username] = {sessions:0,disconnected_at:now - 8 * 86400};
      }
      telemetry.users.member04.partial = true;
      telemetry.users.member05.connected_at = now - 100;
      telemetry.users.member06.sessions = 1;
      cachedState.users[7].created_at = now - 60;
      telemetry.users.member08.disconnected_at = now - 6 * 86400;
      renderUsers(cachedState.users);
    }""")
    page.select_option("#customer-filter", "inactive7")
    assert members(page) == ["member03"]
    page.evaluate("telemetry.coverage_complete = false; refreshCustomerRows()")
    assert not members(page)
    page.evaluate("telemetry.coverage_complete = true; telemetryAt = 0; refreshCustomerRows()")
    assert not members(page)


def test_one_tap_extension_keeps_renewal_guards(panel):
    page, _ = panel
    start(page)
    expires = int(time.time()) + 80000
    page.evaluate("""expiry=>{
        cachedState.users[0].expires_at=expiry;
        renderUsers(cachedState.users);
    }""", expires)
    edits = []
    def stale(route):
        edits.append(route.request.post_data_json)
        route.fulfill(status=409,json={"code":"expiry_changed"})
    page.route(BASE+"/api/users/member00/extend",stale)
    row = page.locator("details[data-user=member00]")
    row.locator("summary").click()
    row.locator("[data-action=expiry]").click()
    for days in (7,15,30):
        with page.expect_response(BASE+"/api/users/member00/extend"):
            page.click(f'[data-extend-days="{days}"]')
        pw.expect(page.locator("#expiry-error")).to_be_visible()
        assert edits[-1] == {"add_days":days,"renew_from":expires,"expected_profile":"0"*43}
    assert len(edits) == 3
    page.select_option("#expiry-mode","days")
    assert not page.is_visible("#expiry-quick")
    fits(page)


PASSWORD = "Secret-{limit}-$&"


def add_customer(page, mode=None):
    page.click("#show-add")
    page.fill('#add-form [name=username]',"testuser")
    page.fill('#add-form [name=password]', PASSWORD)
    page.select_option('#add-form [name=max_same_clients]', "3")
    if mode:
        page.select_option("#credential-auto",mode)
    fits(page)
    page.click("#add-form [type=submit]")
    pw.expect(page.locator('#credential-receipt')).to_be_visible()
    pw.expect(page.locator('#add-form [type=submit]')).to_be_enabled()
    fits(page)


def test_language_specific_messages_and_transient_credentials(panel):
    page, calls = panel
    start(page)
    page.evaluate("() => {window.writes=[]; navigator.clipboard.writeText=async value=>window.writes.push(value)}")
    add_customer(page)
    tk,ru = page.evaluate("window.writes")
    assert "Ulanyjy ady" in tk and "Имя пользователя" in ru
    for message,lang in [(tk,"tk"),(ru,"ru")]:
        assert "testuser" in message and PASSWORD in message and "3" in message
        assert BASE+"/setup/new?lang="+lang in message
    assert PASSWORD not in page.content()
    assert PASSWORD not in page.evaluate("JSON.stringify(localStorage)+JSON.stringify(sessionStorage)")
    for mode,message in [("tk",tk),("ru",ru),("both",tk+"\n\n"+ru)]:
        page.click(f'[data-credential="{mode}"]')
        assert page.evaluate("window.writes.at(-1)") == message
    page.click("#credential-dismiss")
    assert page.evaluate("credentialReceipt === null")
    for mode,expected in [("off", []),("ru",[ru]),("tk",[tk]),("both",[tk+"\n\n"+ru]),("panel",None)]:
        page.evaluate("window.writes=[]")
        add_customer(page,mode)
        if expected is None:
            assert "?lang=tr" in page.evaluate("window.writes[0]")
        else:
            assert page.evaluate("window.writes") == expected
        assert page.input_value("#credential-auto") == mode
    assert len([1 for path,method,_ in calls if path=="/api/users" and method=="POST"])==6
    page.evaluate("showView('overview')")
    assert page.evaluate("credentialReceipt === null")


def test_blocked_clipboard_requires_manual_action_to_display_password(panel):
    page,_ = panel
    start(page)
    page.evaluate("""() => {
      navigator.clipboard.writeText = async () => { throw new Error('denied'); };
      document.execCommand = () => false;
    }""")
    add_customer(page)
    pw.expect(page.locator("#credential-status")).to_have_text(page.evaluate("t('credentialRetry')"))
    assert not page.is_visible("#credential-fallback")
    page.click('[data-credential="ru"]')
    assert PASSWORD in page.input_value("#credential-fallback")
    assert "?lang=ru" in page.input_value("#credential-fallback")
    page.click("#credential-dismiss")
    assert page.input_value("#credential-fallback") == ""
    assert page.evaluate("credentialReceipt === null")
