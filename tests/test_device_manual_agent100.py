"""One reviewed set of active sessions is the only exception to the Node's idle gate."""
import json
from pathlib import Path
import subprocess
import time
from types import SimpleNamespace

import pytest

from test_device_idle_node99 import CONFIG, idle, issued, lab, node


@pytest.fixture
def busy(idle, lab):
    a = idle.a
    idle.workers = [dict(ID=17, Username='alice', State='connected', raw_connected_at=1735726283)]
    idle.confirmed = a.device_gateway_module()['activation_inventory'](idle.workers)
    idle.order.update(confirmed=idle.confirmed, expires=int(time.time()) + 75)
    a.collect_node_report = lambda: {'summary': {'sessions': 1}}
    idle.probes = []

    def command(*args, **kw):
        result = lab.command(*args, **kw)
        if args[0] == 'occtl':
            idle.probes.append(kw['timeout'])
            result.stdout = json.dumps(idle.workers)
        return result

    a.command = command
    return idle


def test_off_gateway_reports_only_count_and_stamp_then_activates_once(busy, lab):
    a = busy.a
    protected = (a.PASSWD, a.CONFIG, a.LIMITS / 'alice')
    before = [path.read_bytes() for path in protected]
    a.synchronize()
    inventory = busy.requests[-1]['checks']['device_inventory']
    assert inventory == busy.confirmed and set(inventory) == {'count', 'stamp'}
    assert busy.probes[0] <= 1 and len(busy.launches()) == 1
    assert busy.ticket.exists() and 'alice' not in busy.ticket.read_text()
    ticket = busy.ticket.read_bytes()
    a.activate_idle_device()
    assert busy.restarts() == 1 and a.device_enabled() and len(busy.probes) >= 6
    assert before == [path.read_bytes() for path in protected]
    a.atomic_write(busy.ticket, ticket)
    a.activate_idle_device()
    a.synchronize()
    assert busy.restarts() == 1 and not busy.ticket.exists()
    assert 'device_inventory' not in busy.requests[-1]['checks']
    assert busy.connect()


def test_installed_agent_uses_its_matching_embedded_gateway(busy, tmp_path):
    a = busy.a
    src = Path(a.__file__).resolve().parents[1]
    a.__file__ = str(tmp_path / 'any-node')
    (tmp_path / 'ocserv-node-connectivity').write_bytes((src / 'helper/ocserv-panel-helper').read_bytes())
    a.device_gateway_module.cache_clear()
    a.synchronize()
    assert busy.requests[-1]['checks']['device_inventory'] == busy.confirmed
    a.activate_idle_device()
    assert busy.restarts() == 1 and a.device_enabled()


@pytest.mark.parametrize('bad', [
    None, True, 1, [], {}, {'count': 1}, {'stamp': 'f' * 64},
    *[{'count': n, 'stamp': 'f' * 64} for n in (False, True, 0, -1, 1.0, 1000001, '1')],
    *[{'count': 1, 'stamp': s} for s in (None, {}, 'A' * 64, '0' * 63, 'a' * 64 + '\n')],
    {'count': 1, 'stamp': 'f' * 64, 'force': True},
])
def test_unrecognized_confirmation_is_not_idle_consent(busy, bad):
    a = busy.a
    busy.order['confirmed'] = bad
    assert not a.valid_device_order(busy.order, busy.config)
    busy.workers.clear()
    a.collect_node_report = lambda: {'summary': {'sessions': 0}}
    a.synchronize()
    assert not busy.launches() and not busy.ticket.exists()


@pytest.mark.parametrize('fault', [
    'no-confirmation', 'other-host', 'other-confirmation', 'expired', 'long-lived',
    'wrong-count', 'invalid-count', 'incomplete-inventory', 'probe-failed', 'no-trust', 'no-admission',
    'engine', 'new-address', 'account-change',
])
def test_manual_order_has_no_effect_on_unstable_or_unconfirmed_heartbeat(busy, fault):
    a = busy.a
    if fault == 'no-confirmation':
        del busy.order['confirmed']
    elif fault == 'other-host':
        busy.order['host'] = 'another.example.test'
    elif fault == 'other-confirmation':
        busy.order['confirmed'] = {'count': 1, 'stamp': 'a' * 64}
    elif fault == 'expired':
        busy.order['expires'] = int(time.time()) - 1
    elif fault == 'long-lived':
        busy.order['expires'] = int(time.time()) + 150
        assert not a.valid_device_order(busy.order, busy.config)
    elif fault == 'wrong-count':
        a.collect_node_report = lambda: {'summary': {'sessions': 2}}
    elif fault == 'invalid-count':
        a.collect_node_report = lambda: {'summary': {'sessions': True}}
    elif fault == 'incomplete-inventory':
        busy.workers[0].pop('ID')
    elif fault == 'probe-failed':
        command = a.command

        def probe(*args, **kw):
            if args[0] == 'occtl' and kw['timeout'] == 1:
                raise subprocess.TimeoutExpired(args, 1)
            return command(*args, **kw)

        a.command = probe
    elif fault == 'no-trust':
        busy.reply.pop('device_trust')
    elif fault == 'no-admission':
        busy.reply['admission'] = False
    elif fault == 'engine':
        busy.reply['engine_job'] = {'id': 'not-valid'}
    elif fault == 'new-address':
        busy.reply['pending_host'] = 'next.example.test'
    elif fault == 'account-change':
        busy.reply['accounts'] = a.read_json(a.SNAPSHOT, {})['accounts']
    a.synchronize()
    if fault in ('probe-failed', 'incomplete-inventory', 'wrong-count', 'invalid-count'):
        assert 'device_inventory' not in busy.requests[-1]['checks']
    assert not busy.launches() and not busy.ticket.exists() and not busy.restarts()
    assert a.PASSWD.read_bytes() and not a.device_enabled()


@pytest.mark.parametrize('index', [2, 3, 4, 5, 6], ids=['dispatch', 'start', 'fence', 'pre-write', 'last-test'])
@pytest.mark.parametrize('change', ['reconnect', 'now-empty'])
def test_exact_inventory_rechecked_before_restart(busy, lab, index, change):
    a = busy.a
    original = a.command

    def change_inventory(*args, **kw):
        if args[0] == 'occtl' and len(busy.probes) + 1 == index:
            if change == 'reconnect':
                busy.workers[0]['raw_connected_at'] += 1
            else:
                busy.workers.clear()
        return original(*args, **kw)

    a.command = change_inventory
    a.synchronize()
    if index == 2:
        assert not busy.launches()
    else:
        assert busy.ticket.exists()
        a.activate_idle_device()
    assert len(busy.probes) == index
    assert not busy.ticket.exists() and not busy.restarts() and not lab.ca.exists()
    assert lab.config.read_text() == CONFIG and busy.connect()


def test_expired_confirmation_at_final_validation_rolls_back_without_restart(busy, lab):
    a = busy.a
    a.synchronize()
    command = a.command

    def expire(*args, **kw):
        result = command(*args, **kw)
        if args == ('ocserv', '-t', '-c', str(lab.config)):
            now = busy.order['expires']
            a.time = SimpleNamespace(time=lambda: now, clock_gettime=time.clock_gettime,
                                     CLOCK_BOOTTIME=time.CLOCK_BOOTTIME)
        return result

    a.command = expire
    a.activate_idle_device()
    assert len(busy.probes) == 6
    assert not busy.restarts() and not lab.ca.exists() and lab.config.read_text() == CONFIG
