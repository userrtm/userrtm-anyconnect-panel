"""Migrate a live pre-1.8.38 gateway without re-enrolling it or trusting old probes."""
import re

from test_gateway_reload import OLD, hub_config
from test_hub_health36 import verified
from test_probe_cadence47 import stable


def legacy_gateway(helper):
    registry = helper['load_tunnels']()
    gateway = registry['gateways'][OLD]
    gateway['progress'].pop('forwarding_id')
    gateway['progress']['gateway_applied_at'] -= 86400
    helper['save_tunnels'](registry)
    return gateway


def test_positive_heartbeat_migrates_once_then_honors_probe_interval(stable):
    helper, hub, checks, key, call, sync, clock = stable
    old = legacy_gateway(helper)
    heartbeat = dict(key=key, wireguard_key=old['hub_key'], forwarding_ready=True)
    sync()
    clock.seconds += 15
    sync()
    assert checks.call_count == 2  # No deferral without a forwarding ID.
    call('tunnel_sync', **heartbeat)
    current = helper['load_tunnels']()['gateways'][OLD]
    identity = current['progress']['forwarding_id']
    assert re.fullmatch('[a-f0-9]{16}', identity)
    assert current['progress'] == {**old['progress'], 'forwarding_id': identity}
    assert not hub['same_forwarding'](old, current)
    assert sync()[OLD]['applied'] == old['applied']
    assert checks.call_count == 3
    started = clock.seconds
    for elapsed, count in ((15, 3), (30, 3), (45, 4)):
        clock.seconds = started + elapsed
        call('tunnel_sync', **heartbeat)
        assert sync()[OLD]['progress'] == current['progress']
        assert checks.call_count == count


def test_missing_or_negative_heartbeat_never_seeds_legacy_id(stable):
    helper, _, _, key, call, _, _ = stable
    old = legacy_gateway(helper)
    heartbeat = dict(key=key, wireguard_key=old['hub_key'])
    call('tunnel_sync', **heartbeat)
    assert helper['load_tunnels']()['gateways'][OLD]['progress'] == old['progress']
    call('tunnel_sync', **heartbeat, forwarding_ready=False)
    current = helper['load_tunnels']()['gateways'][OLD]
    assert current['error'] == 'wireguard'
    assert 'gateway_applied_at' not in current['progress']
    assert 'forwarding_id' not in current['progress']
