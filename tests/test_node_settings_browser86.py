"""Isolated admin browser checks on mobile with two independent nodes."""

from test_node_browser74 import (
    browser, customer, dashboard15, fits, hub, installed, nodes, panel, pw,
)


def settings(page, h, node, count=0):
    reg = h.load_nodes()
    reg['nodes'][node['id']].update(version='1.8.86', ip='9.9.9.9', telemetry={'sessions':count})
    h.save_nodes(reg)
    page.evaluate('reloadAfterNodeWrite()')
    page.locator(f'[data-node="{node["id"]}"] [data-node-options]').click()
    pw.expect(page.locator('#node-options-address')).to_contain_text('east.example.test:443 · 9.9.9.9')
    assert page.locator('#node-options').evaluate('d => d.scrollWidth <= d.clientWidth')


def test_ip_and_domain_editors_are_scoped_to_card_and_preserve_draft(nodes):
    page, h, east, west = nodes
    original = h.META.read_bytes()
    other = h.load_nodes()['nodes'][west['id']]
    for scope, field, fixed, value in [
        ('ip', 'ip', 'host', '4.4.4.4'),
        ('domain', 'host', 'ip', 'other.example.test'),
    ]:
        settings(page, h, east)
        page.click('#node-edit-' + scope)
        pw.expect(page.locator('#node-install')).to_be_visible()
        pw.expect(page.locator('#node-install [name=operation]')).to_be_hidden()
        assert page.locator(f'#node-install [name={fixed}]').evaluate('el => el.readOnly')
        editable = page.locator(f'#node-install [name={field}]')
        editable.fill(value)
        page.evaluate('reloadAfterNodeWrite()')
        pw.expect(editable).to_have_value(value)
        page.click('#node-install-submit')
        pw.expect(page.locator('#node-install-cancel')).to_be_visible()
        reg = h.load_nodes()
        row = reg['nodes'][east['id']]
        assert row['change'][field] == value and row['change'][fixed] == row[fixed]
        assert row['ip'] == '9.9.9.9' and row['host'] == 'east.example.test'
        assert reg['nodes'][west['id']] == other
        page.click('#node-install-cancel')
        page.click('#submit-action')
        pw.expect(page.locator('#node-install')).to_be_hidden()
        assert not h.load_nodes()['nodes'][east['id']].get('change')
        assert h.META.read_bytes() == original
        fits(page)


def test_removal_requires_clear_sessions_and_single_confirmation(nodes):
    page, h, east, west = nodes
    original = h.META.read_bytes()
    settings(page, h, east, count=2)
    pw.expect(page.locator('#node-remove-impact')).to_contain_text('2')
    pw.expect(page.locator('#node-remove-checked')).to_be_disabled()
    page.click('#node-options [data-close]')
    pw.expect(page.locator('#node-options')).to_be_hidden()
    settings(page, h, east)
    page.click('#node-remove-checked')
    pw.expect(page.locator('#action-message')).to_contain_text('east.example.test')
    page.click('#cancel-action')
    pw.expect(page.locator('#action-dialog')).to_be_hidden()
    assert east['id'] in h.load_nodes()['nodes']
    page.click('#node-remove-checked')
    page.click('#submit-action')
    pw.expect(page.locator('#node-options')).to_be_hidden()
    pw.expect(page.locator('.node-card')).to_have_count(1)
    assert set(h.load_nodes()['nodes']) == {west['id']}
    assert h.META.read_bytes() == original
    fits(page)


def test_stale_dialog_and_expired_engine_do_not_override_live_status(nodes):
    page, h, east, west = nodes
    settings(page, h, east)
    reg = h.load_nodes()
    reg['nodes'][east['id']]['name'] = 'another admin changed this node'
    h.save_nodes(reg)
    page.evaluate('reloadAfterNodeWrite()')
    page.click('#node-edit-domain')
    pw.expect(page.locator('#node-options .modal-error')).to_be_visible()
    pw.expect(page.locator('#node-install')).to_be_hidden()
    page.click('#node-options [data-close]')
    pw.expect(page.locator('#node-options')).to_be_hidden()
    page.evaluate("""id => {
      const row = registeredNode(id);
      row.engine_sync = {phase:'expired'};
      row.status = 'ready';
      renderNodes();
    }""", east['id'])
    first = page.locator(f'[data-node="{east["id"]}"] [data-historical]')
    pw.expect(first).to_contain_text('Önceki motor')
    assert page.locator(f'[data-node="{west["id"]}"] [data-historical]').count() == 0
