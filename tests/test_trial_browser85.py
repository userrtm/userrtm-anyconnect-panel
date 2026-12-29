"""Hourly trial and easy credential creation in the real customer form."""
import re

from test_ui_browser import LABELS, browser, dashboard, fits, panel, pw


def current_pair(page):
    return page.input_value("#new-username"), page.input_value("#new-password")


def test_trial_and_normal_credentials_only_sent_on_save(panel):
    page, calls = panel
    dashboard(page)
    for hours in (1, 2, None):
        page.click("#show-add")
        page.select_option("#credential-auto", "off")
        assert page.input_value("#new-expiry-mode") == "days"
        assert page.input_value("#new-days-wrap input") == "30"
        assert current_pair(page) == ("", "")
        if hours:
            page.fill("#new-days-wrap input", "0")
            page.select_option("#new-expiry-mode", "date")
            page.select_option("#new-expiry-mode", f"test{hours}")
            for selector in ("#new-days-wrap input", "#new-date-wrap input"):
                assert page.is_hidden(selector) and page.is_disabled(selector)
        previous = current_pair(page)
        saved = len([p for p, _, _ in calls if p == "/api/users"])
        for _ in range(2):
            page.click("#generate-credentials")
            name, password = current_pair(page)
            assert re.fullmatch(r"[acdefhjkmnprtuvwxy]{4}[2-9]{4}", name)
            assert re.fullmatch(r"[acdefhjkmnprtuvwxy]{13}[2-9]{4}", password)
            assert name != previous[0] and password != previous[1]
            assert password not in page.content()
            assert password not in page.evaluate("JSON.stringify(localStorage) + JSON.stringify(sessionStorage)")
            assert not page.evaluate("window.copied")
            assert len([p for p, _, _ in calls if p == "/api/users"]) == saved
            previous = name, password
        fits(page)
        page.click("#add-form [type=submit]")
        pw.expect(page.locator("#add-form")).to_be_hidden()
        pw.expect(page.locator("#add-form [type=submit]")).to_be_enabled()
        payloads = [data for path, method, data in calls if path == "/api/users" and method == "POST"]
        assert len(payloads) == saved + 1
        term = {"test_hours": hours} if hours else {"days": 30}
        assert payloads[-1] == {"username": name, "password": password, "max_same_clients": 1, **term}
        assert not page.evaluate("window.copied")


def test_retry_existing_name_and_keep_both_fields_on_random_failure(panel):
    page, calls = panel
    dashboard(page)
    page.click("#show-add")
    # First suggestion matches a hidden account. The second matches the form.
    # Byte 255 must be discarded for the 18-letter alphabet.
    page.evaluate("""() => {
        cachedState.users.at(-1).username = 'AAAA2222';
        const samples = [0,0,1,1,2,2,3,3];
        crypto.getRandomValues = bytes => {
          bytes.fill(samples.shift());
          if (bytes[0] === 2 && samples.length === 3) bytes[0] = 255;
          return bytes;
        };
    }""")
    page.fill("#new-username", "cccc3333")
    page.click("#generate-credentials")
    expected = "dddd4444", "e" * 13 + "5555"
    assert current_pair(page) == expected
    page.evaluate("() => { crypto.getRandomValues = bytes => bytes.fill(255); }")
    page.click("#generate-credentials")
    pw.expect(page.locator("#toast.error")).to_have_text(page.evaluate("t('credentialFailed')"))
    assert current_pair(page) == expected
    assert not any(path == "/api/users" for path, _, _ in calls)


def test_legacy_modes_and_manual_edits_remain_available(panel):
    page, calls = panel
    dashboard(page)
    page.click("#show-add")
    page.select_option("#new-expiry-mode", "test1")
    page.click("#generate-credentials")
    page.fill("#new-username", "manual")
    page.click("#generate-password")
    assert current_pair(page)[0] == "manual" and len(current_pair(page)[1]) == 24
    page.fill("#new-password", "manual-value")
    page.select_option("#new-expiry-mode", "days")
    assert page.is_enabled("#new-days-wrap input")
    page.select_option("#new-expiry-mode", "date")
    assert page.is_enabled("#new-date-wrap input")
    page.select_option("#new-expiry-mode", "unlimited")
    page.click("#add-form [type=submit]")
    pw.expect(page.locator("#add-form")).to_be_hidden()
    assert [data for path, _, data in calls if path == "/api/users"] == [
        {"username": "manual", "password": "manual-value", "max_same_clients": 1, "expires_at": None}
    ]


def test_localized_controls_fit_and_do_not_reset_trial(panel):
    page, _ = panel
    dashboard(page)
    page.click("#show-add")
    page.select_option("#new-expiry-mode", "test2")
    for code in LABELS:
        page.evaluate("code => {language = code; applyLanguage();}", code)
        assert page.input_value("#new-expiry-mode") == "test2"
        assert page.inner_text("#generate-credentials").strip() == page.evaluate("t('generateCredentials')")
        assert page.inner_text("#new-expiry-mode option:checked") == page.evaluate("t('trialTwoHours')")
        assert page.locator(".credential-field").evaluate_all(
            "fields => fields.length === 2 && fields.every(f => f.scrollWidth <= f.clientWidth)")
        fits(page)
    if page.viewport_size["width"] < 600:
        page.evaluate("() => {language = 'ru'; applyLanguage();}")
        for width in (320, 680):
            page.set_viewport_size({"width": width, "height": 800})
            assert page.locator("#generate-credentials").bounding_box()["height"] < 60
            fits(page)
