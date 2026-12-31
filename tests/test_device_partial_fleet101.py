"""One real enrollment across four synthetic gateways, including late arrivals."""
import base64
import re
import subprocess

import pytest
from cryptography.hazmat.primitives.serialization import Encoding, pkcs12
from cryptography.x509.oid import NameOID

from test_device_idle_fleet99 import (BASE, PASSWORD, SETUP, VERSION, gateways, profile,
                                     protected_files, session)
from test_session_admission import fleet, gated, installed


def start_plan(lab):
    for service in lab.services:
        service.busy = True
    state = lab.operation()
    assert not state['ready'] and state['activation']['ready'] == 0
    lab.operation('allow', status=400)
    approved = lab.operation('schedule', targets=state['activation']['targets'])['activation']
    lab.tick()
    assert not any(s.launches for s in lab.services)
    return approved


def bring_online(lab, index):
    service = lab.services[index]
    service.busy = False
    lab.tick()
    assert len(service.launches) == 1
    if index:
        lab.nodes[index - 1].agent.activate_idle_device()
    else:
        assert lab.h.run_local_activation(service.launches[0][-1]) == 'ready'
    lab.tick()
    lab.tick()  # Apply the issuer set, then acknowledge the updated snapshot.


def registration(lab):
    assert lab.operation('allow')['until']
    path = '/setup/' + SETUP
    page = lab.client.get(path + '?client=cisco', base_url=BASE)
    assert page.status_code == 200 and 'id="device-form"' in page.text
    csrf = re.search(r"'X-CSRF-Token':\"([0-9a-f]{64})\"", page.text)[1]

    def submit():
        return lab.client.post(path, base_url=BASE, headers={'Origin': BASE, 'X-CSRF-Token': csrf},
                               json=dict(username='alice', password=PASSWORD, label='Lab phone'))

    return submit


@pytest.mark.parametrize('order', [(1, 0, 3, 2), (0, 2, 1, 3)], ids=['mixed-node-first', 'main-first'])
def test_one_enrollment_survives_each_idle_transition(gateways, order):
    lab = gateways
    if order[0] == 1:
        # Simulate the rolling update. Both the first and a late gateway
        # report the previous release, which uses the same trust protocol.
        for node in (lab.nodes[0], lab.nodes[2]):
            node.agent.NODE_VERSION.write_text('1.8.100')
        lab.tick()
    files = protected_files(lab)
    hosts = profile(lab.client, 0)
    assert len(hosts) == 4
    plan = start_plan(lab)
    bring_online(lab, order[0])
    state = lab.operation()
    assert state['ready'] and state['activation']['ready'] == 1
    assert not state['devices'] and not state['until']
    pending = lab.h._activation_read()
    assert len(pending['pending']) == 3
    submit = registration(lab)
    result = submit()
    assert result.status_code == 200 and submit().status_code == 403
    key, cert, issuers = pkcs12.load_key_and_certificates(
        base64.b64decode(result.json['pkcs12']), result.json['export_password'].encode())
    assert key and len(issuers) == 1
    group = cert.subject.get_attributes_for_oid(NameOID.ORGANIZATIONAL_UNIT_NAME)[0].value
    item, = lab.operation()['devices']
    assert group == 'ac98-' + item['id']
    lab.operation('allow', status=400)  # The single device slot is occupied.
    assert lab.h._activation_read() == pending
    lab.tick()
    hooks = [lab.local, *(n.traffic for n in lab.nodes)]
    configs = [lab.h.CONFIG, *(n.agent.OCSERV for n in lab.nodes)]
    anchors = [p.parent / 'userrtm-devices' / 'device-ca.pem' for p in configs]
    # The profile imported here already includes every assigned gateway.
    assert profile(lab.client, 4) == hosts
    for count, current in enumerate(order, 1):
        if order[0] == 1 and count == 2:
            lab.nodes[0].agent.NODE_VERSION.write_text(VERSION)
            lab.tick()
            assert lab.h._activation_read() == pending
        if count > 1:
            bring_online(lab, current)
        state = lab.operation()
        assert state['ready'] and state['devices'] == [item] and not state['until']
        progress = state['activation']
        assert progress['ready'] == count and progress['scheduled'] is (count < 4)
        if count < 4:
            assert progress['until'] == plan['until'] and progress['targets'] == plan['targets']
        for i, hook in enumerate(hooks):
            worker = 100 * count + i
            enabled = i in order[:count]
            assert lab.services[i].restarts == len(lab.services[i].launches) == int(enabled)
            assert anchors[i].exists() is enabled
            if enabled:
                assert anchors[i].read_bytes() == issuers[0].public_bytes(Encoding.PEM)
                subprocess.run(['openssl', 'verify', '-purpose', 'sslclient', '-CAfile', str(anchors[i])],
                               input=cert.public_bytes(Encoding.PEM), check=True, capture_output=True)
            assert session(hook, worker, group) is enabled
            if not enabled:
                assert session(hook, worker)  # Password admission remains available.
            assert session(hook, worker, event='disconnect')
        assert protected_files(lab) == files
    assert not lab.h._activation_file().exists()
    assert not lab.operation('revoke', device_id=item['id'])['devices']
    for i, hook in enumerate(hooks):
        assert not session(hook, 600 + i, group)
    lab.tick()
    assert all(issuers[0].public_bytes(Encoding.PEM) not in path.read_bytes() for path in anchors)
    assert [s.restarts for s in lab.services] == [1, 1, 1, 1]
    assert protected_files(lab) == files


def test_last_ready_node_lost_between_allow_and_issue(gateways):
    lab = gateways
    start_plan(lab)
    bring_online(lab, 1)
    submit = registration(lab)
    agent = lab.nodes[0].agent
    healthy = agent.local_health
    agent.local_health = lambda config: dict(healthy(config), vpn_ready=False)
    agent.synchronize()
    assert not lab.operation()['ready']
    assert submit().status_code == 403
    assert not lab.operation()['devices']
    agent.local_health = healthy
    agent.synchronize()
    assert lab.operation()['ready']
    assert submit().status_code == 200
    assert [s.restarts for s in lab.services] == [0, 1, 0, 0]


def test_revoking_during_rollout_keeps_later_servers_password_only_for_this_phone(gateways):
    lab = gateways
    plan = start_plan(lab)
    bring_online(lab, 1)
    submit = registration(lab)
    assert submit().status_code == 200
    lab.tick()
    item, = lab.operation()['devices']
    group = 'ac98-' + item['id']
    assert session(lab.nodes[0].traffic, 701, group)
    assert session(lab.nodes[0].traffic, 701, event='disconnect')
    lab.operation('revoke', device_id=item['id'])
    assert lab.operation()['activation']['until'] == plan['until']
    for i in (0, 2, 3):
        bring_online(lab, i)
    state = lab.operation()
    assert state['activation']['ready'] == 4 and not state['devices'] and not state['until']
    for i, hook in enumerate([lab.local, *(n.traffic for n in lab.nodes)]):
        assert not session(hook, 710 + i, group)
        assert session(hook, 720 + i) and session(hook, 720 + i, event='disconnect')
    for node in lab.nodes:
        assert group not in node.agent.read_json(node.agent.SNAPSHOT, {}).get('device_groups', [])
