"""Offline-only gateway re-provisioning with synthetic accounts and a mocked service manager."""
from copy import deepcopy
import json
import time

import pytest

from test_device_idle_fleet99 import BASE, NODE_CONFIG, PROFILE, VERSION, Service, gateways, session
from test_device_manual_fleet100 import manual
from test_session_admission import fleet, gated, installed


def issue(lab, *, dynamic=False):
    h = lab.h
    meta = h.load_meta()
    row = meta['users']['alice']
    row['nodes'] = [lab.nodes[0].id]
    name = 'alice'
    if dynamic:
        row.pop('nodes')
        row['node_all'] = True
        name = 'Userrtm'
        meta['users'][name] = meta['users'].pop('alice')
        h.PASSWD.write_text(h.PASSWD.read_text().replace('alice:', name + ':'))
    h.save_meta(meta)
    lab.tick()
    lab.tick()
    entry = h.users_list()[name]
    if dynamic:
        h.device_window(name, row, entry, set_until=0, pilot=True)
    item = h.device_store().issue(name, h.device_generation(row, entry),
                                  'Synthetic phone', 'synthetic-import-only', 1)
    return 'ac98-' + item['id']


def policy(lab, enabled=True):
    h = lab.h
    body = dict(username='Userrtm', expected_profile=PROFILE)
    controls = h.locked_action(dict(body, op='device_list'))['idle_nodes']
    op = 'device_autonodes_on' if enabled else 'device_autonodes_off'
    assert h.locked_action(dict(body, op=op, targets=controls['targets']))['idle_nodes']['enabled'] is enabled


def replace(lab, node, tmp_path, handover="safe"):
    h, key = lab.h, node.id
    now = int(time.time())
    source = h.load_nodes()['nodes'][key]
    ticket = h.node_setup(h.load_nodes(), dict(id=key, action='replace', host=source['host'], ip='8.8.8.8'), now)
    registration = h.exchange_node_code(h.load_nodes(), ticket['code'][3:], now)
    assert registration['staged']
    report = dict(key=registration['key'], version=VERSION, checks={'admission': True},
                  certificate_expires=now+3600, vpn_ready=True, revision=h.EMPTY_NODE_REVISION,
                  setup={'host': source['host'], 'fingerprint': 'a'*64})
    assert h.sync_replacement(h.load_nodes(), report, now)['accounts'] == {}
    registry = h.load_nodes()
    target = h.node_setup_target(key, registry['nodes'][key]['change'], source['port'])
    args = dict(id=key, action='apply', change_id=ticket['change']['id'], _verified_change=target)
    if handover in ('stale', 'offline'):
        stamp = now - h.NODE_HEARTBEAT_MAX_AGE - 5
        previous = registry['nodes'][key]
        previous.update(last_seen=stamp, last_agent_request_at=stamp, certificate_expires=stamp+1)
        usage = h.read_node_usage(key)
        usage.update(sampled_at=stamp, received_at=stamp)
        h.node_usage_path(key).write_text(json.dumps(usage))
        if handover == 'offline':
            previous['telemetry']['sessions'] = 1
            approval = h.offline_replacement_revision(registry, key, now, usage)
            assert approval
            args.update(action='apply_offline', offline_revision=approval)
    h.node_setup(registry, args, now)
    new = h.load_nodes()['nodes'][key]
    assert new['host'] == source['host'] and new['token_digest'] != source['token_digest']
    assert not {'checks','revision','update_job','engine_job','device_auto_sent'}.intersection(new)
    assert not h.authenticated_node({key: new}, node.key)
    assert new.get('usage_pending') and not new.get('usage_scoped')
    fresh_agent(node, tmp_path, registration)
    return new


def fresh_agent(node, tmp_path, registration):
    # Fresh VPS, no CA, account files, jobs or local state carried over.
    a = node.agent
    root = tmp_path / 'replacement'
    root.mkdir()
    a.CONFIG = root / 'node.json'
    a.OCSERV = root / 'ocserv.conf'
    a.NODE_VERSION = root / 'VERSION'
    a.ENGINE_LOCK = root / 'install.lock'
    a.RUNTIME = root / 'run'
    a.PASSWD = a.RUNTIME / 'ocpasswd'
    a.LIMITS = a.RUNTIME / 'limits'
    a.SNAPSHOT = a.RUNTIME / 'snapshot.json'
    a.REVOCATIONS = a.RUNTIME / 'revocations.json'
    node.traffic.NODE_CONFIG = a.CONFIG
    node.traffic.GRANTS = a.RUNTIME / 'grants'
    node.traffic.DB = root / 'traffic.db'
    node.service = Service()
    a.command = node.service.command
    a.NODE_VERSION.write_text(VERSION)
    a.OCSERV.write_text(NODE_CONFIG)
    a.prepare_runtime()
    a.write_json(a.CONFIG, dict(key=registration['key'], host=registration['host'],
                                port=registration['port'], panel=BASE))


@pytest.mark.parametrize('handover', ['safe', 'stale', 'offline'])
def test_replacement_same_hostname_idle_reprovision(gateways, tmp_path, handover):
    lab = gateways
    h, node = lab.h, lab.nodes[0]
    group = issue(lab)
    node.agent.synchronize(enable_devices=True)
    node.agent.synchronize()
    assert h.load_nodes()['nodes'][node.id]['checks']['device_gateway'] == 'ready'
    before = h.META.read_bytes(), h.PASSWD.read_bytes()
    target = replace(lab, node, tmp_path, handover)
    assert target['device_reprovision'] == h._device_registration(node.id, target)
    a = node.agent
    a.synchronize()
    assert not node.service.launches
    node.service.busy = True
    for _ in range(3):
        a.synchronize()
    assert not node.service.launches and not a.device_enabled()
    assert h.load_nodes()['nodes'][node.id]['usage_epoch'] == target['usage_epoch']
    node.service.busy = False
    a.synchronize()
    assert len(node.service.launches) == 1
    assert 'device_reprovision' not in h.load_nodes()['nodes'][node.id]
    a.activate_idle_device()
    assert node.service.restarts == 1
    assert not session(node.traffic, 610, group)
    for _ in range(3):
        a.synchronize()
    assert session(node.traffic, 611, group) and session(node.traffic, 611, event='disconnect')
    assert (h.META.read_bytes(), h.PASSWD.read_bytes()) == before
    assert len(node.service.launches) == 1 and node.service.restarts == 1


def test_disabled_source_does_not_opt_in(gateways, tmp_path):
    lab = gateways
    group = issue(lab)
    node = lab.nodes[0]
    assert 'device_reprovision' not in replace(lab, node, tmp_path)
    for _ in range(4):
        lab.tick()
    assert not node.service.launches and not session(node.traffic, 611, group)


def test_current_and_future_admitted_nodes_require_explicit_policy(gateways):
    lab = gateways
    h = lab.h
    group = issue(lab, dynamic=True)
    lab.tick()
    assert not any(n.service.launches for n in lab.nodes)
    policy(lab)
    first = lab.nodes[0]
    first.agent.synchronize()
    assert len(first.service.launches) == 1
    first.agent.activate_idle_device()
    first.agent.synchronize()
    first.agent.synchronize()
    assert first.traffic.admit_session(dict(USERNAME='Userrtm', ID='600', GROUPNAME=group, REASON='connect'))
    assert first.traffic.admit_session(dict(USERNAME='Userrtm', ID='600', REASON='disconnect'))
    # A lost reply must never cause a stream of repeated restart requests.
    added = lab.nodes[1]
    added.agent.synchronize()
    added.agent.synchronize()
    assert len(added.service.launches) == 1


def test_new_node_enrolled_after_admin_enabled_policy(gateways, tmp_path):
    lab = gateways
    h = lab.h
    group = issue(lab, dynamic=True)
    policy(lab)
    before = h.META.read_bytes()
    # Add a new independent registration after the entitlement was saved.
    cfg = dict(host='later.example.test', port=443)
    new = h.locked_action(dict(op='add_node', name='Later', private=True, **cfg))
    node = lab.nodes[-1]
    fresh_agent(node, tmp_path, dict(new, **cfg))
    node.agent.synchronize()
    assert not node.service.launches
    node.agent.synchronize()
    assert len(node.service.launches) == 1
    node.agent.activate_idle_device()
    for _ in range(3):
        node.agent.synchronize()
    current = h.load_nodes()['nodes'][new['id']]
    assert h.certificate_node_trust_ready(current, h.load_meta()['users'], new['id'])
    assert node.traffic.admit_session(dict(USERNAME='Userrtm', ID='607', GROUPNAME=group, REASON='connect'))
    assert h.META.read_bytes() == before


def test_reprovision_waits_for_current_reports_and_verified_idle_inventory(gateways):
    lab = gateways
    h, first = lab.h, lab.nodes[0]
    group = issue(lab, dynamic=True)
    policy(lab)
    key = first.id
    baseline = h.load_nodes()
    saved = baseline['nodes'][key]
    accounts, revision = h.node_accounts(key)
    checks = dict(saved['checks'], admission=True)
    records = h.load_meta()['users']
    req = dict(checks=checks, revision=revision, telemetry={'sessions': 0})
    usage = h.read_node_usage(key)
    before = h.NODES.read_bytes()

    def denied(*, update=None, sent=None, count=0, busy=False, mutate=None, users=None):
        reg = deepcopy(baseline)
        if update:
            reg['nodes'][key].update(update)
        if mutate:
            mutate(reg)
        assert not h._activation_for_node(key, reg, users or records, accounts, revision,
                                          count, sent or req, busy)
        assert h.NODES.read_bytes() == before

    for update in (dict(usage_pending=True), dict(usage_scoped=False), dict(last_seen=0),
                   dict(device_reprovision='0'*64), dict(maintenance=True), dict(admission=False),
                   dict(awaiting_endpoint_sync=True), dict(change={'action': 'address'}),
                   dict(checks=dict(checks, device_trust_capable=False)), dict(certificate_expires=0),
                   dict(revision='a'*64), dict(vpn_ready=False), dict(device_auto_sent=True)):
        denied(update=update)
    for count in (True, False, None, 1, -1):
        denied(count=count)
    denied(busy=True)
    denied(mutate=lambda r: r.update(conversion={'node': key}))
    denied(mutate=lambda r: r['admission']['slots'].update({key: {'alice': {'1': {'at': int(time.time())}}}}))
    for delta in (dict(device_trust_capable=False), dict(device_gateway='error'), dict(admission=False),
                  dict(device_activation_failed='a'*32), dict(device_inventory=None)):
        denied(sent=dict(req, checks=dict(checks, **delta)))
    for fault in (dict(received_at=1), dict(sampled_at=1), dict(sampled_at=0),
                  dict(session_control=False), dict(available=False)):
        h.node_usage_path(key).write_text(json.dumps(dict(usage, **fault)))
        denied()
    h.node_usage_path(key).write_text(json.dumps(usage))
    for fault in (dict(status='disabled'), dict(expires_at=1), dict(pending_move={'id': 'moving'}),
                  dict(profile_token='Q'*43), dict(node_all=False)):
        denied(users=dict(records, Userrtm=dict(records['Userrtm'], **fault)))
    # A queued administrative plan for another target takes absolute priority.
    job = dict(id='f'*32, pending=[lab.nodes[1].id], targets='f'*64, expires=int(time.time())+600,
               owner='Userrtm', failed=[])
    h._activation_write(job)
    denied()
    assert h._activation_read() == job
    h._activation_write(None)
    policy(lab, False)
    denied()
    policy(lab)
    row = records['Userrtm']
    generation = h.device_generation(row, h.users_list()['Userrtm'])
    assert h.device_store().revoke('Userrtm', generation, group[5:])
    denied()


def test_restore_never_replays_activation_intent(gateways, tmp_path):
    h, node = gateways.h, gateways.nodes[0]
    registry = h.load_nodes()
    old = registry['nodes'][node.id]
    for malformed in (dict(device_reprovision=False), dict(device_reprovision='wrong'),
                      dict(device_auto_sent=1), dict(device_auto_sent=False)):
        candidate = deepcopy(registry)
        candidate['nodes'][node.id].update(malformed)
        with pytest.raises(ValueError):
            h.backup_node_ids({h.BACKUP_NODES}, lambda name: json.dumps(candidate).encode())
    old['device_reprovision'] = h._device_registration(node.id, old)
    registry['nodes'][gateways.nodes[1].id]['device_auto_sent'] = True
    file = tmp_path / 'staging' / h.BACKUP_NODES
    file.parent.mkdir(parents=True)
    file.write_text(json.dumps(registry))
    h.isolate_restored_nodes(tmp_path / 'staging', h.load_meta())
    for item in json.loads(file.read_text())['nodes'].values():
        assert 'device_reprovision' not in item and 'device_auto_sent' not in item


def selected_request(lab, action='list', **fields):
    return lab.h.locked_action(dict(op='device_' + action, username='Userrtm',
                                    expected_profile=fields.pop('expected_profile',PROFILE), **fields))['activation']


def test_one_node_idle_schedule(manual):
    lab = manual
    issue(lab,dynamic=True)
    target = lab.nodes[1]
    before = lab.h.META.read_bytes(),lab.h.PASSWD.read_bytes()
    lab.rows[0] = lab.rows[1] = lab.rows[3] = []
    lab.tick()
    plan = selected_request(lab)
    index = next(i for i, label in enumerate(plan['names']) if 'west' in label.lower())
    token = plan['idle_pins'][index]
    assert token
    for extra in ({}, {'index':True}, {'index':-1}, {'index':(index+1)%len(plan['names'])}):
        with pytest.raises(ValueError):
            selected_request(lab,'schedule',targets=token,**extra)
    job = selected_request(lab,'schedule',index=index,targets=token)
    assert job['scheduled'] and job['idle_index']==index
    assert 86390 <= job['until']-time.time() <= 86400
    assert not any(job['manual'])
    assert lab.h._activation_read()['pending']==[target.id]
    for _ in range(2):lab.tick()
    assert not any(s.launches for s in lab.services)
    lab.rows[2] = []
    for _ in range(3):
        lab.tick()
        if target.service.launches:break
    assert len(target.service.launches)==1
    target.agent.activate_idle_device()
    for _ in range(3):lab.tick()
    assert not selected_request(lab)['scheduled']
    assert target.service.restarts==sum(s.restarts for s in lab.services)==1
    assert before==(lab.h.META.read_bytes(),lab.h.PASSWD.read_bytes())


@pytest.mark.parametrize('change',['cancel','expiry','rotation','revoke','grant','inventory'])
def test_one_node_request_stops_on_change(gateways,change):
    lab = gateways
    h = lab.h
    group = issue(lab,dynamic=True)
    plan = selected_request(lab)
    index = next(i for i, label in enumerate(plan['names']) if 'west' in label.lower())
    token = plan['idle_pins'][index]
    target = lab.nodes[1]
    with pytest.raises(ValueError):
        selected_request(lab,'schedule',index=index,targets=token,expected_profile='X'*43)
    job = selected_request(lab,'schedule',index=index,targets=token)
    with pytest.raises(ValueError):
        selected_request(lab,'schedule',index=index,targets=token)
    if change == 'cancel':
        assert not selected_request(lab,'unschedule',targets=job['targets'])['scheduled']
    elif change == 'expiry':
        expired = h._activation_read()
        expired['expires'] = int(time.time()) - 1
        h._activation_write(expired)
    elif change == 'rotation':
        reg=h.load_nodes()
        reg['nodes'][target.id]['ip']='9.9.9.9'
        h.save_nodes(reg)
    elif change == 'revoke':
        selected_request(lab,'revoke',device_id=group[5:])
    elif change == 'grant':
        meta=h.load_meta()
        meta['users']['Userrtm'].pop('node_all')
        meta['users']['Userrtm']['nodes']=[lab.nodes[0].id]
        h.save_meta(meta)
    elif change == 'inventory':
        target.service.busy = True
        for _ in range(2):lab.tick()
        assert selected_request(lab)['scheduled']
        assert not any(s.launches for s in lab.services)
        return
    assert not selected_request(lab)['scheduled']
    for _ in range(2):lab.tick()
    assert not any(s.launches for s in lab.services)


def test_idle_review_expires_and_cannot_survive_pilot_reconsent(gateways):
    lab = gateways
    issue(lab,dynamic=True)
    h = lab.h
    row = h.load_meta()['users']['Userrtm']
    entry = h.users_list()['Userrtm']
    plan = selected_request(lab)
    index = next(i for i, label in enumerate(plan['names']) if 'west' in label.lower())
    token = plan['idle_pins'][index]
    keys,digest = h._activation_routes('Userrtm',row,entry,h.load_nodes())
    pin = h._one_idle_pin(digest,keys[index],h._one_idle_owner('Userrtm',row,entry))
    old = h._one_idle_review(pin,int(time.time())//60-3)
    with pytest.raises(ValueError):
        selected_request(lab,'schedule',index=index,targets=old)
    assert selected_request(lab,'schedule',index=index,targets=token)['scheduled']
    h.device_window('Userrtm',row,entry,set_until=0,pilot=False)
    h.device_window('Userrtm',row,entry,set_until=0,pilot=True)
    lab.tick()
    assert not selected_request(lab)['scheduled']
    assert not any(s.launches for s in lab.services)
    with pytest.raises(ValueError):
        selected_request(lab,'schedule',index=index,targets=token)
