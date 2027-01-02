"""Authenticated pilot Node CA receipts. No remote hosts, live clients or VPN processes."""
import hashlib
import json
import subprocess
from types import SimpleNamespace

import pytest

from test_device_gateway98 import EMPTY, issued, lab, node
from test_device_idle_node99 import idle


def digest(bundle):
    return hashlib.sha256(bundle['ca'].encode('ascii')).hexdigest()


def sync(node, **kwargs):
    node.a.synchronize(**kwargs)
    report = node.requests[-1]
    checks = report['checks']
    assert checks['device_trust_capable'] is True
    assert '_device_process' not in report
    assert not any(key in checks for key in ('device_groups', 'device_trust_binding'))
    if 'device_trust_digest' in checks:
        assert checks['device_gateway'] == 'ready' and report['vpn_ready'] is True
        assert checks['admission'] is True and len(checks['device_trust_digest']) == 64
    return checks.get('device_trust_digest')


def test_same_domain_new_vps_waits_for_idle_before_trusting_existing_phone(idle, lab, issued):
    a = idle.a
    bundle, group = issued[0]
    idle.reply['device_trust'] = bundle
    old_password = a.PASSWD.read_bytes()
    # Report stale zero telemetry but the live inventory is busy. Neither
    # a job nor an initial restart is allowed even with a valid order.
    def busy(*args, **kw):
        if args[0] == 'occtl':
            return SimpleNamespace(returncode=0, stdout=json.dumps([{'ID': 32, 'Username': 'sample'}]))
        return lab.command(*args, **kw)
    a.command = busy
    assert sync(idle) is None
    assert not idle.launches() and not idle.restarts() and not a.device_enabled()
    a.command = lab.command
    assert sync(idle) is None and len(idle.launches()) == 1
    # Worker starts after a user reconnects. Wait for a later heartbeat.
    a.command = busy
    a.activate_idle_device()
    assert not idle.restarts() and not lab.ca.exists()
    a.command = lab.command
    assert sync(idle) is None
    a.activate_idle_device()
    assert idle.restarts() == 1 and not idle.connect(device_group=group)
    # Bootstrap uses an inert CA. Only the next accepted reply supplies
    # the existing public issuer, with confirmation one heartbeat later.
    assert sync(idle) is None
    assert idle.connect(device_group=group)
    assert sync(idle) == digest(bundle)
    assert lab.ca.read_text() == bundle['ca'] and a.PASSWD.read_bytes() == old_password
    assert idle.restarts() == 1 and idle.connect()
    assert not any(s in json.dumps(idle.requests) for s in ('-----BEGIN CERTIFICATE-----', 'device_trust_binding'))


def test_acknowledge_only_previous_success_not_the_new_request(node, issued, lab):
    first, second = (x[0] for x in issued)
    assert sync(node) is None
    assert sync(node, enable_devices=True) is None
    assert sync(node) == digest(first)
    lab.calls.clear()
    assert sync(node) == digest(first)
    assert not any('restart' in args or '--signal=HUP' in args for args in lab.calls)
    node.reply['device_trust'] = second
    assert sync(node) == digest(first)
    assert sync(node) == digest(second)
    node.reply['device_trust'] = EMPTY
    assert sync(node) == digest(second)
    assert sync(node) is None
    assert node.requests[-1]['checks']['device_gateway'] == 'ready'
    node.reply.pop('device_trust')
    assert sync(node) is None
    assert sync(node) is None
    assert not any('restart' in args for args in lab.calls)


@pytest.mark.parametrize('change', ['reboot', 'service', 'registration', 'ca', 'legacy', 'expired', 'configuration'])
def test_fresh_proof_after_restart_or_replacement(idle, lab, issued, tmp_path, change):
    a = idle.a
    bundle, group = issued[0]
    idle.reply.update(device_trust=bundle)
    process = ['23:102']
    a.local_health = lambda config: {'vpn_ready': True, '_device_process': process[0]}
    a.BOOT_ID = tmp_path / 'boot'
    a.BOOT_ID.write_text('first')
    assert sync(idle, enable_devices=True) is None
    assert sync(idle) == digest(bundle)
    lab.calls.clear()
    if change == 'reboot':
        a.BOOT_ID.write_text('second')
    elif change == 'service':
        process[0] = '23:220'
    elif change == 'registration':
        a.write_json(a.CONFIG, dict(idle.config, key='a' * 24 + '.' + 'c' * 43))
    elif change == 'ca':
        lab.ca.write_text(issued[1][0]['ca'])
    elif change == 'configuration':
        a.OCSERV.write_text(a.OCSERV.read_text() + '# edited\n')
    else:
        snapshot = a.read_json(a.SNAPSHOT, {})
        if change == 'expired':
            snapshot['deadline'] = 0
            idle.reply['accounts'] = snapshot['accounts']
        else:
            snapshot.pop('device_trust_digest')
            snapshot.pop('device_trust_binding')
        a.write_json(a.SNAPSHOT, snapshot)
    assert sync(idle) is None
    assert sync(idle) == digest(bundle)
    assert not idle.restarts() and sum('--signal=HUP' in args for args in lab.calls) == 1
    assert idle.connect(device_group=group)


def test_failed_apply_does_not_acknowledge_or_publish_grants(node, issued, lab):
    a = node.a
    original, second = issued
    assert sync(node, enable_devices=True) is None
    assert sync(node) == digest(original[0])
    node.reply['device_trust'] = second[0]
    def fail_reload(*args, **kw):
        if '--signal=HUP' in args:
            raise subprocess.CalledProcessError(1, args)
        return lab.command(*args, **kw)
    a.command = fail_reload
    assert sync(node) == digest(original[0])
    assert sync(node) is None and node.connect()
    assert not node.connect(device_group=second[1])
    assert not node.connect(device_group=original[1])
    a.command = lab.command
    assert sync(node) is None
    assert sync(node) == digest(second[0])


def test_injected_or_unhealthy_checks_cannot_claim_readiness(node, issued, lab):
    a = node.a
    assert sync(node, enable_devices=True) is None
    current = digest(issued[0][0])
    assert sync(node) == current
    a.heartbeat_health = lambda config: ({'vpn_ready': False}, {'device_trust_digest': current})
    assert sync(node) is None
    a.heartbeat_health = lambda config: ({'vpn_ready': True, '_device_process': None}, {'device_trust_digest': current})
    assert sync(node) is None
    assert sync(node) is None
    assert node.connect()


def test_job_cannot_cross_boot_or_use_nearly_expired_lease(idle, lab, tmp_path):
    a = idle.a
    a.BOOT_ID = tmp_path / 'boot'
    a.BOOT_ID.write_text('first')
    sync(idle)
    assert idle.ticket.exists()
    a.BOOT_ID.write_text('second')
    a.activate_idle_device()
    assert not idle.restarts()
    sync(idle)
    assert idle.ticket.exists()
    previous = a.boot_seconds
    deadline = previous() + 335
    a.write_json(a.SNAPSHOT, dict(a.read_json(a.SNAPSHOT, {}), deadline=deadline))
    a.write_json(idle.ticket, dict(a.read_json(idle.ticket, {}), binding=a.device_idle_binding(idle.config)))
    def consume_headroom(*args, **kwargs):
        result = lab.command(*args, **kwargs)
        if args == ('ocserv', '-t', '-c', str(lab.config)):
            a.boot_seconds = lambda: previous() + 10
        return result
    a.command = consume_headroom
    a.activate_idle_device()
    assert not idle.restarts() and not a.device_enabled() and not lab.ca.exists()
