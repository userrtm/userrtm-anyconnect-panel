"""Move one customer from Diğer using real panel routes and isolated VPN inventories."""
from unittest.mock import Mock

import pytest

from test_node_browser74 import nodes
from test_server_access86 import with_inventory
from test_server_access90 import local_worker
from test_tunnel_dashboard import dashboard15
from test_tunnel_policy import ONE, customer, hub, installed
from test_ui_browser import browser, fits, panel, pw


def open_move(page):
    page.evaluate("showView('customers')")
    page.fill('#customer-search', 'paid02')
    row = page.locator('details[data-user=paid02]')
    row.locator('summary').click()
    row.locator('[data-menu-toggle]').click()
    row.locator('[data-action=server-move]').click()
    pw.expect(page.locator('#access-group')).to_be_hidden()
    pw.expect(page.locator('#access-mode')).to_have_value('move-server')
    pw.expect(page.locator('#move-timing')).to_have_value('wait')
    fits(page)


def confirm(page, h, before, mode, nodes, tunnels, timing='wait'):
    with page.expect_response('**/api/server-access') as preview:
        page.click('#access-submit')
    assert preview.value.ok, preview.value.text()
    payload = preview.value.request.post_data_json
    assert payload['preview'] and payload['mode'] == mode
    assert payload.get('timing', 'wait') == timing
    assert sorted(payload['nodes']) == sorted(nodes) and payload['tunnels'] == tunnels
    assert [member['username'] for member in payload['members']] == ['paid02']
    assert h.load_meta()['users'] == before
    pw.expect(page.locator('#access-change-list')).to_contain_text('east.example.test')
    assert page.locator('#action-dialog').evaluate('d => d.scrollWidth <= d.clientWidth')
    with page.expect_response('**/api/server-access') as commit:
        page.click('#submit-action')
    assert commit.value.ok, commit.value.text()
    pw.expect(page.locator('#access-dialog')).to_be_hidden()
    after = h.load_meta()['users']
    assert after == {**before, 'paid02': after['paid02']}
    h.close_tunnel_sessions.assert_not_called()
    return after['paid02'], commit.value.json()


@pytest.mark.parametrize('timing', ['wait', 'now'])
def test_customer_move_one_named_node(nodes, timing):
    page, h, east, west = nodes
    registry = h.load_nodes()
    registry['nodes'][west['id']]['maintenance'] = True
    h.save_nodes(registry)
    before = h.load_meta()['users']
    inventory = with_inventory(h)
    inventory.return_value = [local_worker(19, ONE, 'paid02'), local_worker(27, ONE, 'paid03')]
    # No real worker commands. Only an explicit immediate replacement may request a disconnect.
    disconnect = Mock()
    h.runpy.run_path(h.TRAFFIC)['disconnect_sessions'] = disconnect
    open_move(page)
    for server, label in ((east, 'east'), (west, 'west')):
        option = page.locator(f'#move-target option[value="@node:{server["id"]}"]')
        pw.expect(option).to_contain_text(f'Node · {label} · {label}.example.test')
        pw.expect(option).to_have_js_property('disabled', server == west)
    tunnel = page.locator(f'#move-target option[value="{ONE}"]')
    pw.expect(tunnel).to_contain_text('Tünel · ')
    pw.expect(tunnel).to_contain_text(ONE)
    pw.expect(tunnel).to_have_js_property('disabled', False)
    pw.expect(page.locator('#move-target option[value="@node:local"]')).to_have_count(0)
    page.select_option('#access-mode', 'move-permitted')
    pw.expect(page.locator(f'#access-tunnels input[value="@node:{west["id"]}"]')).to_be_disabled()
    page.select_option('#access-mode', 'move-server')
    page.select_option('#move-target', ONE)
    page.select_option('#move-target', '@node:' + east['id'])
    page.select_option('#move-timing', timing)
    row, result = confirm(page, h, before, 'node', [east['id']], [], timing)
    if timing == 'wait':
        assert result['queued'] == 1 and not result['applied']
        pending = row['pending_move']
        assert pending['grant'] == {'nodes': [east['id']]}
        assert row == dict(before['paid02'], pending_move=pending)
        disconnect.assert_not_called()
    else:
        assert result['applied'] == 1 and not result['queued']
        assert row['nodes'] == [east['id']] and not row.get('tunnel') and 'pending_move' not in row
        disconnect.assert_called_once()
        assert list(disconnect.call_args.args[0]) == ['paid02']


@pytest.mark.parametrize('mixed', [True, False], ids=['mixed', 'two-nodes'])
def test_customer_move_permitted_servers(nodes, mixed):
    page, h, east, west = nodes
    before = h.load_meta()['users']
    with_inventory(h)
    open_move(page)
    page.select_option('#access-mode', 'move-permitted')
    pw.expect(page.locator('#move-target')).to_be_hidden()
    choices = page.locator('#access-tunnels')
    for host in ('east.example.test', 'west.example.test', ONE):
        pw.expect(choices).to_contain_text(host)
    pw.expect(choices.locator('input[value="@node:local"]')).to_have_count(0)
    selected = [east['id']] if mixed else [east['id'], west['id']]
    tunnels = [ONE] if mixed else []
    for value in ['@node:' + key for key in selected] + tunnels:
        choices.locator(f'input[value="{value}"]').check()
    fits(page)
    row, result = confirm(page, h, before, 'servers', selected, tunnels)
    assert result['applied'] == 1 and not result['queued'] and not result['disconnect_count']
    assert sorted(row['nodes']) == sorted(selected) and 'pending_move' not in row
    assert row.get('tunnel') == (ONE if mixed else None)
