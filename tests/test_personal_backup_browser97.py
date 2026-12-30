"""Chromium with local panel fixtures. No VPN clients or external endpoints."""
from test_customer_access_browser90 import (BASE, LABELS, ONE, browser, customer, dashboard15, fits, hub,
                                            installed, nodes, open_editor, panel, pw, with_inventory)


def test_one_fixed_route_preview_cancel_and_confirm(nodes):
    page, h, east, west = nodes
    if page.viewport_size['width'] < 500:
        page.set_viewport_size(dict(width=320, height=700))
    with_inventory(h)
    before = h.load_meta()['users']
    page.evaluate("showView('customers')")
    page.select_option('#customer-filter', 'single')
    for lang in LABELS:
        page.evaluate("lang=>{ language=lang; applyLanguage(); }", lang)
        editor = open_editor(page, 'paid02')
        backup = editor.locator('[data-access-backup]')
        pw.expect(backup).to_be_visible()
        backup.check()
        first = editor.locator(f'input[value="{ONE}"]')
        target = editor.locator(f'input[value="{east["id"]}"]')
        alternative = editor.locator(f'input[value="{west["id"]}"]')
        pw.expect(first).to_be_checked()
        pw.expect(first).to_be_disabled()
        pw.expect(editor.locator('[name=node_all]')).to_be_hidden()
        pw.expect(editor.locator('[data-access-save]')).to_be_disabled()
        pw.expect(alternative).to_be_enabled()
        target.check()
        pw.expect(alternative).to_be_disabled()
        assert editor.evaluate('e=>e.scrollWidth<=e.clientWidth')
        with page.expect_response('**/api/server-access') as preview:
            editor.locator('[data-access-save]').click()
        body = preview.value.request.post_data_json
        assert body['mode'] == 'backup' and body['preview'] is True
        assert body['tunnels'] == [ONE] and body['nodes'] == [east['id']]
        assert preview.value.ok and preview.value.json()['changes'][0]['backup']
        pw.expect(page.locator('#action-title')).to_have_text(page.evaluate("t('backupAsk97')"))
        pw.expect(page.locator('#submit-action')).to_have_text(page.evaluate("t('backupAdd97')"))
        message = page.inner_text('#action-dialog')
        assert 'paid02' in message and ONE in message and 'east.example.test' in message
        assert before['paid02']['profile_token'] not in message and 'backupAsk97' not in message
        assert page.evaluate('d=>d.scrollWidth<=d.clientWidth', page.query_selector('#action-dialog'))
        fits(page)
        page.click('#cancel-action')
        assert h.load_meta()['users'] == before
        if lang != list(LABELS)[-1]:
            editor.locator('[data-access-cancel]').click()
            page.keyboard.press('Escape')

    with page.expect_response('**/api/server-access'):
        editor.locator('[data-access-save]').click()
    with page.expect_response('**/api/server-access') as result:
        page.click('#submit-action')
    assert result.value.ok and result.value.json()['applied'] == 1
    page.evaluate('async () => { if (customerSyncRequest) await customerSyncRequest; }')
    pw.expect(page.locator('details[data-user="paid02"]')).to_have_count(0)
    users = h.load_meta()['users']
    assert users['paid02'].pop('backup_primary')['order'] == ['tunnel', 'node']
    assert users == {**before, 'paid02':dict(before['paid02'], nodes=[east['id']])}
    h.close_tunnel_sessions.assert_not_called()
    page.select_option('#customer-filter', 'all')
    editor = open_editor(page, 'paid02')
    pw.expect(editor.locator('[data-access-backup]')).to_be_hidden()
    pw.expect(editor.locator('.customer-access-hint')).to_contain_text(ONE)
    pw.expect(editor.locator('.customer-access-hint')).to_contain_text('east.example.test')
