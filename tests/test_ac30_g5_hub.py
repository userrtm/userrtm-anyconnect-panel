"""G5 hub timer and peer tests. Only synthetic registries and local locks."""
import subprocess
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from test_gateway_reload import NAME, OLD, hub_config, load, service_calls
from test_hub_health36 import verified
from test_panel_watch57 import panel_watch
from test_pending87 import TWO, connected, customer, evidence, hub, installed, prepared, schedule
from test_probe_cadence47 import stable


def test_slow_dns_and_acme_still_run_both_observers(stable):
    h, worker, checks, _, _, _, _ = stable
    original = [h[p].read_bytes() for p in ('META', 'CONFIG', 'PASSWD')]
    registry = h['load_tunnels']()['gateways'][OLD]
    moves, panels, phases = [], [], []
    observed = threading.Event()

    def move():
        moves.append(time.monotonic())

    def panel(_):
        panels.append(time.monotonic())
        if len(panels) in (3, 7):
            observed.set()

    def pause(name):
        observed.wait(.8)
        observed.clear()
        phases.append((name, len(moves), len(panels)))
        return True

    def request(*args):
        pause('acme')
        raise subprocess.TimeoutExpired('synthetic', 120)

    h.update(try_server_moves=move, acme_email=lambda: 'test@example.test',
             fast_expiry_sweep=Mock(), record_vpn_health=Mock(return_value=False))
    worker.update(TIMER_INTERVAL=.04, monitor_panel=panel, dns_matches=lambda *_: pause('dns'),
                  valid_cert=lambda *_: False, cert_request=request)
    worker['timer_sync'](h)
    assert phases == [('dns', 3, 3), ('acme', 7, 7)]
    h['fast_expiry_sweep'].assert_called_once()
    h['record_vpn_health'].assert_called_once()
    sample, = h['record_vpn_health'].call_args.args[0]
    assert sample['error'] == 'hub_cert'
    assert h['load_tunnels']()['gateways'][OLD]['applied'] == registry['applied']
    assert [h[p].read_bytes() for p in ('META', 'CONFIG', 'PASSWD')] == original
    assert not [call for call in service_calls(worker) if call[1] != 'show']
    checks.assert_not_called()


def test_single_live_timer_and_no_second_sample_on_finish(tmp_path):
    worker = load('scripts/tunnel-hub.py', 'timer_sync')
    entered, finish = threading.Event(), threading.Event()

    def slow(*args, **kwargs):
        entered.set()
        assert finish.wait(2)

    watch, moves, record = Mock(), Mock(), Mock(return_value=False)
    h = dict(try_server_moves=moves, health_database=True, read_tunnel_hub=lambda: True,
             record_vpn_health=record, CONFIG_LOCK=tmp_path / 'update.lock')
    worker.update(LOCK=tmp_path / 'hub.lock', monitor_panel=watch, synchronize_hub=Mock(side_effect=slow),
                  timer_samples=lambda *_: [])
    with ThreadPoolExecutor(2) as pool:
        first = pool.submit(worker['timer_sync'], h)
        try:
            assert entered.wait(1)
            second = pool.submit(worker['timer_sync'], h)
            second.result(timeout=.5)
        finally:
            finish.set()
        first.result(timeout=1)
    worker['synchronize_hub'].assert_called_once()
    watch.assert_called_once()
    moves.assert_called_once()
    record.assert_called_once_with([])


def test_real_move_checks_during_120_second_wait(prepared):
    """Accelerated 15 s observations. One active worker persists through the entire interval."""
    h = prepared
    neighbor = connected(name='bob', worker=12)
    start = schedule(h, [connected(), neighbor], [TWO])['queued_at']
    before = h.load_meta()['users']['bob']
    evidence(h, {})
    timer = load('scripts/tunnel-hub.py', 'timer_sync')
    moves, panels = [], []
    done = threading.Event()
    real_moves = h.try_server_moves

    def move():
        elapsed = len(moves) * 15
        h.time = SimpleNamespace(time=lambda: start + elapsed)
        gates = h.load_tunnels()
        for gate in gates['gateways'].values():
            gate['last_seen'] = start + elapsed
        h.save_tunnels(gates)
        h.inventory.return_value = [neighbor] if elapsed else [connected(), neighbor]
        moves.append((elapsed, real_moves()))

    def panel(_):
        panels.append(moves[-1][0])
        if panels[-1] >= 120:
            done.set()

    timer.update(LOCK=h.CONFIG_LOCK.with_name('hub.lock'), TIMER_INTERVAL=.05, monitor_panel=panel,
                 synchronize_hub=lambda *a, **k: done.wait(1.5), timer_samples=lambda *_: [])
    h.try_server_moves, h.fast_expiry_sweep, h.record_vpn_health = move, Mock(), Mock(return_value=False)
    timer['timer_sync'](vars(h))
    ticks = [at for at, _ in moves]
    assert panels == ticks == list(range(0, 121, 15))
    assert max(b-a for a, b in zip(ticks, ticks[1:])) <= h.SESSION_RESET_WINDOW == 45
    assert max(b-a for a, b in zip(panels, panels[1:])) <= 90
    assert [at for at, applied in moves if applied] == [75]
    users = h.load_meta()['users']
    assert users['alice']['tunnel'] == TWO and users['bob'] == before
    h.close_tunnel_sessions.assert_not_called()


def test_concurrent_dns_keeps_each_result_separate(verified):
    h, worker, checks, _, _, enroll, sync = verified
    enroll(NAME, '1.1.1.1', 'B')
    both = threading.Barrier(2, timeout=.6)

    def dns(domain, ip, metrics):
        both.wait()
        return domain == OLD

    worker['dns_matches'] = dns
    checks.reset_mock()
    state = sync()
    assert state[NAME]['error'] == 'dns' and not state[OLD]['error']
    checks.assert_called_once()


def test_duplicate_and_90_second_watch_boundary(panel_watch):
    p = panel_watch
    p.enable()
    p.tick('ok')
    assert p.tick(dt=15)['count'] == 1
    assert p.tick(dt=0)['count'] == 1
    assert p.tick(dt=90)['count'] == 2
    assert p.tick(dt=91)['count'] == 1
    p.signal.assert_not_called()


def test_late_acme_completion_must_not_stage_a_superseded_route(verified):
    h, worker, checks, _, call, _, sync = verified
    applied = call('tunnel_status', gateway=OLD)['applied']
    call('tunnel_domain', gateway=OLD, domain=NAME, expected=applied['id'])
    h['acme_email'] = lambda: 'test@example.test'
    original = h['CONFIG'].read_bytes()
    changed = []

    def issue(domain, email):
        state = h['load_tunnels']()
        state['gateways'][OLD]['progress']['forwarding_id'] = 'b' * 16
        h['save_tunnels'](state)
        changed.append(domain)

    worker.update(valid_cert=lambda domain: domain in changed, cert_request=issue)
    checks.reset_mock()
    assert sync()[OLD]['applied'] == applied
    assert changed == [NAME]
    assert h['CONFIG'].read_bytes() == original
    checks.assert_not_called()


def test_active_hub_peer_rollback_retry_and_noop():
    worker = load('scripts/tunnel-hub.py', 'reconcile_peers')
    one, two, three = (letter * 43 + '=' for letter in 'ABC')
    old = {one: '10.78.0.2/32', two: '10.78.0.3/32'}
    live = old.copy()
    changes = []
    fail = [True]

    def wg(*args, **options):
        if args == ('wg', 'show', worker['WG'], 'allowed-ips'):
            return SimpleNamespace(stdout=''.join(f'{k}\t{v}\n' for k, v in live.items()))
        assert args[:4] == ('wg', 'set', worker['WG'], 'peer')
        key = args[4]
        changes.append(key)
        if args[5] == 'remove':
            live.pop(key, None)
        else:
            assert args[5] == 'allowed-ips'
            live[key] = args[6]
            if key == three and fail:
                fail.pop()
                raise subprocess.TimeoutExpired('wg', 15)

    worker['command'] = wg
    wanted = {one: '10.78.0.4', two: '10.78.0.3', three: '10.78.0.5'}
    with pytest.raises(subprocess.TimeoutExpired):
        worker['reconcile_peers'](wanted)
    assert live == old
    assert worker['reconcile_peers'](wanted)
    assert live == {k: v + '/32' for k, v in wanted.items()}
    assert two not in changes
    changes.clear()
    assert worker['reconcile_peers'](wanted) is False
    assert not changes


@pytest.mark.parametrize('fault', ['wg', 'disk', 'nft-timeout'])
def test_hub_port_change_is_committed_with_its_peer_changes(hub_config, tmp_path, fault):
    h, worker = hub_config
    source = load('scripts/tunnel-hub.py', 'reconcile_firewall')
    old = source['access_rules'](443, 443)
    new = source['access_rules'](443, 4443) + 'add element ip userrtm_hub registered_peers { 10.78.0.3 }\n'
    registered = 'A' * 43 + '='
    live = dict(firewall=old, address='10.78.0.2/32')
    original = live.copy()
    previous = h['HUB_CONFIG'].read_bytes()
    h['CONFIG'].write_text(h['CONFIG'].read_text().replace('udp-port = 443\n', 'udp-port = 4443\n'))
    fail = [fault]

    def command(*args, **kw):
        if args[0] == 'nft':
            if 'list' in args:
                return SimpleNamespace(returncode=0, stdout=live['firewall'])
            if '-c' not in args:
                live['firewall'] = kw['data'].removeprefix('delete table ip userrtm_hub\n')
                if fail == ['nft-timeout']:
                    fail.clear()
                    raise subprocess.TimeoutExpired('nft', 15)
        elif args[:2] == ('wg', 'show'):
            return SimpleNamespace(stdout=registered + '\t' + live['address'])
        else:
            assert args[:6] == ('wg', 'set', worker['WG'], 'peer', registered, 'allowed-ips')
            live['address'] = args[-1]
            if fail == ['wg']:
                fail.clear()
                raise OSError('synthetic peer error')
        return SimpleNamespace(returncode=0, stdout='')

    def write(path, data, *args):
        if path == h['HUB_CONFIG'] and fail == ['disk']:
            fail.clear()
            raise OSError('synthetic write error')
        path.write_bytes(data)

    h.update(load_tunnels=lambda: {'gateways': {'relay': dict(hub_key=registered, hub_address='10.78.0.3')}},
             write_config_file=write)
    source.update(command=command, FIREWALL_LOCK=tmp_path / 'firewall.lock')
    worker.update(reconcile_firewall=source['reconcile_firewall'], reconcile_peers=source['reconcile_peers'],
                  reconcile_vhosts=Mock(return_value=False), vpn_ports=lambda _: (443, 4443))
    with pytest.raises((OSError, subprocess.TimeoutExpired)):
        worker['synchronize_hub'](h)
    assert live == original and h['HUB_CONFIG'].read_bytes() == previous
    worker['synchronize_hub'](h)
    assert live == dict(firewall=new, address='10.78.0.3/32')
    assert h['read_tunnel_hub']()['udp_port'] == 4443
