"""Use the real nodes screen with intercepted, local browser requests."""
from test_ui_browser import BASE, browser, dashboard, panel, tunnel_dashboard


def test_node_refresh_serializes_requests_and_keeps_metrics_after_a_node_error(panel):
    page, _ = panel
    tunnel_dashboard(page)
    stats = page.evaluate("""async () => {
        clearInterval(customerRefreshTimer);
        const original = api;
        const calls = [];
        let current = 0, peak = 0;
        api = async path => {
            calls.push(path);
            peak = Math.max(peak, ++current);
            try {
                await Promise.resolve();
                if (path === '/api/nodes') throw new Error('Temporary outage');
                return await original(path);
            } finally { current--; }
        };
        showView('nodes');
        await Promise.all([loadNodes(), pollNodeView(), loadNodes()]);
        api = original;
        return {calls, peak, busy:$('#refresh-nodes').disabled};
    }""")
    assert stats == {'calls': ['/api/tunnel-metrics', '/api/nodes', '/api/customers'],
                     'peak': 1, 'busy': False}


def test_direct_links_skip_duplicate_accounts_and_hidden_metrics(panel):
    page, calls = panel
    page.goto(BASE + '/#nodes')
    page.wait_for_function('() => cachedState && nodeRouting && !nodeRequest')
    assert [path for path, _, _ in calls].count('/api/nodes') == 1
    assert not [path for path, _, _ in calls if path == '/api/customers']
    calls.clear()
    page.evaluate('loadNodes()')
    assert [path for path, _, _ in calls if path.startswith('/api/tunnel')] == []


def test_only_active_tunnel_work_uses_the_fast_timer(panel):
    page, _ = panel
    dashboard(page)
    result = page.evaluate("""async () => {
        showView('nodes');
        await nodeRequest;
        $('#tunnel-settings').open = true;
        await loadTunnel(true);
        const original = api, paths = [];
        api = async path => { paths.push(path); return tunnel; };
        nextNodePoll = Date.now() + 12000;
        await pollNodeView();
        const stable = paths.length;
        tunnel.phase = 'queued';
        await pollNodeView();
        const enrollment = paths.length;
        $('#tunnel-settings').open = false;
        tunnelWatchedRemovals.add(tunnel.domain);
        await pollNodeView();
        const removal = paths.length;
        checkingTunnel = tunnel.domain;
        await pollNodeView();
        checkingTunnel = null;
        document.body.dataset.view = 'customers';
        await pollNodeView();
        api = original;
        return [stable, enrollment, removal, paths.length];
    }""")
    assert result == [0, 1, 2, 2]
