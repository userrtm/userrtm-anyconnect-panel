"""Offline DOM checks with real Chromium, actual templates and synthetic API replies."""
import os
import re
import shutil
import time
from pathlib import Path
from urllib.parse import urlparse

import pytest

pw = pytest.importorskip("playwright.sync_api")
jinja = pytest.importorskip("jinja2")
ROOT = Path(__file__).resolve().parents[1]
BASE = "https://panel.example.test"
LABELS = {
    "tr": ("Giriş yap", "Müşteriler"), "tk": ("Gir", "Müşderiler"),
    "ru": ("Войти", "Клиенты"), "en": ("Sign in", "Customers"),
}


@pytest.fixture(scope="module")
def browser():
    with pw.sync_playwright() as driver:
        executable = os.environ.get("CHROMIUM_EXECUTABLE") or shutil.which("google-chrome")
        if not executable and not Path(driver.chromium.executable_path).exists():
            executable = shutil.which("chromium")
            if not executable:
                pytest.skip("Install Chromium or set CHROMIUM_EXECUTABLE to run browser tests")
        instance = driver.chromium.launch(executable_path=executable)
        yield instance
        instance.close()


def render(name):
    env = jinja.Environment(loader=jinja.FileSystemLoader(ROOT / "templates"), autoescape=True)

    def url_for(endpoint, filename="", **kwargs):
        return "/static/" + filename if endpoint == "static" else "/" + endpoint

    return env.get_template(name).render(url_for=url_for, csrf="mock", login_nonce="offline",
                                         panel_version="1.8.31", error="Kullanıcı adı veya şifre yanlış.")


@pytest.fixture(params=[(360, 800), (1440, 960)], ids=["mobile", "desktop"])
def panel(browser, request):
    width, height = request.param
    page = browser.new_page(viewport={"width": width, "height": height}, has_touch=width < 600,
                            is_mobile=width < 600, reduced_motion="reduce")
    page.set_default_timeout(5000)
    errors, calls = [], []
    page.on("pageerror", lambda exc: errors.append(str(exc)))
    page.add_init_script("Object.defineProperty(navigator,'clipboard',{value:{writeText:async text=>window.copied=text}})")
    now = int(time.time())
    users = [{"username": f"member{i:02d}", "profile_token": f"{i:043d}", "created_at": now - 60 - i, "status": "active",
              "max_same_clients": 10, "setup_url": f"{BASE}/setup/{i}"} for i in range(25)]
    users[1].update(status="disabled", password_missing=True)
    users[2].update(setup_device_model="SM-S948B", setup_device_platform="Android")
    model = {"model": "SM-S948B", "agent": "AnyConnect", "platform": "Android"}
    state = {
        "service": {"active": "active"}, "shared_setup_url": BASE + "/shared", "users": users,
        "settings": {"domain": "vpn.example.test", "auth_file_exists": True,
                     "subscription_base_url": BASE, "telegram_backup": {"configured": True, "encryption_ready": True, "chat_id": "1234"}},
    }
    telemetry = {"server_time": now, "available": True, "recording": True, "users": {
        "member00": {"sessions": 10, "dtls": 10, "devices": [model] * 10,
                     "device_history": [{**model, "first_seen": now - 20, "last_seen": now}] * 2},
        "member02": {"sessions": 1, "devices": [{"agent": "OpenConnect", "platform": "Android"}],
                     "last_device": {"model": "Previous"}},
    }}
    gateway = "old.example.test"
    applied = {"id": "live", "target": "local", "domain": gateway}
    tunnel = {"mode": "automatic", "connected": True, "gateways": [{"domain": gateway}],
              "domain": gateway, "desired": applied, "applied": applied, "phase": "complete"}
    replies = {
        "/api/state": state, "/api/customers": {"users": users}, "/api/telemetry": telemetry,
        "/api/update": {"current": "1.8.31", "latest": "1.8.31"}, "/api/versions/snapshots": {},
        "/api/nodes": {"nodes": [{"id": f"n{i}", "host": f"node{i}.example.test", "port": 443,
                                   "name": f"Node {i}", "status": "ready", "usage_pending": bool(i)} for i in range(2)],
                       "active": "local", "standby": "n1"},
        "/api/nodes/access": {"nodes": [], "customers": [], "revision": "a" * 64},
        "/api/tunnel": tunnel, "/api/diagnostics/targets": {},
    }

    def intercept(route):
        req = route.request
        url = urlparse(req.url)
        path = url.path
        if url.hostname != "panel.example.test":
            errors.append("Unexpected external request " + url.hostname)
            return route.abort()
        if path in ("/", "/login"):
            return route.fulfill(content_type="text/html", body=render("login.html" if path == "/login" else "index.html"),
                                 headers={"content-security-policy": "script-src 'self' 'nonce-offline'"})
        if path in ("/static/app.js", "/static/style.css", "/static/userrtm-vpn-logo.svg"):
            return route.fulfill(path=ROOT / path[1:])
        if path.startswith("/api/"):
            if path == "/api/backups/restore":
                calls.append((path, req.method, req.post_data_buffer))
                return route.fulfill(json={"started": True, "restore_id": "restore-job"})
            calls.append((path, req.method, req.post_data_json))
            if path in {"/api/users/member00/tunnel", "/api/tunnel-policy"} and req.method == "POST" and req.post_data_json.get("preview"):
                data = req.post_data_json
                target = data.get("gateway") or data.get("tunnel")
                changes = [{"username": m["username"], "before": ["old"], "after": [target] if target else []}
                           for m in data.get("members", [{"username": "member00"}]) if m["username"] != "member12"]
                return route.fulfill(json={"preview_token": "b"*72, "expires_at": int(time.time())+120,
                                           "changes": changes, "disconnect_count": 0})
            if path == "/api/users/member00/tunnel" and req.method == "POST":
                return route.fulfill(json={"sessions_pending": True})
            if path == "/api/users" and req.method == "POST":
                return route.fulfill(json={"setup_url": BASE + "/setup/new"})
            if path == "/api/backups/configure":
                return route.fulfill(json={"configured": True, "encryption_ready": True})
            if path == "/api/backups/send":
                return route.fulfill(json={"started": True, "backup_id": "send-job"})
            if path == "/api/maintenance":
                return route.fulfill(json={"backup_status": {"id": "send-job", "phase": "sent"},
                    "restore_status": {"id": "restore-job", "phase": "failed", "error_code": "restore_rolled_back"}})
            if path == "/api/tunnel/domain":
                domain = req.post_data_json["domain"]
                if domain == gateway:
                    tunnel.update(desired=applied, phase="complete")
                else:
                    tunnel.update(desired={**applied, "domain": domain, "id": "pending"}, phase="queued")
                return route.fulfill(json={"status": tunnel})
            return route.fulfill(json=replies.get(path, {}))
        return route.fulfill(status=204)

    page.route("**/*", intercept)
    yield page, calls
    page.close()
    assert not errors


def dashboard(page):
    page.goto(BASE)
    page.wait_for_selector(".customer-paused")
    page.wait_for_selector("#refresh-customers:not(.panel-refreshing)")


def fits(page):
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")


def show_customer_info(row):
    """The compact list keeps details behind More. Desktop displays them inline."""
    if row.page.viewport_size["width"] <= 650:
        row.locator("[data-menu-toggle]").click()
        row.locator("[data-action=inspect]").click()
    pw.expect(row.locator(".customer-facts")).to_be_visible()


def test_languages_themes_and_layout(panel):
    page, _ = panel
    page.goto(BASE + "/login")
    for language, (login, _) in LABELS.items():
        page.select_option("#login-language", language)
        assert page.inner_text("#login-submit") == login
        fits(page)
    page.click("#login-theme")
    dashboard(page)
    assert page.get_attribute("html", "lang") == "en"
    assert page.get_attribute("body", "data-theme") == "light"
    words = page.evaluate("words")
    for language, (_, heading) in LABELS.items():
        assert words[language].keys() == words["en"].keys()
        for key, phrase in words["en"].items():
            pattern = r"\{\w+\}"
            assert sorted(re.findall(pattern, words[language][key])) == sorted(re.findall(pattern, phrase)), key
        page.click("#panel-menu > summary")
        page.select_option("#language-select", language)
        assert page.inner_text("#view-title") == heading
        assert page.evaluate("Array.from(document.querySelectorAll('[data-i18n]')).every(node => !!words[language][node.dataset.i18n])")
        for theme in ("dark", "light"):
            page.click("#theme-toggle")
            assert page.get_attribute("body", "data-theme") == theme
            fits(page)
        page.click("#panel-menu > summary")
        for view in ("nodes", "settings", "logs", "overview", "customers"):
            page.click("#panel-menu > summary")
            page.click(f'.nav-link[href="#{view}"]')
            assert page.get_attribute("body", "data-view") == view
            if view == "nodes":
                page.wait_for_selector(".node-card")
                assert page.locator(".node-card").count() == 2
                assert page.locator(".node-usage-pending").count() == 1
                assert page.is_visible(".node-usage-pending")
            if view == "settings":
                if not page.is_visible("#backup-interval"):
                    page.click('[data-i18n="telegramBackupTitle"]')
                assert page.locator("#backup-interval option").evaluate_all("options=>options.map(o=>o.value)") == ["off", "5", "10", "24"]
                assert page.is_enabled("#send-backup-now")
            fits(page)


def test_node_update_status_does_not_claim_success_on_version_alone(panel):
    page, _ = panel
    version = "1.8.31"
    nodes = [{"id": f"n{i}", "host": f"node{i}.example.test", "port": 443, "name": f"Node {i}",
              "status": "vpn", "version": version, "update": {"version": version, "phase": phase}}
             for i, phase in enumerate(("verifying", "failed"))]
    page.route("**/api/nodes", lambda route: route.fulfill(json={"nodes": nodes, "active": "local"}))
    dashboard(page)
    page.evaluate("showView('nodes')")
    for phase, label in (("verifying", "nodeUpdateVerifying"), ("failed", "nodeUpdateFailed")):
        status = page.locator(f'.node-update-status[data-phase="{phase}"]')
        pw.expect(status).to_contain_text(page.evaluate("key => t(key)", label))
    cards = page.locator(".node-update-row")
    current = page.evaluate("t('nodeUpdateCurrent')")
    pw.expect(cards.get_by_text(current, exact=True)).to_have_count(0)
    fits(page)


def test_customer_controls(panel):
    page, calls = panel
    dashboard(page)
    page.select_option("#customer-page-size", "25")
    page.evaluate("window.scrollTo(0, 400)")
    assert page.locator("#customer-sticky").bounding_box()["y"] == pytest.approx(0, abs=1)
    page.fill("#customer-search", "member00")
    assert page.locator(".customer-detail").count() == 1
    page.fill("#customer-search", "")
    page.click("#copy-shared-profile")
    assert page.evaluate("window.copied") == BASE + "/shared"
    page.click("#refresh-customers")
    icon = page.locator("#refresh-customers svg")
    assert icon.evaluate("svg=>getComputedStyle(svg).animationName") == "customer-refresh-spin"
    page.wait_for_selector("#refresh-customers:not([aria-busy])")
    assert icon.evaluate("svg=>getComputedStyle(svg).animationName") == "none"
    assert ("/api/customers", "GET", None) in calls
    page.click("#refresh-options-toggle")
    page.click("[data-refresh-seconds='5']")
    assert page.evaluate("localStorage.getItem('oc-customer-refresh')") == "5"
    page.click("#show-add")
    assert page.input_value("#add-form input[type=number][name=max_same_clients]") == "1"
    page.select_option("#new-expiry-mode", "date")
    assert page.is_visible("#new-date-wrap input")
    page.click("#cancel-add")
    row = page.locator("details[data-user=member00]")
    row.locator("summary").click()
    row.locator("[data-action=qr]").click()
    assert page.input_value("#profile-qr-link") == BASE + "/setup/0"
    assert page.locator("#profile-qr-canvas").evaluate("c=>c.width>100 && c.width===c.height")
    page.click("#profile-qr-dialog button[type=submit]")
    row.locator("[data-action=clients]").click()
    assert page.locator("#client-history-list article strong").all_text_contents() == ["SM-S948B"] * 12
    assert len(set(page.locator("#client-history-list article small").all_text_contents()[:10])) == 10
    page.click("#client-history-dialog button[type=submit]")
    row.locator("summary").click()
    unknown = page.locator("details[data-user=member02]")
    pw.expect(unknown.locator(".customer-device")).to_have_text(
        page.evaluate("fill('setupModelLabel', {model:'SM-S948B'})"))
    unknown.locator("summary").click()
    unknown.locator("[data-action=clients]").click()
    assert "SM-S948B" in page.inner_text("#client-history-list")
    assert page.evaluate("t('deviceModelFromSetup')") in page.inner_text("#client-history-list")
    page.click("#client-history-dialog button[type=submit]")
    unknown.locator("summary").click()
    paused = page.locator("details[data-user=member01]")
    assert paused.locator(".customer-paused").is_visible()
    paused.locator("summary").click()
    profile = page.evaluate("cachedState.users.find(u => u.username === 'member01').profile_token")
    assert page.locator("[data-action=force-delete]").count() == 0
    for decision in ("cancel", "submit"):
        paused.locator("[data-menu-toggle]").click()
        page.evaluate("document.dispatchEvent(new Event('scroll'))")
        assert paused.locator("[role=switch]").is_disabled()
        assert paused.locator(".customer-more-menu .danger").count() == 1
        paused.locator("[data-action=delete]").click()
        assert page.is_visible("#action-dialog") and not page.is_visible("#action-input")
        assert "member01" in page.inner_text("#action-message")
        assert page.evaluate("t('deleteConsequences')") in page.inner_text("#action-message")
        if decision == "submit":
            # Confirmation must still target the original account if its name was reused.
            page.evaluate("cachedState.users.find(u => u.username === 'member01').profile_token = 'X'.repeat(43)")
        page.click(f"#{decision}-action")
        page.wait_for_selector("#action-dialog", state="hidden")
        if decision == "cancel":
            assert not any(method == "DELETE" for _, method, _ in calls)
    pw.expect(page.locator("#toast")).to_have_text(page.evaluate("t('customerDeleted')"))
    assert [call for call in calls if call[1] == "DELETE"] == [
        ("/api/users/member01", "DELETE", {"expected_profile": profile})]


def test_openconnect_summary_keeps_browser_and_vpn_models_separate(panel):
    page, _ = panel
    dashboard(page)
    label = page.locator("details[data-user=member02] .customer-device")
    for lang in LABELS:
        page.evaluate("lang => { language=lang; applyLanguage(); }", lang)
        expected = page.evaluate("fill('setupModelLabel', {model:'SM-S948B'})")
        pw.expect(label).to_have_text(expected)
        assert label.evaluate("e => e.scrollWidth <= e.clientWidth")
        fits(page)
    sample = page.evaluate("""() => {
        const account = cachedState.users.find(u => u.username === 'member02');
        const mobile = {agent:'OpenConnect VPN Agent (Java)', platform:'Android 15'};
        const report = (devices, user=account, sessions=devices.length) =>
            reportedDevices({sessions, devices, last_device:mobile}, user);
        return {
            offline: report([]), direct: report([{...mobile,model:'Pixel 9'}]),
            mixed: report([mobile,{agent:'AnyConnect',platform:'iOS',model:'iPhone 15'}]),
            multiple: report([mobile, mobile]), partial: report([mobile],account,2),
            otherOS: report([{agent:'OpenConnect',platform:'iOS'}]),
            otherApp: report([{agent:'AnyConnect',platform:'Android'}]),
            noModel: report([mobile],{setup_url:'/setup/example'})
        };
    }""")
    missing = page.evaluate("t('modelNotReported')")
    assert sample['offline']['summary'] == expected
    assert sample['direct']['summary'] == 'Pixel 9'
    assert sample['mixed']['summary'] == 'iPhone 15'
    for key in ('multiple', 'partial', 'otherOS', 'otherApp', 'noModel'):
        assert sample[key]['summary'] == missing
    assert sample['noModel']['suggestSetup']
    # Browser evidence belongs to the account, not to either of its VPN sessions.
    assert [row['title'] for row in sample['multiple']['details']] == [missing, missing, 'SM-S948B']
    assert sample['multiple']['details'][-1]['rest'] == page.evaluate("t('deviceModelFromSetup')")
    for key in ('direct', 'otherOS', 'otherApp', 'noModel'):
        assert 'SM-S948B' not in str(sample[key])


def test_customer_forms_keep_original_profile_when_name_is_reused(panel):
    page, _ = panel
    dashboard(page)
    row = page.locator("details[data-user=member00]")
    row.locator("summary").click()
    # Exercise increasing here. Decreases require a dedicated session preview.
    page.evaluate("cachedState.users.find(u => u.username === 'member00').max_same_clients = 1; renderUsers(cachedState.users)")
    edits = []

    def reject_stale(route):
        edits.append((route.request.url.rsplit("/", 1)[1], route.request.post_data_json))
        route.fulfill(status=409, json={"code": "customer_changed"})

    page.route("**/api/users/member00/*", reject_stale)
    for action, field, value in (("limit", "max_same_clients", 2), ("password", "password", "test-new"), ("expiry", "days", 7)):
        old = page.evaluate("cachedState.users.find(u => u.username === 'member00').profile_token")
        if action != "limit":
            # A different profile under the same name must start collapsed.
            assert not row.evaluate("el => el.open")
            row.locator("summary").click()
        if action != "expiry":
            row.locator("[data-menu-toggle]").click()
        row.locator(f"[data-action={action}]").click()
        # A background refresh must not retarget an open dialog.
        page.evaluate("""token => {
            cachedState.users.find(u => u.username === 'member00').profile_token = token;
            renderUsers(cachedState.users);
        }""", action[0] * 43)
        if action == "expiry":
            page.select_option("#expiry-mode", "days")
            page.fill("#expiry-days", str(value))
            submit, feedback = '#expiry-form [type="submit"]', '#expiry-error'
        else:
            page.fill("#action-input", str(value))
            submit, feedback = '#submit-action', '#toast'
        with page.expect_response(BASE + "/api/users/member00/" + action):
            page.click(submit)
        pw.expect(page.locator(feedback)).to_have_text(page.evaluate("t('deleteRefresh')"))
        extra = {"expected_limit": 1} if action == "limit" else {}
        if action == "expiry":
            extra["expected_expiry"] = None
        assert edits[-1] == (action, {"expected_profile": old, field: value, **extra})
    assert len(edits) == 3


def test_delete_without_profile_requests_refresh(panel):
    page, calls = panel
    dashboard(page)
    row = page.locator("details[data-user=member00]")
    row.locator("summary").click()
    row.locator("[data-menu-toggle]").click()
    page.evaluate("delete cachedState.users.find(u => u.username === 'member00').profile_token")
    row.locator("[data-action=delete]").click()
    pw.expect(page.locator("#toast")).to_have_text(page.evaluate("t('deleteRefresh')"))
    assert not page.is_visible("#action-dialog")
    assert not any(method == "DELETE" for _, method, _ in calls)


def test_replaced_account_drops_cached_and_late_traffic(panel):
    page, _ = panel
    dashboard(page)
    # Recreate at the same timestamp. The account token changes even if the
    # name and creation time do not, and pending replies must not repopulate it.
    assert page.evaluate("""async () => {
        const previous = telemetry;
        const oldApi = api;
        let release;
        api = () => new Promise(resolve => { release = resolve; });
        const pending = refreshTelemetry();
        const users = cachedState.users.map(user =>
            user.username === 'member00' ? {...user, profile_token:'new'} : user);
        renderState({...cachedState, users});
        const cleared = !telemetry && !trafficMeasurement && !rateSources.size;
        api = oldApi;
        release(previous);
        await pending;
        return cleared && !telemetry && !document.querySelector('[data-user=member00] .customer-device').textContent;
    }""")


def tunnel_dashboard(page, default=""):
    dashboard(page)
    state = page.evaluate("cachedState")
    users = state["users"]
    for member in users[:12]:
        member.update(tunnel="old", tunnel_domain="published.example.test")
    users[12].update(tunnel="next", tunnel_domain="next.example.test")
    policy = state["tunnel_policy"] = {
        "revision": "rev-1", "hook_ready": True, "default": default,
        "gateways": [
            {"id": "old", "domain": "published.example.test", "managed": True, "ready": True, "count": 12},
            {"id": "next", "domain": "next.example.test", "managed": True, "ready": True, "count": 1},
            {"id": "fresh", "domain": "fresh.example.test", "managed": False, "ready": True, "count": 0},
            {"id": "down", "domain": "offline.example.test", "managed": True, "ready": False, "count": 0},
        ]}
    page.route("**/api/state", lambda route: route.fulfill(json=state))
    page.route("**/api/customers", lambda route: route.fulfill(json={"users": users, "tunnel_policy": policy}))
    page.evaluate("load()")
    return policy


def test_tunnel_access_filters_creation_and_release(panel):
    page, calls = panel
    policy = tunnel_dashboard(page)
    page.select_option("#customer-page-size", "25")
    page.select_option("#tunnel-filter", "*")
    assert page.locator(".customer-detail").count() == 12
    page.select_option("#tunnel-filter", "old")
    page.select_option("#customer-filter", "online")
    page.fill("#customer-search", "member00")
    assert page.locator(".customer-detail").count() == 1
    row = page.locator("details[data-user=member00]")
    row.locator("summary").click()
    assert "published.example.test" in row.inner_text()
    row.locator("[data-action=copy-setup]").click()
    page.wait_for_function("window.copied === 'https://panel.example.test/setup/0'")
    row.locator("[data-action=qr]").click()
    assert page.input_value("#profile-qr-link") == BASE + "/setup/0"
    page.click("#profile-qr-dialog button[type=submit]")
    # Exercise the legacy tunnel-only path independently of the mixed editor.
    page.evaluate("openTunnelAccess(undefined,'member00')")
    assert page.input_value("#access-target") == "old"
    page.select_option("#access-target", "")
    page.click("#access-submit")
    pw.expect(page.locator("#access-change-list")).to_contain_text("published.example.test")
    assert not any(path.endswith("/tunnel") and method == 'POST' and not body.get("preview")
                   for path, method, body in calls)
    page.click("#submit-action")
    page.wait_for_selector("#access-dialog", state="hidden")
    assert ("/api/users/member00/tunnel", "POST", {"revision": "rev-1", "expected_profile": "0"*43,
                                                     "tunnel": "", "preview_token": "b"*72}) in calls
    pw.expect(page.locator("#toast.show.error")).to_have_text(page.evaluate("t('tunnelSessionsPending')"))
    page.click("#show-add")
    fits(page)
    assert page.locator("#new-tunnel").evaluate("el=>el.required && !el.checkValidity()")
    labels = page.locator("#new-tunnel option").all_text_contents()
    assert any("published.example.test" in label and "12" in label for label in labels)
    assert page.locator("#new-tunnel [value=down]").evaluate("el=>el.disabled")
    assert page.locator("#new-tunnel [value=fresh]").evaluate("el=>el.disabled")
    page.select_option("#new-tunnel", "next")
    page.fill("#add-form [name=username]", "another")
    page.fill("#add-form [name=password]", "sample-password")
    page.click("#add-form [type=submit]")
    page.wait_for_selector("#add-form", state="hidden")
    post, = [body for path, method, body in calls if path == "/api/users" and method == "POST"]
    assert post["tunnel"] == "next" and post["tunnel_revision"] == "rev-1"
    assert BASE + "/setup/new" in page.evaluate("window.copied")
    assert "/shared" not in page.evaluate("window.copied")
    policy.update(default="old", revision="rev-2")
    page.evaluate("load()")
    page.click("#show-add")
    assert page.input_value("#new-tunnel") == "old"
    assert not page.locator("#new-tunnel option[value='*']").count()
    # A background refresh must never turn a stale selection into an unrestricted account.
    page.fill("#add-form [name=username]", "stale")
    page.fill("#add-form [name=password]", "sample-password")
    policy.update(gateways=[], default="", revision="rev-3")
    page.evaluate("load()")
    assert page.input_value("#new-tunnel") == "old"
    page.click("#add-form [type=submit]")
    assert page.is_visible("#add-form")
    assert page.input_value("#new-tunnel") == "old"
    assert len([path for path, method, _ in calls if path == "/api/users" and method == "POST"]) == 1
    page.click("#cancel-add")
    page.click("#show-add")
    assert page.is_hidden("#new-tunnel")


def test_tunnel_access_bulk_selection_preview_and_conflict(panel):
    page, calls = panel
    tunnel_dashboard(page, "old")
    page.evaluate("showView('nodes')")
    for key in ('fresh', 'next'):
        page.click(f'[data-server-key="tunnel:{key}"] .server-tools > summary')
    for language in LABELS:
        page.click("#panel-menu > summary")
        page.select_option("#language-select", language)
        page.click("#panel-menu > summary")
        fits(page)
        page.click("[data-access-id=fresh]")
        assert page.locator("#access-dialog").evaluate("el=>el.scrollWidth <= el.clientWidth")
        page.click("#access-submit")
        pw.expect(page.locator("#action-title")).to_have_text(page.evaluate("t('confirmAction')"))
        pw.expect(page.locator("#action-message")).to_contain_text(page.evaluate("t('tunnelProtectWarning')"))
        pw.expect(page.locator("#submit-action")).to_have_text(page.evaluate("t('approveAction')"))
        pw.expect(page.locator("#cancel-action")).to_have_text(page.evaluate("t('cancel')"))
        assert page.locator("#action-dialog").evaluate("el=>el.scrollWidth <= el.clientWidth")
        page.click("#cancel-action")
        page.click("#access-cancel")
    page.click("[data-access-id=next]")
    assert page.locator("#access-members input:checked:disabled").count() == 1
    assert not page.is_visible("#access-disable")
    page.select_option("#access-filter", "old")
    page.fill("#access-search", "member1")
    page.click("#access-select")
    assert page.locator("#access-members input:checked").count() == 2
    page.click("#access-clear")
    assert page.locator("#access-members input:checked").count() == 0
    page.fill("#access-search", "")
    page.click("#access-select")
    page.select_option("#access-filter", "*")
    assert "13" in page.inner_text("#access-count")
    page.click("#access-preview-count")
    assert page.inner_text("#access-preview-list").split(", ") == [f"member{i:02d}" for i in range(12)]
    page.click("#access-submit")
    pw.expect(page.locator("#action-message")).to_contain_text("published.example.test → next.example.test · 12")
    assert all(body["preview"] for path, method, body in calls if path == "/api/tunnel-policy" and method == "POST")
    page.click("#cancel-action")
    page.check("#access-default")
    page.click("#access-submit")
    pw.expect(page.locator("#access-change-list li")).to_have_count(12)
    page.click("#submit-action")
    page.wait_for_selector("#access-dialog", state="hidden")
    post, = [body for path, method, body in calls if path == "/api/tunnel-policy" and method == "POST" and not body.get("preview")]
    pw.expect(page.locator("#toast.show:not(.error)")).to_have_text(page.evaluate("t('tunnelListSaved')"))
    assert post == {"gateway": "next", "managed": True, "revision": "rev-1", "default": "next", "preview_token": "b"*72,
                    "members": [{"username": f"member{i:02d}", "expected_profile": f"{i:043d}"}
                                for i in [12, *range(12)]]}
    page.route("**/api/tunnel-policy", lambda route: route.fulfill(status=409, json={"code": "tunnel_changed", "error": "conflict"}))
    page.click("[data-access-id=fresh]")
    page.click("#access-submit")
    page.wait_for_selector("#access-error")
    assert page.inner_text("#access-error") == page.evaluate("t('tunnel_changed')")
    assert page.is_visible("#access-dialog")
    page.route("**/api/tunnel-policy", lambda route: route.fulfill(status=400, json={"code": "tunnel_update_nodes", "error": "raw"}))
    page.click("#access-submit")
    pw.expect(page.locator("#access-error")).to_have_text(page.evaluate("t('tunnel_update_nodes')"))


def test_gateway_domain_request_and_cancel(panel):
    page, calls = panel
    dashboard(page)
    page.click("#panel-menu > summary")
    page.click('a[href="#nodes"]')
    page.click("#tunnel-settings > summary")
    domain = page.locator("#tunnel-domain")
    pw.expect(domain).to_have_text("old.example.test")
    page.click("#tunnel-change-domain")
    page.fill("#action-input", "new.example.test")
    page.click("#submit-action")
    pw.expect(domain).to_have_text("old.example.test → new.example.test")
    fits(page)
    page.click("#tunnel-change-domain")
    page.click("#submit-action")
    pw.expect(domain).to_have_text("old.example.test")
    assert [body for path, method, body in calls if method == "POST" and path == "/api/tunnel/domain"] == [
        {"gateway": "old.example.test", "domain": "new.example.test", "expected": "live"},
        {"gateway": "old.example.test", "domain": "old.example.test", "expected": "pending"},
    ]


def test_encrypted_telegram_migration_and_restore(panel):
    page, calls = panel
    dashboard(page)
    page.evaluate("""() => {
        const settings = { ...cachedState.settings, telegram_backup: {
            configured: true, chat_id: '1234', encryption_ready: false, interval_hours: '5'
        }};
        renderState({ ...cachedState, settings });
    }""")
    page.click("#open-backup-settings")
    assert page.is_visible("#backup-key-status")
    assert page.input_value("#backup-interval") == "5"
    page.select_option("#backup-interval", "off")
    assert page.is_disabled("#send-backup-now")
    assert page.inner_text("#backup-key-status") == page.evaluate("t('backupKeyNeeded')")
    phrase = "test-only old host recovery password"
    page.fill("#backup-passphrase", phrase)
    page.fill("#backup-confirm", "mismatch")
    page.click("#save-backup-settings")
    assert not any(path == "/api/backups/configure" for path, _, _ in calls)
    page.fill("#backup-confirm", phrase)
    page.click("#save-backup-settings")
    page.wait_for_selector("#send-backup-now:enabled")
    assert ("/api/backups/configure", "POST", {"passphrase": phrase, "token": "", "chat_id": "1234", "interval": "off"}) in calls
    assert not page.input_value("#backup-passphrase") and not page.input_value("#backup-confirm")
    page.click("#send-backup-now")
    assert page.is_disabled("#send-backup-now")
    pw.expect(page.locator("#backup-status")).to_have_text(page.evaluate("t('backupSentToast')"), timeout=8000)
    assert ("/api/backups/send", "POST", {}) in calls
    upload = page.locator("#restore-backup-file")
    upload.set_input_files({"name": "legacy.zip", "mimeType": "application/zip", "buffer": b"ZIP"})
    assert page.is_visible("#restore-legacy-hint") and not page.is_visible("#restore-passphrase")
    upload.set_input_files({"name": "old.ugbackup", "mimeType": "application/octet-stream", "buffer": b"UGBACKUP"})
    assert page.is_visible("#restore-passphrase") and not page.is_visible("#restore-legacy-hint")
    page.fill("#restore-passphrase", phrase)
    page.click("#restore-backup")
    page.click("#submit-action")
    pw.expect(page.locator("#restore-status")).to_have_text(page.evaluate("t('restoreRolledBack')"), timeout=8000)
    assert not page.input_value("#restore-passphrase")
    restore, = [body for path, method, body in calls if path == "/api/backups/restore"]
    assert phrase.encode() in restore and b"old.ugbackup" in restore
    assert phrase not in page.evaluate("JSON.stringify([localStorage,sessionStorage,cachedState,document.body.innerText])")
    fits(page)


def test_simple_backup_passphrase_requires_confirmation_only_when_saving(panel):
    page, calls = panel
    dashboard(page)
    page.locator("#open-backup-settings").dispatch_event("click")
    assert "8–256" in page.inner_text("#backup-key-rules")
    assert page.evaluate("""() => [7, 8, 15, 16, 256, 257].map(n => validBackupPassphrase('😀'.repeat(n)))""") == [
        False, True, True, True, True, False]
    for field in ("#backup-passphrase", "#backup-confirm"):
        page.fill(field, "1234567")
    page.click("#save-backup-settings")
    assert not any(path == "/api/backups/configure" for path, _, _ in calls)
    phrase = "82740136"
    for field in ("#backup-passphrase", "#backup-confirm"):
        page.fill(field, phrase)
    page.click("#save-backup-settings")
    pw.expect(page.locator("#action-message")).to_have_text(page.evaluate(r"t('backupKeyShort') + '\n\n' + t('backupKeyRotate')"))
    page.click("#cancel-action")
    assert not any(path == "/api/backups/configure" for path, _, _ in calls)
    assert page.input_value("#backup-passphrase") == phrase
    page.click("#save-backup-settings")
    page.click("#submit-action")
    pw.expect(page.locator("#backup-status")).to_have_text(page.evaluate("t('backupSettingsSaved')"))
    assert [body["passphrase"] for path, _, body in calls if path == "/api/backups/configure"] == [phrase]
    assert not page.input_value("#backup-passphrase") and not page.input_value("#backup-confirm")
    page.locator("#restore-backup-file").set_input_files({
        "name": "simple.ugbackup", "mimeType": "application/octet-stream", "buffer": b"UGBACKUP"})
    page.fill("#restore-passphrase", phrase)
    page.click("#restore-backup")
    with page.expect_request("**/api/backups/restore") as restore:
        page.click("#submit-action")
    assert phrase.encode() in restore.value.post_data_buffer
    assert phrase not in page.evaluate("JSON.stringify([localStorage,sessionStorage,cachedState,document.body.innerText])")
    fits(page)
