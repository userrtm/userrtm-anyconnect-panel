"""Use the real hub synchronizer with isolated files and no external connections."""
import time
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from test_gateway_reload import NAME, OLD, hub_config
from test_hub_health36 import verified
from test_tls45 import TIMEOUT


@pytest.fixture
def stable(verified):
    helper, hub, checks, key, call, _, sync = verified
    directory = hub['lineage'](OLD)
    directory.mkdir()
    for name in ('fullchain.pem', 'privkey.pem'):
        (directory / name).write_text('fixture')
    clock = SimpleNamespace(seconds=100)
    hub['time'] = SimpleNamespace(time=time.time, sleep=lambda _: None,
                                  monotonic_ns=lambda: clock.seconds * 1_000_000_000)
    hub['valid_cert'] = Mock(return_value=True)
    hub['dns_matches'] = Mock(return_value=True)
    for action in ('reconcile_firewall', 'reconcile_peers'):
        hub[action].reset_mock()
        hub[action].return_value = False
    hub['command'].return_value.stdout = 'ActiveState=active\nMainPID=55\nInvocationID=' + 'a' * 32
    hub['gateway_banned'] = Mock(return_value=False)
    hub['local_tls_status'] = Mock(return_value='timeout')
    checks.reset_mock()
    return helper, hub, checks, key, call, sync, clock


def test_stable_route_reconciles_every_pass_but_checks_public_tls_once_in_45s(stable):
    helper, hub, checks, _, call, sync, clock = stable
    before = sync()
    for seconds in (115, 130, 144):
        clock.seconds = seconds
        assert sync() == before
    checks.assert_called_once()
    assert hub['valid_cert'].call_count == hub['dns_matches'].call_count == 4
    assert hub['reconcile_firewall'].call_count == hub['reconcile_peers'].call_count == 4
    schedule = hub['LOCK'].with_suffix('.probes.json')
    assert OLD not in schedule.read_text() and '10.78.' not in schedule.read_text()
    checks.return_value = TIMEOUT
    clock.seconds = 145
    assert sync()[OLD]['error'] == 'public_timeout'
    assert checks.call_count == 2
    assert not call('tunnel_policy')['gateways'][0]['ready']


def test_first_timeout_is_confirmed_then_stays_blocked_until_real_recovery(stable):
    _, hub, checks, _, call, sync, clock = stable
    checks.return_value = TIMEOUT
    assert sync()[OLD]['probe_retry']
    clock.seconds += 15
    failed = sync()
    assert not failed[OLD].get('probe_retry')
    assert checks.call_count == 2
    checks.return_value = {'endpoint_tls': True}
    for _ in range(2):
        clock.seconds += 15
        assert sync() == failed
        assert not call('tunnel_policy')['gateways'][0]['ready']
    assert checks.call_count == 2
    clock.seconds += 15
    assert not sync()[OLD]['error']
    assert checks.call_count == 3 and call('tunnel_policy')['gateways'][0]['ready']


def test_manual_retry_runs_during_timeout_cooldown(stable):
    h, hub, checks, _, call, sync, _ = stable
    meta = h['load_meta']()
    meta['tunnel_policy'] = {'managed': [OLD], 'default': OLD}
    h['save_meta'](meta)
    checks.return_value = TIMEOUT
    sync()
    sync()
    assert sync()[OLD]['error'] and checks.call_count == 2
    checks.return_value = {'endpoint_tls': True}
    result = hub['recheck_gateway'](h, {'op': 'tunnel_recheck', 'gateway': OLD,
                                        'revision': call('tunnel_policy')['revision']})
    assert result['gateways'][0]['ready'] and checks.call_count == 3


@pytest.mark.parametrize('change', [
    'fullchain.pem', 'privkey.pem', 'service', 'config', 'unknown_service', 'firewall', 'peers',
    'route', 'ip', 'peer', 'epoch', 'missing_epoch', 'old_diagnostics', 'schedule', 'clock',
])
def test_identity_change_or_missing_evidence_cannot_defer_failure(stable, change):
    h, hub, checks, _, _, sync, clock = stable
    sync()
    if change in ('fullchain.pem', 'privkey.pem'):
        (hub['lineage'](OLD) / change).write_text('replacement')
    elif change == 'service':
        hub['command'].return_value.stdout = 'ActiveState=active\nMainPID=55\nInvocationID=' + 'b' * 32
    elif change == 'unknown_service':
        hub['command'].return_value.stdout = ''
    elif change == 'config':
        h['CONFIG'].write_text(h['CONFIG'].read_text() + '# revised\n')
    elif change in ('firewall', 'peers'):
        hub['reconcile_' + change].return_value = True
    elif change == 'schedule':
        hub['LOCK'].with_suffix('.probes.json').write_text('invalid JSON')
    elif change == 'clock':
        clock.seconds -= 1
    else:
        registry = h['load_tunnels']()
        state = registry['gateways'][OLD]
        if change == 'route':
            state['applied']['id'] = state['desired']['id'] = '8' * 24
        elif change == 'ip':
            state['public_ip'] = '1.1.1.1'
        elif change == 'peer':
            state['hub_key'] = 'B' * 43 + '='
        elif change == 'epoch':
            state['progress']['forwarding_id'] = 'b' * 16
        elif change == 'missing_epoch':
            state['progress'].pop('forwarding_id')
        elif change == 'old_diagnostics':
            state['diagnostic_at'] -= 600
        h['save_tunnels'](registry)
    checks.return_value = TIMEOUT
    assert sync()[OLD]['error'] == 'public_timeout'
    assert checks.call_count == 2


@pytest.mark.parametrize('validation,error', [('dns_matches', 'dns'), ('valid_cert', 'hub_cert')])
def test_local_validation_failure_evicts_previous_time(stable, validation, error):
    h, hub, checks, _, _, sync, _ = stable
    sync()
    hub['valid_cert'].return_value = validation != 'valid_cert'
    hub['dns_matches'].return_value = validation != 'dns_matches'
    h['acme_email'] = Mock(side_effect=ValueError)
    assert sync()[OLD]['error'] == error
    checks.assert_called_once()
    hub[validation].return_value = True
    assert not sync()[OLD]['error']
    assert checks.call_count == 2


def test_due_gateway_does_not_run_or_clear_another_gateway(stable, verified):
    _, hub, checks, _, _, sync, clock = stable
    enroll = verified[5]
    enroll(NAME, '1.1.1.1', 'B')
    directory = hub['lineage'](NAME)
    directory.mkdir()
    for name in ('fullchain.pem', 'privkey.pem'):
        (directory / name).write_text('fixture')
    sync()  # Publish the second name.
    sync()  # Confirm both on the unchanged listener.
    checks.reset_mock()
    clock.seconds += 15
    (directory / 'privkey.pem').write_text('rotated')
    checks.return_value = TIMEOUT
    assert sync()[NAME]['error'] == 'public_timeout'
    assert sync()[NAME]['error'] == 'public_timeout'
    assert [call.args[0] for call in checks.call_args_list] == [NAME, NAME]
    checks.return_value = {'endpoint_tls': True}
    clock.seconds += 30
    states = sync()
    assert checks.call_args.args[0] == OLD
    assert not states[OLD]['error'] and states[NAME]['error'] == 'public_timeout'


def test_unwritable_schedule_does_not_interfere_with_real_results(stable):
    _, hub, checks, _, _, sync, _ = stable
    hub['LOCK'].with_suffix('.probes.json').mkdir()
    assert not sync()[OLD]['error']
    checks.return_value = TIMEOUT
    assert sync()[OLD]['error'] == 'public_timeout'
    assert checks.call_count == 2
