"""One destination picker for new customers, preserving explicit grants."""
from test_ui_browser import LABELS, browser, dashboard, fits, panel, pw, tunnel_dashboard


NODE = "a" * 24
OFFLINE = "b" * 24
REMOTE = {"id": NODE, "name": "West <VPN>", "host": "west.example.test", "ready": True, "count": 17}


def server_form(page):
    policy = tunnel_dashboard(page, "old")
    policy["gateways"][0]["eligible"] = True
    page.evaluate("load()")
    nodes = [{"id": "local", "name": "local", "ready": True, "count": 5}, REMOTE,
             {"id": OFFLINE, "name": "", "host": "east.example.test", "ready": False, "count": 3}]
    page.route("**/api/nodes/access", lambda route: route.fulfill(json={"nodes": nodes}))
    page.click("#show-add")
    pw.expect(page.locator('#new-tunnel option[value="@node:' + NODE + '"]')).to_have_count(1)


def create(page, calls):
    page.select_option("#credential-auto", "off")
    page.click("#generate-credentials")
    page.click("#add-form [type=submit]")
    pw.expect(page.locator("#add-form")).to_be_hidden()
    pw.expect(page.locator("#add-form [type=submit]")).to_be_enabled()
    return [body for path, method, body in calls if path == "/api/users" and method == "POST"][-1]


def test_named_node_trial_overrides_default_tunnel_and_limit_resets(panel):
    page, calls = panel
    server_form(page)
    assert page.input_value("#new-tunnel") == "old"
    assert page.locator('#new-tunnel-field select').count() == 1
    assert not page.locator('#new-tunnel option[value="@node:local"], #new-node-mode').count()
    offline = page.locator(f'#new-tunnel option[value="@node:{OFFLINE}"]')
    assert offline.is_disabled() and "east.example.test" in offline.inner_text()
    page.select_option("#new-tunnel", "@node:" + NODE)
    page.select_option("#new-expiry-mode", "test2")
    limit = page.locator('#add-form [name=max_same_clients]')
    assert limit.input_value() == "1"
    for value in ("", "0", "11", "1.5"):
        limit.fill(value)
        assert not limit.evaluate("el => el.checkValidity()")
    limit.fill("10")
    for language in LABELS:
        page.evaluate("code => {language = code; applyLanguage();}", language)
        assert page.input_value("#new-tunnel") == "@node:" + NODE
        label = page.inner_text("#new-tunnel option:checked")
        assert "West <VPN>" in label and "west.example.test" in label
        assert page.evaluate("t('newNodeType88')") in label and page.evaluate("fill('tunnelCount',{count:17})") in label
        other = page.inner_text('#new-tunnel option[value=old]')
        assert page.evaluate("t('newTunnelType88')") in other and page.evaluate("fill('tunnelCount',{count:12})") in other
        fits(page)
    body = create(page, calls)
    assert body["nodes"] == [NODE] and body["max_same_clients"] == 10 and body["test_hours"] == 2
    assert not ({"tunnel", "tunnels", "tunnel_all", "node_all"} & body.keys())
    page.click("#show-add")
    assert limit.input_value() == "1" and page.input_value("#new-tunnel") == "old"
    limit.fill("6")
    page.click("#cancel-add")
    page.click("#show-add")
    assert limit.input_value() == "1"
    body = create(page, calls)
    assert body["tunnel"] == "old" and body["max_same_clients"] == 1 and "nodes" not in body


def test_mixed_grants_and_all_are_separate_and_explicit(panel):
    page, calls = panel
    server_form(page)
    page.select_option("#new-tunnel", "@multi")
    old = page.locator('#new-tunnel-list input[value="old"]')
    remote = page.locator(f'#new-tunnel-list input[value="@node:{NODE}"]')
    old.uncheck()
    assert not page.locator("#new-tunnel").evaluate("el => el.checkValidity()")
    remote.check()
    old.check()
    page.evaluate("load()")
    assert remote.is_checked() and old.is_checked()
    body = create(page, calls)
    assert body["nodes"] == [NODE] and body["tunnels"] == ["old"] and body["tunnel_revision"] == "rev-1"
    assert not ({"tunnel", "node_all", "tunnel_all"} & body.keys())
    page.click("#show-add")
    page.select_option("#new-tunnel", "@nodes")
    page.select_option("#new-tunnel", "@multi")
    page.check('#new-tunnel-list input[value="@all"]')
    assert not old.is_checked() and not remote.is_checked()
    assert page.is_checked('#new-tunnel-list input[value="@nodes"]')
    remote.check()
    assert not page.is_checked('#new-tunnel-list input[value="@nodes"]')
    page.check('#new-tunnel-list input[value="@nodes"]')
    assert not remote.is_checked()
    body = create(page, calls)
    assert body["node_all"] and body["tunnel_all"] and body["tunnel_revision"] == "rev-1"
    assert not ({"tunnel", "tunnels", "nodes"} & body.keys())


def test_late_node_reply_cannot_replace_the_next_forms_selection(panel):
    page, calls = panel
    dashboard(page)
    page.evaluate("""() => {
        const original = api;
        window.nodeReplies = [];
        api = (path,...args) => path === '/api/nodes/access' ?
            new Promise(resolve => nodeReplies.push(resolve)) : original(path,...args);
    }""")
    page.click("#show-add")
    page.click("#cancel-add")
    page.click("#show-add")
    page.evaluate("node => nodeReplies[1]({nodes:[node]})", REMOTE)
    page.select_option("#new-tunnel", "@node:" + NODE)
    page.evaluate("nodeReplies[0]({nodes:[]})")
    assert page.input_value("#new-tunnel") == "@node:" + NODE
    assert create(page, calls)["nodes"] == [NODE]
