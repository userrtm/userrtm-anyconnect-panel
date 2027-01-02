"""Offline agent telemetry, endpoint changes and atomic software handoff."""
import json
import os
from pathlib import Path
import shutil
import time

import pytest

import update_panel as updater
from test_diagnostics37 import BASE, HEADERS, login, web
from test_profile_balance77 import nodes, routes, installed, fetch, NOW, WEST
from test_node_settings86 import current, view, fleet, panel, setup, fingerprint, IP


CHECKS = dict(listener_probe=True, tcp=True, udp=True, session_limit=253,
              pool_checked=True, pool_slots=253, pool_id='a'*16, client_limit=1024)
TARGET = '1.8.107'


@pytest.mark.parametrize('action', ['replace', 'address'])
@pytest.mark.parametrize('deadline', [NOW - 1, NOW, NOW + 1])
def test_expiration_restores_only_valid_measurements_without_applying(nodes, action, deadline):
    h = nodes
    reg = h.load_nodes()
    west = reg['nodes'][WEST]
    change = dict(id='b'*24, action=action, host=west['host'], ip=IP, expires_at=deadline)
    west.update(change=change, checks=CHECKS)
    h.observe_node_capacity81(west, NOW, 253, 5)
    h.save_nodes(reg)
    before = h.NODES.read_bytes(), h.META.read_bytes()
    if deadline <= NOW:
        assert h.node_setup_view(west, NOW)['status'] == 'expired'
        assert h.node_capacity81(west, NOW)['free'] == 248
        assert fetch(h)['tunnel_domain'] == 'west.example.test:8443'
    else:
        assert h.node_capacity81(west, NOW) is None
        assert fetch(h)['tunnel_domain'] == 'east.example.test'
    assert before == (h.NODES.read_bytes(), h.META.read_bytes())
    for bad in (dict(usage_pending=True), dict(maintenance=True), dict(ip=IP),
                dict(checks=dict(CHECKS, udp=False)), dict(checks=dict(CHECKS, pool_id='f'*16)),
                dict(last_seen=NOW-1), dict(last_seen=NOW+1), dict(change={'action': action})):
        assert h.node_capacity81(dict(west, **bad), NOW) is None
    assert h.node_capacity81(west, NOW+66) is None
    west['profile_load']['at'] = NOW-66
    h.save_nodes(reg)
    assert fetch(h)['tunnel_domain'] == 'east.example.test'


def test_ip_change_keeps_traffic_and_grants_but_waits_for_new_sample(fleet, monkeypatch):
    h, (node, _) = fleet
    state = current(h, node, '9.9.9.9')
    before = h.META.read_bytes()
    change = setup(h, node, 'address', scope='ip', ip=IP, host='east.example.test',
                   node_revision=view(h, node)['node_revision'])['change']
    state.update(checks=CHECKS, telemetry={'sessions': 0})
    panel(h, 'sync_node', key=node.key, **state)
    reg = h.load_nodes()
    reg['profile_balance'] = True
    row = reg['nodes'][node.id]
    row['profile_load'] = dict(at=int(time.time()), revision=row['revision'], sessions=0)
    assert row['slot_samples']
    row.update(path_down=True, path_since=1, at_client_limit=True)
    h.save_nodes(reg)
    fingerprint(h, monkeypatch)
    monkeypatch.setattr(h, 'gateway_ip_matches', lambda host, ip: ip == IP)
    assert setup(h, node, 'apply', change_id=change['id'])['applied']
    target = h.load_nodes()['nodes'][node.id]
    assert target['ip'] == IP and target['token_digest'] == row['token_digest']
    assert {'slot_samples', 'profile_load', 'path_down', 'path_since', 'at_client_limit'}.isdisjoint(target)
    assert h.personal_node_state(target, int(time.time())) is None
    report = dict(usage_ticket=row['usage_ticket'], available=True, sample_time=42,
                  sampled_at=int(time.time()), session_control=True, users={'alice': dict(sessions=1)})
    assert panel(h, 'node_usage', key=node.key, usage=report)['received']
    assert 'profile_load' not in h.load_nodes()['nodes'][node.id]
    panel(h, 'sync_node', key=node.key, **state)
    target = h.load_nodes()['nodes'][node.id]
    assert target['slot_samples'] and 'awaiting_endpoint_sync' not in target
    report.update(usage_ticket=target['usage_ticket'], sample_time=43)
    assert panel(h, 'node_usage', key=node.key, usage=report)['received']
    assert h.load_nodes()['nodes'][node.id]['profile_load']['sessions'] == 1
    assert before == h.META.read_bytes()


@pytest.mark.parametrize('previous', ['1.8.95', '1.8.96', '1.8.97', '1.8.102', '1.8.103'])
def test_queue_rechecks_approved_endpoint_and_fresh_heartbeat(nodes, previous):
    h = nodes
    reg = h.load_nodes()
    west = reg['nodes'][WEST]
    west.update(version=previous, last_seen=NOW+1)
    job = dict(op='queue_node_update', id=WEST, version=TARGET, node_revision=h.node_editor_revision(WEST, west))
    h.save_nodes(reg)
    with pytest.raises(ValueError, match='connect'):
        h.locked_action(job)
    west.update(ip=IP, last_seen=NOW)
    h.save_nodes(reg)
    with pytest.raises(ValueError, match='node_setup_stale'):
        h.locked_action(job)
    assert 'update_job' not in h.load_nodes()['nodes'][WEST]
    job['node_revision'] = h.node_editor_revision(WEST, west)
    assert h.locked_action(job)['phase'] == 'queued'


def test_update_api_passes_optional_review_to_helper(web, monkeypatch):
    client = login(web)
    monkeypatch.setattr(web, 'available_release', lambda _: (TARGET, 'a'*40))
    uri = f'/api/nodes/{WEST}/update'
    def post(**extra):
        return client.post(uri, base_url=BASE, headers=HEADERS, json=dict(version=TARGET, **extra))
    assert post(node_revision=False).status_code == 400
    web.helper.assert_not_called()
    for review in ({'node_revision':'a'*64}, {}):
        assert post(**review).status_code == 200
        web.helper.assert_called_with(dict(op='queue_node_update', id=WEST, version=TARGET, **review))


@pytest.mark.parametrize('previous', ['1.8.95', '1.8.96', '1.8.97', '1.8.102', '1.8.103'])
@pytest.mark.parametrize('fault', ['none', 'before', 'after', 'fsync'])
def test_update_handoff_keeps_complete_current_release(tmp_path, monkeypatch, previous, fault):
    u = updater
    source = Path(__file__).resolve().parents[1]
    root = tmp_path / 'node'
    old = root / 'old'
    old.mkdir(parents=True)
    (old / 'VERSION').write_text(previous)
    current_link = root / 'current'
    current_link.symlink_to(old.name)
    job = dict(id='a'*24, version=TARGET)
    (tmp_path / 'update-request.json').write_text(json.dumps(job))
    status = tmp_path / 'update-status.json'
    for name, value in dict(NODE_ROOT=root, NODE_INSTALL_LOCK=tmp_path/'install.lock',
                            NODE_SYNC_LOCK=tmp_path/'run'/'sync.lock', NODE_STATE=tmp_path).items():
        monkeypatch.setattr(u, name, value)
    write = u.replace_file
    monkeypatch.setattr(u, 'replace_file', lambda file, data, mode:
                        write(file, data, mode, (os.getuid(), os.getgid())))
    monkeypatch.setattr(u, 'update_candidate', lambda: (TARGET, 'a'*40))
    def fetch_fixture(version, revision, path, files):
        for name in files:
            (path / name).parent.mkdir(exist_ok=True, parents=True)
            shutil.copyfile(source / name, path / name)
        (path / 'VERSION').write_text(TARGET)
    monkeypatch.setattr(u, 'fetch_release', fetch_fixture)
    replace, flush = os.replace, u.sync_directory
    def rename(src, dst):
        if dst == current_link and fault == 'before':
            raise OSError('rename failed')
        replace(src, dst)
        if dst == current_link and fault == 'after':
            raise SystemExit('interrupt')
    def sync(path):
        if path == root and fault == 'fsync':
            raise OSError('sync failed')
        flush(path)
    with monkeypatch.context() as crash:
        crash.setattr(os, 'replace', rename)
        crash.setattr(u, 'sync_directory', sync)
        if fault == 'none':
            u.update_node_online()
        else:
            with pytest.raises(SystemExit if fault == 'after' else OSError):
                u.update_node_online()
            assert json.loads(status.read_text())['phase'] == ('running' if fault == 'after' else 'failed')
        if fault == 'fsync':
            with pytest.raises(OSError, match='sync failed'):
                u.update_node_online()
            assert json.loads(status.read_text())['phase'] == 'failed'
    assert (old / 'VERSION').read_text() == previous
    assert (current_link / 'VERSION').read_text() == (previous if fault == 'before' else TARGET)
    assert len(list(root.glob('release-*'))) == int(fault != 'before')
    # Explicit retry after an interruption must not replace a completed switch a second time.
    u.update_node_online()
    assert json.loads(status.read_text()) == dict(id=job['id'], phase='installed')
    assert len(list(root.glob('release-*'))) == 1
    for name, installed_name in u.NODE_FILES.items():
        expected = TARGET.encode() if name == 'VERSION' else (source / name).read_bytes()
        assert (current_link / installed_name).read_bytes() == expected


def test_partial_pool_preserves_the_actual_worker_ceiling_across_customer_reports(fleet):
    h, (node, _) = fleet
    state = current(h, node, '9.9.9.9')
    state.update(checks=dict(listener_probe=True, tcp=True, udp=True, client_limit=2, pool_checked=True))
    for total, full in [(2, True), (3, True), (1, False)]:
        state.update(telemetry={'sessions': total})
        panel(h, 'sync_node', key=node.key, **state)
        saved = h.load_nodes()['nodes'][node.id]
        assert bool(saved.get('at_client_limit')) == full
        if full:
            assert h.personal_node_state(dict(saved, telemetry={'sessions': 0}), int(time.time())) is None
