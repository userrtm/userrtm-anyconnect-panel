"""One-server activation across the authenticated web API, hub and three synthetic agents."""
import json
from types import SimpleNamespace
import pytest

from test_device_idle_fleet99 import gateways, protected_files
from test_session_admission import fleet, installed, gated


@pytest.fixture
def manual(gateways):
    lab = gateways
    lab.rows = [[{'Username': 'alice', 'ID': 130+i, 'State': 'connected',
                  'raw_connected_at': 1710000000 + i}] for i in range(4)]

    def command(i):
        service = lab.services[i]
        def call(*args, **kw):
            if args[0] == 'occtl':
                return SimpleNamespace(stdout=json.dumps(lab.rows[i]), returncode=0)
            return service.command(*args, **kw)
        return call

    lab.h.device_gateway_command = command(0)
    for i, n in enumerate(lab.nodes, 1):
        a = n.agent
        a.command = command(i)
        original = a.collect_node_report
        def report(i=i, original=original):
            result = original()
            result['summary']['sessions'] = len(lab.rows[i])
            return result
        a.collect_node_report = report
    lab.tick()
    lab.tick()

    def preview(i, status=200):
        plan = lab.operation()['activation']
        host = lab.nodes[i-1].agent.read_json(lab.nodes[i-1].agent.CONFIG, {})['host'] if i else 'Ana VPN'
        index, = [j for j, name in enumerate(plan['names']) if host in name]
        target = dict(targets=plan['targets'], index=index)
        view = lab.operation('preview', status=status, **target)
        if status != 200:
            return
        assert view['name'] == plan['names'][index] and plan['manual'][index]
        assert view['remote'] is bool(i) and view['sessions'] == len(lab.rows[i])
        return dict(target, sessions=view['sessions'], sampled=view['sampled'],
                    proof=view['proof'], interrupt=bool(view['sessions']))

    lab.preview = preview
    return lab


@pytest.mark.parametrize('i', [0, 1, 2, 3])
@pytest.mark.parametrize('busy', [True, False])
def test_one_server_no_implicit_enrollment_or_other_jobs(manual, i, busy):
    lab = manual
    if not busy:
        lab.rows[i] = []
        lab.tick()
    before = protected_files(lab)
    req = lab.preview(i)
    assert not lab.h._activation_file().exists()
    assert not any(s.launches for s in lab.services)
    result = lab.operation('now', **req)
    assert result['activation']['running'] == req['index']
    assert result['activation']['single'] and not result['until'] and not result['devices']
    lab.operation('now', status=400, **req)
    if i:
        assert not any(s.launches for s in lab.services)
        lab.nodes[i-1].agent.synchronize()
        assert len(lab.services[i].launches) == 1
        lab.nodes[i-1].agent.activate_idle_device()
    else:
        assert len(lab.services[0].launches) == 1
        assert lab.h.run_local_activation(lab.services[0].launches[0][-1]) == 'ready'
    lab.tick()
    lab.tick()
    result = lab.operation()
    assert result['activation']['ready'] == 1 and not result['activation']['scheduled']
    assert result['ready'] and not result['until'] and not result['devices']
    assert [s.restarts for s in lab.services] == [int(i == j) for j in range(4)]
    approved = lab.operation('allow')
    assert approved['until'] and not approved['devices']
    assert not approved['activation']['scheduled'] and sum(approved['activation']['manual']) == 3
    assert not lab.operation('cancel')['until']
    assert [s.restarts for s in lab.services] == [int(i == j) for j in range(4)]
    assert protected_files(lab) == before


@pytest.mark.parametrize('i', [0, 2])
def test_existing_plan_keeps_deadline_other_busy_servers_wait(manual, i):
    lab = manual
    job = lab.operation('schedule', targets=lab.operation()['activation']['targets'])['activation']
    req = lab.preview(i)
    result = lab.operation('now', **req)['activation']
    assert not result['single'] and result['until'] == job['until']
    lab.tick()
    if i:
        lab.nodes[i-1].agent.activate_idle_device()
    else:
        assert lab.h.run_local_activation(lab.services[0].launches[0][-1]) == 'ready'
    lab.tick()
    lab.tick()
    state = lab.operation()['activation']
    assert state['ready'] == 1 and state['scheduled'] and state['running'] == -1
    assert sum(s.restarts for s in lab.services) == 1
    lab.operation('unschedule', targets=state['targets'])
    assert not lab.h._activation_file().exists()


@pytest.mark.parametrize('i', [0, 1])
@pytest.mark.parametrize('field', ['interrupt','proof','index','targets','sampled','sessions','expired','replaced','replay'])
def test_exact_one_time_confirmation(manual, i, field):
    lab = manual
    req = lab.preview(i)
    if field == 'replay':
        lab.preview(i)
    elif field == 'replaced':
        lab.rows[i][0]['ID'] += 1
        lab.tick()
    elif field == 'expired':
        req['sampled'] -= 61
    else:
        req[field] = dict(interrupt=False, proof='0'*64, index=(req['index'] + 1) % 4, targets='1'*64,
                          sampled=req['sampled'] + 1, sessions=2)[field]
    lab.operation('now', status=400, **req)
    lab.tick()
    assert not lab.h._activation_file().exists()
    assert not any(s.launches or s.restarts for s in lab.services)


@pytest.mark.parametrize('i', [0, 3])
def test_user_change_after_approval_never_restarts(manual, i):
    lab = manual
    req = lab.preview(i)
    lab.operation('now', **req)
    lab.rows[i][0]['ID'] += 1
    if not i:
        assert lab.h.run_local_activation(lab.services[0].launches[0][-1]) == 'waiting'
    lab.tick()
    assert not any(s.restarts for s in lab.services)
    if i:
        assert not lab.services[i].launches


def test_reject_legacy_agent_manual_but_keep_idle(manual):
    lab = manual
    lab.nodes[0].agent.NODE_VERSION.write_text('1.8.99')
    lab.tick()
    lab.preview(1, status=400)
    assert lab.operation()['activation']['eligible']


def test_cancel_before_heartbeat_removes_manual_without_other_jobs(manual):
    lab = manual
    req = lab.preview(2)
    result = lab.operation('now', **req)['activation']
    lab.operation('unschedule', targets=result['targets'])
    lab.operation('now', status=400, **req)
    lab.tick()
    assert not any(s.restarts or s.launches for s in lab.services)


def test_previous_agent_can_receive_one_confirmed_order_and_report_partial_progress(manual):
    lab = manual
    node = lab.nodes[0]
    node.agent.NODE_VERSION.write_text('1.8.100')
    lab.rows[1] = []
    lab.tick()
    assert lab.operation()['activation']['eligible']
    request = lab.preview(1)
    assert not request['interrupt']
    lab.operation('now', **request)
    lab.tick()
    assert len(node.service.launches) == 1
    node.agent.activate_idle_device()
    lab.tick()
    lab.tick()
    current = lab.operation()
    assert current['ready'] and current['activation']['ready'] == 1
    assert not current['until'] and not current['activation']['scheduled']
    assert [s.restarts for s in lab.services] == [0, 1, 0, 0]


@pytest.mark.parametrize('which', ['config', 'inventory', 'transition'])
def test_local_review_returns_only_safe_failure_code(manual, which):
    h = manual.h
    if which == 'config':
        h.CONFIG.write_text('ca-cert = /private/other.pem\n' + h.CONFIG.read_text())
    elif which == 'inventory':
        manual.rows[0].append({'ID': 338, 'State': 'unknown', 'Username': 'not-for-export'})
    else:
        h._local_transition_blocked = lambda: True
    targets = manual.operation()['activation']['targets']
    reply = manual.operation('preview', status=400, index=0, targets=targets)
    code = 'device_local_' + which
    assert reply == dict(code=code, error=code)
    assert not h._activation_file().exists() and not any(s.launches for s in manual.services)


@pytest.mark.parametrize('changed', [False, 'advance', 'closed'])
def test_local_hub_pending_connections_and_legacy_settings(manual, tmp_path, monkeypatch, changed):
    from pathlib import Path
    from test_device_gateway98 import load, _STOCK_HUB, _STOCK_DOMAINS
    h = manual.h
    text = load('tunnel-hub').vhost_config(_STOCK_HUB, _STOCK_DOMAINS)
    h.CONFIG.write_text('tcp-port = 443\nudp-port = 443\n' + text)
    original = h.CONFIG.read_bytes()
    proc = tmp_path / 'proc'
    task = proc / '923'
    task.mkdir(parents=True)
    (task / 'cgroup').write_text('0::/system.slice/ocserv.service\n')
    (task / 'stat').write_text('923 (worker) S ' + '1 ' * 18 + '665400')
    manual.rows[0].append({'ID': 923, 'State': 'pre-auth'})
    read = Path.read_bytes

    def redirect(path):
        if path.parent == Path('/proc/923'):
            return read(task / path.name)
        return read(path)

    monkeypatch.setattr(Path, 'read_bytes', redirect)
    before = protected_files(manual)
    req = manual.preview(0)
    assert req['sessions'] == 2 and req['interrupt'] and h.CONFIG.read_bytes() == original
    manual.operation('now', **req)
    unit, = manual.services[0].launches
    if changed == 'closed':
        (task / 'stat').unlink()
    elif changed:
        manual.rows[0][-1]['State'] = 'auth'
    assert h.run_local_activation(unit[-1]) == ('waiting' if changed else 'ready')
    assert [s.restarts for s in manual.services] == [int(not changed), 0, 0, 0]
    assert protected_files(manual) == before
    if changed:
        assert h.CONFIG.read_bytes() == original
    else:
        assert h.CONFIG.read_text().count('enable-auth = "certificate"') == 8
