"""Customer node picker, using the real preview and apply flow on a disposable hub."""
import pytest

from test_node_access74 import apply, sync
from test_node_browser74 import commit, nodes, review
from test_tunnel_dashboard import dashboard15
from test_tunnel_policy import customer, hub, installed
from test_ui_browser import browser, panel, pw


@pytest.mark.parametrize('local_position', [None, 0, 1], ids=['remote-only', 'main-first', 'main-last'])
def test_individual_picker_changes_only_remote_grants(nodes, local_position):
    page, h, east, west = nodes
    before, after = [east['id']], [west['id']]
    if local_position is not None:
        before.insert(local_position, 'local')
        after.insert(local_position, 'local')
    apply(h, 'selected', before, users=['paid02'])
    sync(h, east)
    original = h.load_meta()['users']
    page.evaluate("openNodeAccess({username:'paid02'})")
    targets = page.locator('#node-access-targets')
    pw.expect(targets.locator('input')).to_have_count(2)
    pw.expect(page.locator('#node-access-edit [value="local"]')).to_have_count(0)
    old = targets.locator(f'input[value="{east["id"]}"]')
    pw.expect(old).to_be_checked()
    old.uncheck()
    # A hidden grant must never turn an empty visible selection into a move.
    page.click('#node-submit')
    pw.expect(page.locator('#node-access .modal-error')).to_contain_text('Sunucu seç')
    targets.locator(f'input[value="{west["id"]}"]').check()
    with page.expect_response('**/api/nodes/access') as response:
        review(page)
    changes = response.value.json()['changes']
    assert [(row['username'], row['before'], row['after']) for row in changes] == [('paid02', before, after)]
    assert h.load_meta()['users'] == original
    commit(page)
    assert h.load_meta()['users'] == {**original, 'paid02': dict(original['paid02'], nodes=after)}


def test_bulk_still_has_main_and_no_remote_cannot_grant_local(dashboard15):
    page = dashboard15.page
    page.click('#tab-nodes')
    page.click('#node-access-bulk')
    pw.expect(page.locator('#node-access-targets input[value="local"]')).to_be_visible()
    page.click('#node-access [data-close]')
    pw.expect(page.locator('#node-access')).to_be_hidden()
    page.evaluate("openNodeAccess({username:'paid02'})")
    pw.expect(page.locator('#node-access-targets')).to_contain_text(page.evaluate("t('nodeEmpty')"))
    pw.expect(page.locator('#node-access-targets input')).to_have_count(0)
    pw.expect(page.locator('#node-submit')).to_be_hidden()
    assert all(method == 'GET' for method, _, _ in dashboard15.requests)


def test_reused_name_never_inherits_a_stale_row_action(nodes):
    page, h, east, west = nodes
    page.evaluate("showView('customers')")
    page.fill("#customer-search", "paid02")
    row = page.locator('details[data-user="paid02"]')
    row.locator('summary').click()
    row.locator('[data-menu-toggle]').click()
    meta = h.load_meta()
    meta['users']['paid02']['profile_token'] = 'm' * 43
    h.save_meta(meta)
    before = h.META.read_bytes()
    with page.expect_response('**/api/nodes/access') as response:
        row.locator('[data-action="nodes"]').click()
    assert 'm' * 43 not in response.value.text()
    pw.expect(page.locator('#node-access .modal-error')).to_contain_text(page.evaluate("t('node_changed')"))
    pw.expect(page.locator('#node-submit')).to_be_hidden()
    assert h.META.read_bytes() == before


def test_removing_first_remote_keeps_relative_order_of_remaining_nodes(nodes):
    page, h, east, west = nodes
    apply(h, 'selected', [east['id'], 'local', west['id']], users=['paid02'])
    sync(h, east)
    sync(h, west)
    page.evaluate("openNodeAccess({username:'paid02'})")
    page.locator(f'#node-access-targets input[value="{east["id"]}"]').uncheck()
    review(page)
    commit(page)
    assert h.load_meta()['users']['paid02']['nodes'] == ['local', west['id']]
