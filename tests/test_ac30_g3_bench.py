"""Opt-in Flask + locked helper benchmark. Run with the tree to measure as cwd."""
import gc
import hashlib
import json
import math
import os
from pathlib import Path
import statistics
import sys
import tempfile
import time


def measure(size, repeat, output):
    from test_restore_integration import installed, load_module
    from test_customer_integrity import customer
    from test_tunnel_policy import hub, ONE
    from test_node_access74 import acl, BASE

    def token(kind, i):
        return hashlib.sha256(f'g3-{kind}:{i}'.encode()).hexdigest()[:43]

    with tempfile.TemporaryDirectory() as root:
        h, east, west = acl.__wrapped__(hub.__wrapped__(customer.__wrapped__(installed.__wrapped__(Path(root)))))
        # Freeze the helper clock so the two gateways and nodes do not transition mid-run.
        from types import SimpleNamespace
        now = int(time.time())
        h.time = SimpleNamespace(**{**vars(time), 'time': lambda: now})
        h.run = lambda *a, **k: sys.exit('unexpected host operation')
        h.maintenance_state = lambda **kw: {}
        os.environ.update(PANEL_SECRET_KEY='synthetic', PANEL_DB=str(h.PANEL_DATABASE))
        rows = {f'u{i:06d}': dict(status='active', created_at=now - 60, expires_at=now + 3600,
                                 max_same_clients=2, profile_token=token('p', i), setup_token=token('s', i),
                                 **({'nodes': [east['id']]} if i % 4 == 0 else
                                    {'tunnel': ONE} if i % 4 == 1 else {})) for i in range(size)}
        h.save_meta({'users': rows, 'tunnel_policy': {'managed': [ONE]}}, bulk=True)
        h.PASSWD.write_text(''.join(f'{name}:*:$6$example$accountOne\n' for name in rows))
        nodes = h.load_nodes()
        for key, revision in h.node_revisions(nodes['nodes']).items():
            nodes['nodes'][key]['revision'] = revision
        h.save_nodes(nodes)
        if os.environ.get('G3_DEVICE_REPORTS') == '1':
            from contextlib import closing
            web = load_module('g3_report_fixture', 'app.py')
            with closing(web.db()) as con:
                con.executemany(
                    "INSERT INTO setup_device_reports(username,model,platform,reported_at,setup_hash) VALUES(?,?,?,?,?)",
                    ((name, 'Pixel 9', 'Android', now, hashlib.sha256(row['setup_token'].encode()).hexdigest())
                     for name, row in rows.items()))
                con.commit()
        del rows
        times = {key: [] for key in ('cold_state', 'warm_state', 'list', 'unchanged', 'access', 'setup')}
        if output.exists():
            times = {key: value['ms'] for key, value in json.loads(output.read_text()).items()}
        for iteration in range(len(times['list']), repeat):
            target = size - 1
            if os.environ.get('G3_ROTATE') == '1':
                target -= iteration % size
            ref = hashlib.sha256(b'favorite.v1:' + token('p', target).encode()).hexdigest()
            gc.collect()
            web = load_module('g3_web', 'app.py')
            web.helper = h.locked_action
            client = web.app.test_client()
            with client.session_transaction(base_url=BASE) as session:
                if hasattr(web, 'admin_session_tag'):
                    from admin_fixture import bind_admin_session
                    bind_admin_session(web, session, 'bench')
                else:
                    # Use the original test fixture on the v1.8.93 tag only.
                    assert (Path.cwd() / 'VERSION').read_text().strip() == '1.8.93'
                    session.update(admin='bench', csrf='test-token', login_at=time.time())
            def sample(key, path, headers=None, status=200):
                t = time.perf_counter_ns()
                response = client.get(path, headers=headers or {}, base_url=BASE)
                assert response.status_code == status, (key, response.status_code)
                times[key].append(round((time.perf_counter_ns() - t) / 1e6, 4))
                return response.headers.get('ETag')
            for key in ('cold_state', 'warm_state'):
                sample(key, '/api/state', {'X-Panel-View': 'customers'})
            tag = sample('list', '/api/customers')
            assert tag
            sample('unchanged', '/api/customers', {'If-None-Match': tag}, 304)
            sample('access', '/api/nodes/access', {'X-Customer-Ref': ref})
            sample('setup', '/setup/' + token('s', target), {'User-Agent': 'Android'})
            print(size, iteration + 1, {k: v[-1] for k, v in times.items()}, flush=True)
            result = {key: {'p50': statistics.median(v), 'p95': sorted(v)[math.ceil(.95 * len(v)) - 1],
                            'ms': v} for key, v in times.items()}
            output.write_text(json.dumps(result, indent=2))


if __name__ == '__main__':
    sys.path[:0] = [str(Path.cwd() / 'tests'), str(Path.cwd())]
    for count in map(int, os.environ.get('G3_SIZES', '100,10000,100000').split(',')):
        measure(count, int(os.environ.get('G3_REPEATS', 20)), Path(f'{sys.argv[1]}-{count}.json'))
