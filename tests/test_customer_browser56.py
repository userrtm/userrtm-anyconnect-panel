"""Private administrative UI, tested with local HTML and synthetic account records."""
import time

import pytest

from test_ui_browser import BASE, LABELS, browser, dashboard, fits, panel, pw, show_customer_info, tunnel_dashboard


def manual(page, *, clock_skew=0):
    page.add_init_script("localStorage.setItem('oc-customer-refresh','0')")
    page.clock.install(time=time.time() + clock_skew if clock_skew else None)
    dashboard(page)
    page.evaluate("refreshTelemetry()")


@pytest.mark.parametrize("clock_skew", [-60, 60])
def test_access_and_reported_session_must_never_share_a_green_indicator(panel, clock_skew):
    page, _ = panel
    # Expiry belongs to the panel clock. A slow page load or a skewed phone
    # must not turn a synthetic expired account into a future timer.
    manual(page, clock_skew=clock_skew)
    page.evaluate("""() => {
        const [expired,paused,active] = cachedState.users;
        expired.expires_at = telemetry.server_time - 1;
        active.expires_at = telemetry.server_time + 360000;
        telemetry.users[paused.username] = {sessions:2};
        for (const account of [expired,paused,active])
            trafficMeasurement.users.set(account.username,{download:4,upload:1,seconds:10});
        renderUsers(cachedState.users);
    }""")
    expired = page.locator('details[data-user="member00"]')
    paused = page.locator('details[data-user="member01"]')
    active = page.locator('details[data-user="member02"]')
    for lang in LABELS:
        page.evaluate("lang=>{ language=lang; applyLanguage(); }",lang)
        fits(page)
        pw.expect(active).to_have_attribute("data-connection","online")
        assert "4 Mbps" in active.inner_text()
        assert "4" in active.locator(".customer-term").inner_text()
        for row, status, value in ((expired, "expired",10),(paused, "disabled",2)):
            pw.expect(row).to_have_attribute("data-connection",status)
            assert "4 Mbps" not in row.inner_text()
            pw.expect(row.locator(".customer-term")).to_have_text(
                page.evaluate("count=>fill('closingWarning',{count})",value))
            assert row.evaluate("e=>e.scrollWidth<=e.clientWidth")
        colors = [r.locator(".customer-dot").evaluate("e => getComputedStyle(e).backgroundColor")
                  for r in [expired,paused,active,page.locator('details[data-user="member03"]')]]
        assert len(set(colors)) == 4
    pw.expect(page.locator("#metric-closing")).to_contain_text("12")
    for choice, names in (("online", ["member02"]), ("expired", ["member00"]),
                          ("disabled", ["member01"]), ("closing", ["member00", "member01"])):
        page.select_option("#customer-filter",choice)
        assert page.locator(".customer-detail").evaluate_all("els=>els.map(e=>e.dataset.user)") == names
    page.clock.fast_forward(35000)
    assert page.locator(".customer-detail").count() == 0
    page.select_option("#customer-filter","all")
    pw.expect(active).to_have_attribute("data-connection","sampleOld")
    assert not active.locator(".traffic-rate").is_visible()
    pw.expect(page.locator("#metric-online")).to_have_text("—")
    pw.expect(page.locator("#metric-closing")).to_be_hidden()
    assert not page.locator('[data-connection="online"]').count()


def test_expiry_requests_a_new_sample_even_in_manual_mode(panel):
    page, calls = panel
    manual(page)
    state = page.evaluate("cachedState")
    first = state["users"][0]
    first["expires_at"] = int(time.time()) + 8
    page.evaluate("data=>renderState(data)",state)
    page.route(BASE+"/api/customers",lambda route: route.fulfill(json={"users":state["users"]}))
    page.route(BASE+"/api/telemetry",lambda route: route.fulfill(json={
        "server_time":first["expires_at"]+1, "available":True, "users":{}}))
    start = len(calls)
    row = page.locator('details[data-user="member00"]')
    pw.expect(row).to_have_attribute("data-connection","online")
    with page.expect_response(BASE+"/api/telemetry", timeout=4000):
        page.clock.fast_forward(10500)
    pw.expect(row).to_have_attribute("data-connection","expired")
    pw.expect(row.locator(".customer-term")).to_be_empty()
    assert all(method == "GET" for _,method,_ in calls[start:])
    assert page.evaluate("customerRefreshSeconds") == 0


def test_private_note_save_clear_and_aliases(panel):
    page, _ = panel
    page.add_init_script("localStorage.setItem('oc-customer-refresh','0')")
    policy = tunnel_dashboard(page)
    policy["gateways"][0]["alias"] = "One <named>"
    state = page.evaluate("cachedState")
    state["tunnel_policy"] = policy
    page.evaluate("data=>renderState(data)",state)
    row = page.locator('details[data-user="member00"]')
    assert "One <named>" in row.inner_text()
    assert "One <named>" in page.inner_text("#tunnel-filter")
    assert "One <named>" in page.inner_text("#new-tunnel")
    row.locator("summary").click()
    edits = []
    def save(route):
        assert route.request.method == 'POST'
        data = route.request.post_data_json
        assert data["expected_profile"] == state["users"][0]["profile_token"]
        edits.append(data)
        state["users"][0]["note"] = data["note"]
        route.fulfill(json={"message":"OK"})
    page.route(BASE+"/api/users/member00/note", save)
    page.route(BASE+"/api/customers", lambda route: route.fulfill(json=state))
    text = "Private & safe\n<strong>local</strong>"
    form = page.locator("#customer-note-form")
    show_customer_info(row)
    row.locator(".customer-note").click()
    form.locator("textarea").fill("a"*301)
    form.locator('[type="submit"]').click()
    pw.expect(page.locator("#customer-note-error")).to_be_visible()
    assert edits == []
    form.locator("textarea").fill(text)
    form.locator('[type="submit"]').click()
    pw.expect(row.locator(".note-preview")).to_have_text(text)
    assert not row.locator(".note-preview strong").count()
    assert "Private" not in row.locator("summary").inner_text()
    row.locator(".customer-note").click()
    assert form.locator("textarea").input_value() == text
    form.locator("textarea").fill("")
    form.locator('[type="submit"]').click()
    pw.expect(row.locator(".note-preview")).to_have_count(0)
    assert [r["note"] for r in edits] == [text, ""]
    pw.expect(form).to_be_hidden()
    pw.expect(page.locator("#customer-note-input")).to_have_value("")
    fits(page)


def test_user_id_reuse_and_unsuccessful_note_edit_retain_context(panel):
    page, _ = panel
    dashboard(page)
    row = page.locator('details[data-user="member00"]')
    row.locator("summary").click()
    show_customer_info(row)
    row.locator(".customer-note").click()
    doc = page.locator("#customer-note-form")
    value = 'A' * 300
    doc.locator("textarea").fill(value)
    original = page.evaluate("""() => {
        const first = cachedState.users[0];
        const original = first.profile_token;
        first.profile_token = 'Y'.repeat(43);
        return original;
    }""")
    page.route(BASE+"/api/users/member00/note",lambda route: route.fulfill(
        status=409,json={"code":"customer_changed"}))
    with page.expect_request(BASE+"/api/users/member00/note") as req:
        doc.locator('[type="submit"]').click()
    assert req.value.post_data_json == dict(note=value,expected_profile=original)
    pw.expect(page.locator("#customer-note-error")).to_have_text(page.evaluate("t('deleteRefresh')"))
    assert doc.locator("textarea").input_value() == value
    page.click("#customer-note-cancel")
    pw.expect(doc).to_be_hidden()
    pw.expect(page.locator("#customer-note-input")).to_have_value("")


def test_activity_search_filter_translation_and_menu(panel):
    page, _ = panel
    dashboard(page)
    events = [{"action":action,"created_at":int(time.time()),"detail":detail} for action,detail in
              [("Müşteri silindi","customerA"),("Müşteri silindi","customerB"),("Müşteri notu güncellendi","customerB")]]
    page.evaluate("events=>renderState({...cachedState,events})",events)
    page.click("#panel-menu > summary")
    page.click('a[href="#logs"]')
    page.fill("#activity-search","CUSTOMERb")
    assert page.locator(".activity-item").count() == 2
    page.select_option("#activity-type","Müşteri notu güncellendi")
    for lang in LABELS:
        page.click("#panel-menu > summary")
        page.select_option("#language-select",lang)
        assert page.locator("#panel-menu nav").evaluate("e=>e.scrollWidth<=e.clientWidth")
        page.click("#panel-menu > summary")
        pw.expect(page.locator(".activity-item b")).to_have_text(page.evaluate("t('noteEdited')"))
        assert "customerB" in page.locator(".activity-item").inner_text()
        fits(page)
    page.fill("#activity-search","customerA")
    pw.expect(page.locator("#activity-list")).to_have_text(page.evaluate("t('activityMissing')"))


def test_unlinked_presence_warning_and_stale_removal(panel):
    page, _ = panel
    page.clock.install()
    page.add_init_script("localStorage.setItem('oc-customer-refresh','0')")
    policy = tunnel_dashboard(page)
    report = {"revision":policy["revision"],"coverage_complete":True,"server_time":int(time.time()),
              "servers":[{"kind":"tunnel","id":"old","available":True,"host":"published.example.test",
                          "users":{"member00":1,"member01":2},"unlinked_sessions":3}]}
    page.route(BASE+"/api/server-presence",lambda route: route.fulfill(json=report))
    page.click('[data-presence="online"]')
    pw.expect(page.locator(".access-warning")).to_contain_text(page.evaluate("fill('unmatchedCount',{count:3})"))
    pw.expect(page.locator('.presence-user[data-username="member01"]')).to_have_attribute("data-live","disabled")
    pw.expect(page.locator('.presence-user[data-username="member01"]')).to_contain_text(page.evaluate("t('disabled')"))
    assert not page.locator('.presence-count.live').count()
    page.clock.fast_forward(35000)
    pw.expect(page.locator("#presence-note")).to_have_text(page.evaluate("t('sampleOld')"))
    assert not page.locator('.presence-user').count()


def test_unconfirmed_closure_is_a_warning_and_does_not_repeat_the_action(panel):
    page, _ = panel
    manual(page)
    edits = []

    def pending(route):
        edits.append(route.request.method)
        route.fulfill(json={"message":"OK","sessions_pending":True})

    page.route(BASE+"/api/users/member00/status", pending)
    page.route(BASE+"/api/users/member00", pending)
    row = page.locator("details[data-user=member00]")
    row.locator("summary").click()
    warning = page.locator("#toast.show.error")
    for action in ["account-switch","delete"]:
        row.locator("[data-menu-toggle]").click()
        with page.expect_response(BASE+"/api/state"):
            row.locator(f"[data-action={action}]").click()
            if action == "delete":
                page.click("#submit-action")
        pw.expect(warning).to_have_text(page.evaluate("t('closingPending')"))
        page.clock.fast_forward(7500)
    assert edits == ["POST","DELETE"]
