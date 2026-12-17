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
    users = [{"username": f"member{i:02d}", "created_at": now - 60 - i, "status": "active",
              "max_same_clients": 10, "setup_url": f"{BASE}/setup/{i}"} for i in range(25)]
    users[1].update(status="disabled", password_missing=True)
    users[2].update(setup_device_model="Setup-only", setup_device_platform="Android")
    model = {"model": "SM-S948B", "agent": "AnyConnect", "platform": "Android"}
    state = {
        "service": {"active": "active"}, "shared_setup_url": BASE + "/shared", "users": users,
        "settings": {"domain": "vpn.example.test", "auth_file_exists": True,
                     "subscription_base_url": BASE, "telegram_backup": {"configured": True}},
    }
    telemetry = {"server_time": now, "available": True, "recording": True, "users": {
        "member00": {"sessions": 10, "dtls": 10, "devices": [model] * 10,
                     "device_history": [{**model, "first_seen": now - 20, "last_seen": now}] * 2},
        "member02": {"sessions": 1, "devices": [{"agent": "OpenConnect", "platform": "Android"}],
                     "last_device": {"model": "Previous"}},
    }}
    replies = {
        "/api/state": state, "/api/customers": {"users": users}, "/api/telemetry": telemetry,
        "/api/update": {"current": "1.8.31", "latest": "1.8.31"}, "/api/versions/snapshots": {},
        "/api/nodes": {"nodes": [{"id": f"n{i}", "host": f"node{i}.example.test", "port": 443,
                                   "name": f"Node {i}", "status": "ready"} for i in range(2)],
                       "active": "local", "standby": "n1"},
        "/api/tunnel": {"gateways": [], "domain": None}, "/api/diagnostics/targets": {},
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
        if path in ("/static/app.js", "/static/style.css"):
            return route.fulfill(path=ROOT / path[1:])
        if path.startswith("/api/"):
            calls.append((path, req.method, req.post_data_json))
            return route.fulfill(json=replies.get(path, {}))
        return route.fulfill(status=204)

    page.route("**/*", intercept)
    yield page, calls
    page.close()
    assert not errors


def dashboard(page):
    page.goto(BASE)
    page.wait_for_selector(".customer-paused")
    page.wait_for_function("() => !document.querySelector('#refresh-customers').classList.contains('panel-refreshing')")


def fits(page):
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")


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
            if view == "settings":
                page.click('[data-i18n="telegramBackupTitle"]')
                if not page.is_visible("#backup-interval"):
                    page.click('[data-i18n="telegramBackupTitle"]')
                assert page.locator("#backup-interval option").evaluate_all("options=>options.map(o=>o.value)") == ["off", "5", "10", "24"]
                assert page.is_enabled("#send-backup-now")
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
    assert page.locator("select[name=max_same_clients] option").count() == 10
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
    assert unknown.locator(".customer-device").inner_text() == page.evaluate("t('modelNotReported')")
    unknown.locator("summary").click()
    unknown.locator("[data-action=clients]").click()
    assert "Setup-only" in page.inner_text("#client-history-list")
    assert page.evaluate("t('deviceModelFromSetup')") in page.inner_text("#client-history-list")
    page.click("#client-history-dialog button[type=submit]")
    unknown.locator("summary").click()
    paused = page.locator("details[data-user=member01]")
    assert paused.locator(".customer-paused").is_visible()
    paused.locator("summary").click()
    for typed in ("wrong", "member01"):
        paused.locator("[data-menu-toggle]").click()
        assert paused.locator("[role=switch]").is_disabled()
        paused.locator("[data-action=force-delete]").click()
        page.click("#submit-action")
        page.fill("#action-input", typed)
        page.click("#submit-action")
        page.wait_for_selector("#action-dialog", state="hidden")
        if typed == "wrong":
            assert not any(method == "DELETE" for _, method, _ in calls)
    page.wait_for_function("document.querySelector('#toast').textContent === t('customerDeleted')")
    assert [call for call in calls if call[1] == "DELETE"] == [("/api/users/member01", "DELETE", {"force": True})]
