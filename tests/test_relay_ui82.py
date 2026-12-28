"""Authenticated relay updates and an offline dashboard with synthetic helper responses."""
import json
from importlib.util import find_spec
from types import SimpleNamespace
from unittest.mock import Mock

from test_telegram_api import BASE, HEADERS, SECRET, admin

PATH = "/api/update/ios-relay"
ORIGIN_HEADERS = {**HEADERS, "Origin": BASE, "Sec-Fetch-Site": "same-origin"}
BACKUP = "1829330580000000000"
READY = dict(active=False, eligible=True, backup="", message="Uygun", digest="0123456789ab")


def test_limited_helper_requests_status_and_action_logging(admin, monkeypatch):
    app, client = admin
    run = Mock()
    monkeypatch.setattr(app.subprocess, "run", run)
    for count, action in enumerate(("status", "install", "rollback")):
        data = READY if not count else dict(active=action == "install", message="İşlem tamamlandı.", backup=BACKUP)
        output = json.dumps({"ok": True, "data": dict(data, path=SECRET)})
        run.return_value = SimpleNamespace(returncode=0, stdout=output)
        if count:
            response = client.post(PATH, base_url=BASE, headers=ORIGIN_HEADERS, json={"action": action})
        else:
            response = client.get(PATH, base_url=BASE)
        assert response.status_code == 200 and response.cache_control.no_store
        assert response.get_json() == data
        assert json.loads(run.call_args.kwargs["input"]) == {"op": "ios_relay", "action": action}
        assert run.call_args.kwargs["timeout"] == 90
        assert len(app.recent_events()) == count
        assert SECRET not in str(app.recent_events())
    assert run.call_count == 3


def test_transport_login_csrf_origin_and_action_validation(admin, monkeypatch):
    app, client = admin
    worker = Mock()
    monkeypatch.setattr(app, "helper", worker)
    assert app.app.test_client().get(PATH, base_url=BASE).status_code == 401
    assert client.get(PATH, base_url=BASE.replace("https:", "http:")).status_code == 403
    assert client.get(PATH + "?action=install", base_url=BASE).status_code == 400
    assert client.get(PATH, json={"action": "install"}, base_url=BASE).status_code == 400
    assert client.post(PATH, base_url=BASE, json={"action": "install"}).status_code == 400
    assert client.post(PATH, base_url=BASE, headers=HEADERS, json={"action": "install"}).status_code == 403
    for extra in ({"Origin": "https://other.example.test"}, {"Sec-Fetch-Site": "same-site"}):
        assert client.post(PATH, base_url=BASE, headers={**ORIGIN_HEADERS, **extra},
                           json={"action": "install"}).status_code == 403
    for body in ('{"action":"status"}', '{"action":"install","action":"rollback"}', '[]',
                 '{"action":"install","id":"7"}', '{"action":true}', '{"action":["install"]}',
                 '{"op":"start_update"}', '{"action":"install"}' + ' ' * 128):
        assert client.post(PATH, base_url=BASE, headers=ORIGIN_HEADERS, data=body,
                           content_type="application/json").status_code == 400
    assert client.post(PATH, base_url=BASE, headers=ORIGIN_HEADERS, data={"action": "install"}).status_code == 400
    assert client.post(PATH + "?node=7", base_url=BASE, headers=ORIGIN_HEADERS, json={"action": "install"}).status_code == 400
    worker.assert_not_called()


def test_refuse_unverified_results_and_hide_sensitive_errors(admin, monkeypatch):
    app, client = admin
    worker = Mock(side_effect=[RuntimeError(SECRET), dict(READY, eligible="true"), dict(READY, digest=SECRET), READY])
    monkeypatch.setattr(app, "helper", worker)
    for _ in range(3):
        response = client.get(PATH, base_url=BASE)
        assert response.status_code == 503 and response.cache_control.no_store
        assert SECRET not in response.get_data(as_text=True)
    response = client.post(PATH, base_url=BASE, headers=ORIGIN_HEADERS, json={"action": "install"})
    assert response.status_code == 503


if find_spec("playwright"):
    from test_ui_browser import LABELS, browser, dashboard, fits, panel, pw

    def test_browser_explicit_confirmation_backup_rollback_and_failure(panel):
        page, calls = panel
        state = READY.copy()
        requests = []
        posts = []

        def intercept(route):
            request = route.request
            requests.append(request.method)
            if request.method == 'GET':
                return route.fulfill(json=state)
            posts.append((request.headers.get("x-csrf-token"), request.post_data_json))
            if len(posts) > 2:
                return route.fulfill(status=503, json={"error": SECRET})
            active = request.post_data_json == {"action": "install"}
            state.update(active=active, backup=BACKUP if active else "", message="Etkin." if active else "Hazır.")
            return route.fulfill(json=dict(active=active, backup=BACKUP, message="Tamamlandı."))

        page.route(BASE + PATH, intercept)
        dashboard(page)
        assert not requests
        page.evaluate("openSetting('settings-update')")
        button = page.locator('#ios-relay-action')
        pw.expect(button).to_be_enabled()
        assert requests == ["GET"]
        button.click()
        pw.expect(page.locator('#action-message')).to_contain_text(page.evaluate("t('iosRelayHint')"))
        page.click('#cancel-action')
        pw.expect(page.locator('#action-dialog')).to_be_hidden()
        assert not posts
        for action, label in (('install', 'iosRelayRollback'), ('rollback', 'iosRelayInstall')):
            button.click()
            page.click('#submit-action')
            pw.expect(button).to_have_text(page.evaluate("key => t(key)", label))
            pw.expect(button).to_be_enabled()
            pw.expect(page.locator('#ios-relay-result')).to_contain_text(BACKUP)
            assert posts[-1] == ('mock', {"action": action})
            for language in LABELS:
                page.evaluate("code => {language = code; applyLanguage()}", language)
                fits(page)
        button.click()
        page.click('#submit-action')
        pw.expect(page.locator('#ios-relay-status')).to_have_text(page.evaluate("t('iosRelayFailed')"))
        pw.expect(button).to_be_disabled()
        assert SECRET not in page.inner_text('#ios-relay')
        state.update(eligible=False, message="Uygun değil.")
        page.click('#ios-relay-refresh')
        pw.expect(page.locator('#ios-relay-status')).to_have_text("Uygun değil.")
        pw.expect(button).to_be_disabled()
        assert len(posts) == 3 and not [m for _, m, _ in calls if m != 'GET']
