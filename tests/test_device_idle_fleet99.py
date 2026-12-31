"""One real panel API, four isolated VPN gateways and simulated service commands."""
import base64
import json
import os
from pathlib import Path
import re
import subprocess
import time
from types import SimpleNamespace
import xml.etree.ElementTree as ET

import pytest
from cryptography.hazmat.primitives.serialization import pkcs12
from cryptography.x509.oid import NameOID

from test_device_gateway98 import CONFIG as NODE_CONFIG
from test_device_idle_local99 import AUTH, CONFIG as LOCAL_CONFIG, RESTART
from test_diagnostics37 import BASE, HEADERS, login
from test_node_isolation import load_module, panel
from test_session_admission import fleet, gated, installed

PROFILE = 'P' * 43
SETUP = 'S' * 43
PASSWORD = 'synthetic-initial-credential'
VERSION = (Path(__file__).parents[1] / 'VERSION').read_text().strip()


class Service:
    """Track actual dispatch, preflight and restart calls made by each gateway."""
    def __init__(self):
        self.busy = False
        self.launches = []
        self.restarts = 0

    def command(self, *args, **kwargs):
        if args[0] == 'systemd-run':
            assert not self.busy
            self.launches.append(args)
        elif args == RESTART:
            assert not self.busy
            self.restarts += 1
        else:
            assert args[0] in ('ocserv', 'occtl', 'systemctl')
        users = [{'Username': 'bob', 'ID': 31, 'State': 'connected'}] if self.busy else []
        return SimpleNamespace(stdout=json.dumps(users), returncode=0)


def third_node(h, sample, tmp_path):
    """Add an independent agent to the two-node fixture, sharing only its API transport."""
    host = 'north.example.test'
    reg = panel(h, 'add_node', name='north', host=host, port=443)
    agent = load_module('third_agent', 'scripts/node-agent.py')
    agent.RUNTIME = tmp_path / 'north' / 'run'
    agent.CONFIG = agent.RUNTIME.parent / 'node.json'
    agent.OCSERV = agent.RUNTIME.parent / 'ocserv.conf'
    agent.PASSWD = agent.RUNTIME / 'ocpasswd'
    agent.LIMITS = agent.RUNTIME / 'limits'
    agent.SNAPSHOT = agent.RUNTIME / 'snapshot.json'
    agent.REVOCATIONS = agent.RUNTIME / 'revocations.json'
    agent.TRAFFIC = sample.agent.TRAFFIC
    agent.prepare_runtime()
    agent.write_json(agent.CONFIG, dict(key=reg['key'], host=host, port=443))
    traffic = load_module('third_hook', 'helper/panel-traffic')
    traffic.DB = agent.CONFIG.parent / 'traffic.db'
    traffic.NODE_CONFIG = agent.CONFIG
    traffic.GRANTS = agent.RUNTIME / 'grants'
    traffic.runpy = SimpleNamespace(run_path=lambda _: vars(agent))
    traffic.recording_enabled = lambda: True
    traffic.memory_report = traffic.cpu_report = lambda: {}
    traffic.live_sessions = lambda: []
    agent.collect_node_report = lambda: traffic.node_report(include_users=True)
    agent.collect_connectivity = lambda: {}
    agent.has_admission_hooks = lambda: True
    agent.fetch = sample.agent.fetch
    agent.local_health = sample.agent.local_health
    return SimpleNamespace(agent=agent, traffic=traffic, **reg)


@pytest.fixture
def gateways(gated, tmp_path):
    h, local, nodes, web = gated
    h.os.geteuid = os.geteuid
    nodes.append(third_node(h, nodes[0], tmp_path))
    hub = Service()
    h.CONFIG.write_text('tcp-port = 443\nudp-port = 443\ndns = 1.1.1.1\n' + LOCAL_CONFIG)
    h.NETWORK.write_text(json.dumps(dict(primary_host='vpn.example.test', subscription_base_url=BASE)))
    h.VPN_DOMAIN.write_text('vpn.example.test')
    h.tunnel_hook_ready = lambda: True
    h.device_gateway_command = hub.command
    h.run = lambda args, **kw: hub.command(*args, **kw)
    h.read_tunnel_sessions = lambda **kw: []
    h.last_activity_for = lambda *args: None
    digest = subprocess.check_output(['openssl', 'passwd', '-6', '-stdin'], input=PASSWORD.encode()).decode().strip()
    h.PASSWD.write_text('alice:*:' + digest + '\nbob:*:$6$example$accountTwo\n')
    meta = h.load_meta()
    meta['users']['alice'].update(profile_token=PROFILE, setup_token=SETUP,
                                  nodes=['local', *(n.id for n in nodes)], note='untouched')
    h.save_meta(meta)
    for n in nodes:
        a = n.agent
        n.service = Service()
        a.command = n.service.command
        a.write_json(a.CONFIG, dict(a.read_json(a.CONFIG, {}), panel=BASE))
        a.OCSERV.write_text(NODE_CONFIG)
        a.ENGINE_LOCK = a.CONFIG.parent / 'install.lock'
        a.NODE_VERSION = a.CONFIG.parent / 'VERSION'
        a.NODE_VERSION.write_text(VERSION)
        a.report_update = lambda agent=a: dict(version=agent.NODE_VERSION.read_text(), update_status={})
        a.repair_transport = lambda **kw: None
        a.synchronize()
        a.synchronize()
    admin = login(web)

    def operation(action='list', status=200, **extra):
        response = admin.post('/api/users/alice/device-login', base_url=BASE, headers=HEADERS,
                              json=dict(action=action, expected_profile=PROFILE, **extra))
        assert response.status_code == status, response.text
        return response.get_json()

    def tick():
        h.service_local_activation()
        for n in nodes:
            n.agent.synchronize()

    services = [hub, *(n.service for n in nodes)]
    return SimpleNamespace(h=h, local=local, nodes=nodes, client=web.app.test_client(),
                           services=services, operation=operation, tick=tick)


def protected_files(lab):
    h = lab.h
    paths = [h.PASSWD, h.META, h.NETWORK, h.VPN_DOMAIN, h.USER_CONFIG_DIR / 'alice']
    for n in lab.nodes:
        paths.extend([n.agent.CONFIG, n.agent.PASSWD, n.agent.LIMITS / 'alice', n.agent.LIMITS / 'bob'])
    return {path: path.read_bytes() if path.exists() else None for path in paths}


def session(hook, worker, group='', event='connect'):
    return hook.admit_session(dict(USERNAME='alice', ID=str(worker), GROUPNAME=group, REASON=event))


def profile(client, expected):
    response = client.get('/customer-profile/' + PROFILE + '.xml', base_url=BASE)
    assert response.status_code == 200
    xml = ET.fromstring(response.data)
    assert [x.text for x in xml.findall('.//{*}CertificatePolicy')] == ['Auto'] * expected
    return {x.text for x in xml.findall('.//{*}HostAddress')}


def test_mixed_fleet_idle_rollout_enroll_revoke_and_preserve_passwords(gateways):
    lab = gateways
    h, operation, client = lab.h, lab.operation, lab.client
    before = protected_files(lab)
    old_config = h.CONFIG.read_text()
    hosts = {'vpn.example.test', 'east.example.test', 'west.example.test', 'north.example.test'}
    assert profile(client, 0) == hosts
    services = lab.services
    lab.tick()
    assert all(not service.launches for service in services)
    for service in services:
        service.busy = True
    plan = operation()['activation']
    assert plan['eligible'] and not plan['scheduled']
    assert set(plan['names']) == {'Ana VPN', 'east · east.example.test',
                                  'west · west.example.test', 'north · north.example.test'}
    started = int(time.time())
    approved = operation('schedule', targets=plan['targets'])
    assert approved['activation']['scheduled'] and not approved['until']
    assert started + 86400 <= approved['activation']['until'] <= int(time.time()) + 86400
    lab.tick()
    assert all(not service.launches for service in services)
    done = set()
    for i in (2, 0, 3, 1):
        assert operation()['ready'] is bool(done)
        if not done:
            operation('allow', status=400)
        service = services[i]
        service.busy = False
        lab.tick()
        assert len(service.launches) == 1 and not service.restarts
        if i:
            lab.nodes[i - 1].agent.activate_idle_device()
        else:
            assert h.run_local_activation(service.launches[0][-1]) == 'ready'
        done.add(i)
        lab.tick()
        lab.tick()  # Each agent reports readiness after syncing its trust store.
        status = operation()
        assert status['activation']['ready'] == len(done)
        assert not status['devices'] and not status['until']
        assert protected_files(lab) == before
        for index, other in enumerate(services):
            assert len(other.launches) == other.restarts == int(index in done)
    assert status['ready'] and not status['activation']['scheduled']
    assert not h._activation_file().exists()
    assert profile(client, 0) == hosts
    assert h.CONFIG.read_text().count(AUTH) == old_config.count(AUTH)
    strip = h.device_gateway_module()['prepare_config']
    assert strip(h.CONFIG.read_text(), h.CONFIG.parent / 'userrtm-devices', enabled=False) == old_config
    for n in lab.nodes:
        config = n.agent.OCSERV
        assert strip(config.read_text(), config.parent / 'userrtm-devices', enabled=False) == NODE_CONFIG

    # Ready servers never open a registration window without a second admin action.
    path = '/setup/' + SETUP
    assert 'id="device-form"' not in client.get(path + '?client=cisco', base_url=BASE).text
    now = int(time.time())
    assert now + 600 <= operation('allow')['until'] <= int(time.time()) + 600
    page = client.get(path + '?client=cisco', base_url=BASE)
    csrf = re.search(r"'X-CSRF-Token':\"([0-9a-f]{64})\"", page.text)[1]

    def enroll(password):
        return client.post(path, base_url=BASE, headers={'Origin': BASE, 'X-CSRF-Token': csrf},
                           json=dict(username='alice', password=password, label='Lab phone'))

    assert enroll('wrong').status_code == 403
    bundle = enroll(PASSWORD)
    assert bundle.status_code == 200 and enroll(PASSWORD).status_code == 403
    data = base64.b64decode(bundle.json['pkcs12'])
    key, cert, _ = pkcs12.load_key_and_certificates(data, bundle.json['export_password'].encode())
    assert key and cert.subject.get_attributes_for_oid(NameOID.COMMON_NAME)[0].value == 'alice'
    status = operation()
    assert not status['until']
    item, = status['devices']
    group = 'ac98-' + item['id']
    lab.tick()
    assert profile(client, 4) == hosts
    hooks = [lab.local, *(n.traffic for n in lab.nodes)]
    for i, hook in enumerate(hooks):
        assert session(hook, 100 + i, group)
        assert not session(hooks[(i + 1) % 4], 200 + i, group)
        assert session(hook, 100 + i, event='disconnect')
    assert not operation('revoke', device_id=item['id'])['devices']
    assert h.verify_web_auth('alice', PASSWORD.encode())
    assert not h.verify_web_auth('alice', b'wrong')
    for n in lab.nodes:
        entry, = [line for line in n.agent.PASSWD.read_text().splitlines() if line.startswith('alice:')]
        assert h.verify_vpn_password(PASSWORD.encode(), entry.rsplit(':', 1)[-1])
    for i, hook in enumerate(hooks):
        assert not session(hook, 300 + i, group)  # Even before issuer synchronization.
        assert session(hook, 400 + i)
        assert session(hook, 400 + i, event='disconnect')
    lab.tick()
    assert protected_files(lab) == before
    assert all(service.restarts == 1 for service in services)


@pytest.mark.parametrize('blocker', ['previous-agent', 'maintenance'])
def test_unavailable_agent_blocks_approval_and_never_receives_an_order(gateways, blocker):
    lab = gateways
    h, node = lab.h, lab.nodes[0]
    before = protected_files(lab)

    def set_blocked(blocked):
        if blocker == 'previous-agent':
            node.agent.NODE_VERSION.write_text('1.8.98' if blocked else VERSION)
        else:
            registry = h.load_nodes()
            registry['nodes'][node.id]['maintenance'] = blocked
            h.save_nodes(registry)
        node.agent.synchronize()

    responses = []
    send = node.agent.fetch

    def trace(*args, **kw):
        reply = send(*args, **kw)
        if kw.get('action', 'sync') == 'sync':
            responses.append(reply)
        return reply

    node.agent.fetch = trace
    set_blocked(True)
    plan = lab.operation()['activation']
    assert not plan['eligible']
    assert ('upgrade' if blocker == 'previous-agent' else 'unavailable') in plan['states']
    lab.operation('schedule', targets=plan['targets'], status=400)
    assert not h._activation_file().exists()
    set_blocked(False)
    plan = lab.operation()['activation']
    assert plan['eligible']
    lab.operation('schedule', targets=plan['targets'])
    set_blocked(True)
    assert all('device_activation' not in response for response in responses)
    assert not node.service.launches and not node.service.restarts
    assert protected_files(lab) == before


def test_new_assignment_needs_new_confirmation_and_honors_cancel(gateways):
    lab = gateways
    h = lab.h
    meta = h.load_meta()
    row = meta['users']['alice']
    added = row['nodes'].pop()
    assert added == lab.nodes[-1].id
    h.save_meta(meta)
    lab.tick()
    lab.tick()
    initial = lab.operation()['activation']
    assert len(initial['names']) == 3
    approved = lab.operation('schedule', targets=initial['targets'])['activation']
    row['nodes'].append(added)  # Simulated external admin change to this test account only.
    h.save_meta(meta)
    before = h.META.read_bytes()
    # Agent reaches the panel before the main expiry sweep.
    lab.nodes[0].agent.synchronize()
    lab.tick()
    lab.tick()
    assert not h._activation_file().exists()
    current = lab.operation()['activation']
    assert not current['scheduled'] and current['eligible'] and len(current['names']) == 4
    lab.operation('schedule', targets=initial['targets'], status=400)
    replacement = lab.operation('schedule', targets=current['targets'])['activation']
    lab.operation('unschedule', targets=approved['targets'], status=400)
    assert lab.operation()['activation']['scheduled']
    lab.operation('unschedule', targets=replacement['targets'])
    lab.tick()
    assert all(not service.launches and not service.restarts for service in lab.services)
    assert h.META.read_bytes() == before and not lab.operation()['until']


def test_single_failed_node_is_not_restarted_by_heartbeats(gateways):
    lab = gateways
    h = lab.h
    before = protected_files(lab)
    node = lab.nodes[0]
    for service in lab.services:
        service.busy = service is not node.service
    lab.operation('schedule', targets=lab.operation()['activation']['targets'])
    lab.tick()
    assert len(node.service.launches) == 1

    def fail_once(*args, **kw):
        result = node.service.command(*args, **kw)
        if args == RESTART and node.service.restarts == 1:
            raise subprocess.CalledProcessError(1, args)
        return result

    node.agent.command = fail_once
    with pytest.raises(subprocess.CalledProcessError):
        node.agent.activate_idle_device()
    for _ in range(3):
        lab.tick()
    state = lab.operation()
    assert not state['ready'] and not state['until'] and state['activation']['failed']
    assert state['activation']['states'].count('failed') == 1
    assert len(node.service.launches) == 1 and node.service.restarts == 2  # Includes rollback.
    assert node.agent.OCSERV.read_text() == NODE_CONFIG
    assert session(node.traffic, 501) and session(node.traffic, 501, event='disconnect')
    lab.operation('unschedule', targets=state['activation']['targets'])
    assert not h._activation_file().exists()
    assert protected_files(lab) == before


def test_existing_device_follows_new_explicit_server_only_after_activation(gateways):
    lab = gateways
    first, added, excluded = lab.nodes
    h = lab.h
    meta = h.load_meta()
    row = meta['users']['alice']
    row['nodes'] = [first.id]
    h.save_meta(meta)
    lab.tick()
    lab.tick()

    def activate(node):
        plan = lab.operation()['activation']
        assert plan['eligible']
        lab.operation('schedule', targets=plan['targets'])
        lab.tick()
        assert len(node.service.launches) == 1
        node.agent.activate_idle_device()
        lab.tick()
        lab.tick()
        assert lab.operation()['ready']

    activate(first)
    lab.operation('allow')
    item = h.locked_action(dict(op='device_issue', token=SETUP, username='alice', password=PASSWORD,
                                label='Lab phone', export_password='synthetic-export-password'))
    lab.tick()
    group = 'ac98-' + item['id']
    assert session(first.traffic, 601, group) and session(first.traffic, 601, event='disconnect')
    assert not session(added.traffic, 602, group)
    assert profile(lab.client, 1) == {'east.example.test'}

    row['nodes'].append(added.id)  # Independent synthetic assignment, no automatic consent.
    h.save_meta(meta)
    lab.tick()
    lab.tick()
    before = h.META.read_bytes()
    assert not added.service.launches and not session(added.traffic, 603, group)
    partial = lab.operation()
    assert partial['ready'] and partial['activation']['ready'] == 1
    assert not partial['until'] and len(partial['devices']) == 1
    activate(added)
    assert profile(lab.client, 2) == {'east.example.test', 'west.example.test'}
    assert session(added.traffic, 604, group) and session(added.traffic, 604, event='disconnect')
    assert not session(excluded.traffic, 605, group) and not session(lab.local, 606, group)
    assert [s.restarts for s in lab.services] == [0, 1, 1, 0]
    assert not lab.operation()['until'] and len(lab.operation()['devices']) == 1
    assert h.META.read_bytes() == before


@pytest.mark.parametrize('fault', ['vpn', 'certificate', 'admission', 'unacknowledged'])
def test_ready_gateway_must_still_be_healthy_when_granting_enrollment(gateways, fault):
    lab = gateways
    h, node = lab.h, lab.nodes[0]
    meta = h.load_meta()
    meta['users']['alice']['nodes'] = [node.id]
    h.save_meta(meta)
    lab.tick()
    lab.tick()
    lab.operation('schedule', targets=lab.operation()['activation']['targets'])
    lab.tick()
    agent = node.agent
    agent.activate_idle_device()
    lab.tick()
    lab.tick()
    assert lab.operation()['ready']
    before = protected_files(lab)
    healthy = agent.local_health
    if fault == 'vpn':
        agent.local_health = lambda config: dict(healthy(config), vpn_ready=False)
    elif fault == 'certificate':
        agent.local_health = lambda config: dict(healthy(config), certificate_expires=int(time.time()) - 1)
    elif fault == 'admission':
        agent.has_admission_hooks = lambda: False
    else:
        snapshot = agent.read_json(agent.SNAPSHOT, {})
        agent.write_json(agent.SNAPSHOT, dict(snapshot, revision='f' * 64))
    agent.synchronize()
    state = lab.operation()
    assert not state['ready'] and not state['activation']['ready']
    lab.operation('allow', status=400)
    assert not lab.operation()['until']
    agent.local_health = healthy
    agent.has_admission_hooks = lambda: True
    agent.synchronize()
    agent.synchronize()
    assert lab.operation()['ready'] and not lab.operation()['until']
    assert protected_files(lab) == before
    assert [s.restarts for s in lab.services] == [0, 1, 0, 0]


def test_new_assignment_to_already_active_node_waits_for_current_account_revision(gateways):
    lab = gateways
    first, added, _ = lab.nodes
    h = lab.h
    meta = h.load_meta()
    row = meta['users']['alice']
    row['nodes'] = [first.id]
    h.save_meta(meta)
    lab.tick()
    lab.tick()
    # Both servers are already enabled, but only one has this account.
    for node in (first, added):
        node.agent.synchronize(enable_devices=True)
        node.agent.synchronize()
    assert lab.operation()['ready']
    assert 'alice:' not in added.agent.PASSWD.read_text()
    row['nodes'].append(added.id)
    h.save_meta(meta)
    before = h.META.read_bytes()
    for _ in range(2):
        # Before the first heartbeat the panel still has the old ack. The
        # first heartbeat sends new credentials; the second acknowledges them.
        state = lab.operation()
        assert state['ready'] and state['activation']['ready'] == 1
        assert state['activation']['states'].count('unavailable') == 1
        assert not state['until']
        added.agent.synchronize()
    assert 'alice:' in added.agent.PASSWD.read_text()
    assert lab.operation()['activation']['ready'] == 2
    assert lab.operation()['ready'] and not lab.operation()['until']
    assert h.META.read_bytes() == before and not h._activation_file().exists()


def test_local_hook_loss_after_success_blocks_device_enrollment_only(gateways):
    lab = gateways
    h = lab.h
    meta = h.load_meta()
    meta['users']['alice']['nodes'] = ['local']
    h.save_meta(meta)
    lab.tick()
    lab.tick()
    before = protected_files(lab)
    lab.operation('schedule', targets=lab.operation()['activation']['targets'])
    lab.tick()
    assert h.run_local_activation(lab.services[0].launches[0][-1]) == 'ready'
    lab.tick()
    assert lab.operation()['ready']
    h.tunnel_hook_ready = lambda: False
    assert not lab.operation()['ready']
    lab.operation('allow', status=400)
    assert h.verify_web_auth('alice', PASSWORD.encode())
    h.tunnel_hook_ready = lambda: True
    assert lab.operation()['ready'] and not lab.operation()['until']
    assert [s.restarts for s in lab.services] == [1, 0, 0, 0]
    assert protected_files(lab) == before


@pytest.mark.parametrize('block', ['move', 'conversion', 'unassigned'])
def test_partial_readiness_does_not_override_account_boundaries(gateways, block):
    lab = gateways
    h = lab.h
    lab.nodes[0].agent.synchronize(enable_devices=True)
    lab.tick()
    assert lab.operation()['ready'] and lab.operation()['activation']['ready'] == 1
    if block == 'conversion':
        registry = h.load_nodes()
        registry['conversion'] = {'id': 'in-progress'}
        h.load_nodes = lambda: registry
    else:
        meta = h.load_meta()
        row = meta['users']['alice']
        if block == 'move':
            row['pending_move'] = {'id': 'in-progress'}
        else:
            row['nodes'].remove(lab.nodes[0].id)
        h.save_meta(meta)
    before = protected_files(lab)
    state = lab.operation()
    assert not state['ready'] and not state['until']
    assert state['activation']['ready'] == (0 if block == 'unassigned' else 1)
    lab.operation('allow', status=400)
    assert not lab.operation()['devices'] and protected_files(lab) == before
