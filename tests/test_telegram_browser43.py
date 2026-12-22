"""Offline Chromium checks for Telegram backup history and scheduling."""
import time

from test_ui_browser import BASE, LABELS, browser, dashboard, fits, panel, pw


def summary(**values):
    return {"last_success_at": None, "last_failure_at": None, "next_run_at": None,
            "last_success_kind": None, "last_failure_kind": None, "error_code": None, **values}


def open_backup(page, payload):
    def respond(route):
        if not payload:
            return route.fulfill(status=503, json={"error": "private worker text"})
        route.fulfill(json=payload)

    page.route(BASE + "/api/maintenance", respond)
    dashboard(page)
    page.click("#panel-menu > summary")
    page.click('a[href="#settings"]')
    with page.expect_response(BASE + "/api/maintenance"):
        page.click("#telegram-backups > summary")
    page.wait_for_selector("#backup-summary-refresh:enabled")


def refresh(page):
    with page.expect_response(BASE + "/api/maintenance"):
        page.click("#backup-summary-refresh")
    page.wait_for_selector("#backup-summary-refresh:enabled")


def stamp(page, epoch):
    return page.evaluate("ts => dateText(ts, {dateStyle:'medium',timeStyle:'short'})", epoch)


def translated(page, key):
    return page.evaluate("key => t(key)", key)


def test_localized_summary_shows_last_failure_and_later_success(panel):
    page, calls = panel
    now = int(time.time())
    values = summary(last_success_at=now-120, last_success_kind="manual", next_run_at=now+17880,
                     last_failure_at=now-900, last_failure_kind="automatic", error_code="delivery_failed")
    payload = {"telegram_backup": {"configured": True, "encryption_ready": True, "interval_hours": "5", "summary": values}}
    open_backup(page, payload)
    for lang in LABELS:
        page.click("#panel-menu > summary")
        page.select_option("#language-select", lang)
        page.click("#theme-toggle")
        page.click("#panel-menu > summary")
        assert page.inner_text("#backup-summary-title") == translated(page, "backupSummaryTitle")
        for selector, field in (("last-success", "last_success_at"), ("next-run", "next_run_at"),
                                ("last-failure", "last_failure_at")):
            assert page.inner_text(f"#backup-{selector} .backup-value") == stamp(page, values[field])
        assert translated(page, "backupManualKind") in page.inner_text("#backup-last-success")
        assert translated(page, "backupAutoKind") in page.inner_text("#backup-last-failure")
        assert translated(page, "backupDeliveryFailed") in page.inner_text("#backup-last-failure")
        assert page.get_attribute("#backup-last-failure", "data-tone") != "failure"
        assert page.locator("#backup-summary").evaluate("el => el.scrollWidth <= el.clientWidth")
        fits(page)
    assert not any(path.startswith("/api/backups/") for path, _, _ in calls)


def test_schedule_states_refresh_preserves_unsaved_fields(panel):
    page, _ = panel
    now = int(time.time())
    backup = {"configured": True, "encryption_ready": True, "interval_hours": "off", "summary": summary()}
    payload = {"telegram_backup": backup}
    open_backup(page, payload)
    assert translated(page, "backupNoneSent") in page.inner_text("#backup-last-success")
    assert translated(page, "backupNoFailure") in page.inner_text("#backup-last-failure")
    assert translated(page, "backupOff") in page.inner_text("#backup-next-run")
    page.fill("#telegram-chat-id", "999")
    page.fill("#backup-passphrase", "not-saved")
    page.select_option("#backup-interval", "10")
    for patch, key in [
        ({"configured": False}, "backupNotConfigured"),
        ({"configured": True, "interval_hours": "5", "encryption_ready": False}, "backupPaused"),
        ({"encryption_ready": True}, "unknown"),
        ({"summary": summary(next_run_at=now-10)}, "backupDue"),
        ({"summary": summary(next_run_at=now-4200)}, "backupOverdue")
    ]:
        backup.update(patch)
        refresh(page)
        assert translated(page, key) in page.inner_text("#backup-next-run")
    backup["summary"] = summary(last_failure_at=now-5, error_code="private worker text")
    refresh(page)
    assert translated(page, "backupFailed") in page.inner_text("#backup-last-failure")
    assert page.get_attribute("#backup-last-failure", "data-tone") == "failure"
    payload.clear()
    refresh(page)
    assert page.is_visible("#backup-summary-error")
    assert stamp(page, now-5) in page.inner_text("#backup-last-failure")
    assert "private worker text" not in page.inner_text("body")
    assert page.input_value("#telegram-chat-id") == "999"
    assert page.input_value("#backup-passphrase") == "not-saved"
    assert page.input_value("#backup-interval") == "10"
    fits(page)


def test_updated_schedule_and_manual_job_results_without_reload(panel):
    page, _ = panel
    now = int(time.time())
    backup = {"configured": True, "encryption_ready": True, "interval_hours": "off", "summary": summary()}
    status = {"id": "send-job", "phase": "idle"}
    open_backup(page, {"telegram_backup": backup, "backup_status": status})
    backup.update(interval_hours="5", summary=summary(next_run_at=now+600))
    page.route(BASE + "/api/backups/configure", lambda route: route.fulfill(json=backup))
    page.select_option("#backup-interval", "5")
    page.click("#save-backup-settings")
    pw.expect(page.locator("#backup-next-run .backup-value")).to_have_text(stamp(page, now+600))
    status.update(phase="failed", error_code="worker_start_failed")
    backup["summary"].update(last_failure_at=now-600, error_code="worker_start_failed")
    page.click("#send-backup-now")
    pw.expect(page.locator("#backup-last-failure small")).to_contain_text(
        translated(page, "backupWorkerFailed"), timeout=8000)
    status.update(phase="sent", error_code=None)
    backup["summary"].update(last_success_at=now, last_success_kind="manual", next_run_at=now+18000)
    page.click("#send-backup-now")
    pw.expect(page.locator("#backup-last-success .backup-value")).to_have_text(stamp(page, now), timeout=8000)
    assert page.inner_text("#backup-next-run .backup-value") == stamp(page, now+18000)
    assert page.inner_text("#backup-last-failure .backup-value") == stamp(page, now-600)
    assert page.is_enabled("#send-backup-now")
    fits(page)
