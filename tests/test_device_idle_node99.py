"""Authenticated, one-shot automatic enrollment on isolated node fixtures."""
import fcntl
import json
import os
import subprocess
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from test_device_gateway98 import CONFIG, EMPTY, issued, lab, node
from test_session_admission import fleet, gated, installed


@pytest.fixture
def idle(node, lab, tmp_path):
    a = node.a
    a.ENGINE_LOCK = tmp_path / 'install.lock'
    a.NODE_VERSION = tmp_path / 'VERSION'
    a.NODE_VERSION.write_bytes((Path(__file__).parents[1] / 'VERSION').read_bytes())
    node.config = dict(a.read_json(a.CONFIG, {}), panel='https://panel.invalid:8443',
                       key='a' * 24 + '.' + 'b' * 43)
    a.write_json(a.CONFIG, node.config)
    a.collect_node_report = lambda: {'summary': {'sessions': 0}}
    a.synchronize()
    node.order = {'id': '0' * 32, 'host': node.config['host'], 'port': 443,
                  'expires': int(time.time()) + 3600}
    node.reply.update(device_activation=node.order, accounts=None, device_trust=EMPTY)
    node.ticket = a.RUNTIME / 'device-idle.json'
    node.launches = lambda: [args for args in lab.calls if args[0] == 'systemd-run']
    node.restarts = lambda: lab.calls.count(('systemctl', 'restart', 'ocserv.service'))
    return node


def test_separate_static_job_only_changes_device_policy(idle, lab, issued, monkeypatch):
    a = idle.a
    a.synchronize()
    launch, = idle.launches()
    assert launch[-4:] == ('/usr/bin/python3', '-I', '/usr/local/sbin/any-node', 'activate-idle-device')
    assert '--collect' in launch and '--no-block' in launch and '--property=Restart=no' in launch
    assert '--unit=userrtm-device-node' in launch and '--property=UMask=0077' in launch
    assert not lab.ca.exists() and not idle.restarts()
    assert idle.ticket.stat().st_mode & 0o777 == 0o600
    assert idle.config['key'] not in idle.ticket.read_text() and 'alice' not in idle.ticket.read_text()
    before = {path: path.read_bytes() for path in (a.CONFIG, a.PASSWD, a.LIMITS / 'alice', a.SNAPSHOT)}
    with monkeypatch.context() as context:
        for name in ('fetch', 'synchronize', 'apply_accounts', 'repair_transport', 'enable_telemetry',
                     'accept_update', 'accept_engine', 'reconcile_usage'):
            context.setattr(a, name, lambda *args, **kw: pytest.fail('unexpected sync side effect'))
        a.activate_idle_device()
        a.activate_idle_device()
    assert all(path.read_bytes() == value for path, value in before.items())
    assert idle.restarts() == 1 and not idle.ticket.exists()
    assert lab.calls.count(('occtl', '--json', 'show', 'users')) >= 4
    assert lab.ca.read_bytes() == (lab.directory / 'disabled.pem').read_bytes()
    assert all(line in lab.config.read_text().splitlines() for line in CONFIG.splitlines())
    assert 'enable-auth = "certificate"' in lab.config.read_text()
    assert not idle.connect(device_group=issued[0][1])
    idle.reply['device_trust'] = issued[0][0]
    a.synchronize()
    assert idle.connect() and idle.connect(device_group=issued[0][1])
    a.synchronize()
    assert idle.requests[-1]['checks']['device_gateway'] == 'ready'
    assert len(idle.launches()) == idle.restarts() == 1


@pytest.mark.parametrize('bad', [
    {'id': 'A' * 32}, {'id': '1' * 31}, {'id': []}, {'extra': 'untrusted'},
    {'host': 'different.invalid'}, {'port': 444}, {'port': 443.0}, {'port': True},
    {'expires': 1}, {'expires': True}, {'expires': 10 ** 400},
])
def test_reject_out_of_scope_jobs(idle, bad):
    idle.order.update(bad)
    idle.a.synchronize()
    assert not idle.launches() and not idle.ticket.exists()


@pytest.mark.parametrize('offset', [10.0, 86400 + 300], ids=['float-expiry', 'beyond-24h'])
def test_reject_invalid_relative_expiry(idle, offset):
    # Collection may precede this sync by many minutes in the full suite.
    idle.order['expires'] = int(time.time()) + offset
    idle.a.synchronize()
    assert not idle.launches() and not idle.ticket.exists()


@pytest.mark.parametrize('condition', [
    'not-authorized', 'legacy', 'unhealthy', 'expired', 'account-change', 'changing-host',
    'no-hooks', 'new-engine', 'new-agent', 'unknown-load', 'active', 'incomplete-trust',
    'reenroll', 'non-tls', 'no-device-job', 'staged', 'host-change', 'non-private', 'move',
])
def test_wait_for_stable_registration_and_complete_report(idle, condition):
    a = idle.a
    if condition == 'not-authorized':
        idle.reply.pop('device_trust')
    elif condition == 'legacy':
        idle.reply.pop('admission')
    elif condition == 'unhealthy':
        a.local_health = lambda config: {'vpn_ready': False}
    elif condition == 'expired':
        a.write_json(a.SNAPSHOT, dict(a.read_json(a.SNAPSHOT, {}), deadline=0))
        idle.reply['accounts'] = a.read_json(a.SNAPSHOT, {})['accounts']
    elif condition == 'account-change':
        idle.reply['accounts'] = a.read_json(a.SNAPSHOT, {})['accounts']
    elif condition == 'changing-host':
        a.write_json(a.CONFIG, dict(idle.config, next_host='pending.invalid'))
    elif condition == 'no-hooks':
        a.has_admission_hooks = lambda: False
    elif condition == 'new-engine':
        idle.reply['engine_job'] = {'id': 'not-valid'}
    elif condition == 'new-agent':
        idle.reply['node_update'] = {'id': 'not-valid'}
    elif condition == 'unknown-load':
        a.collect_node_report = lambda: {'summary': {'sessions': None}}
    elif condition == 'active':
        a.collect_node_report = lambda: {'summary': {'sessions': 1}}
    elif condition == 'incomplete-trust':
        idle.reply['device_trust'] = {'count': 1, 'ca': ''}
    elif condition == 'reenroll':
        a.write_json(a.CONFIG, dict(idle.config, reenroll=True))
    elif condition == 'non-tls':
        a.write_json(a.CONFIG, dict(idle.config, panel='http://panel.invalid'))
    elif condition == 'no-device-job':
        idle.reply.pop('device_activation')
    elif condition == 'staged':
        a.write_json(a.CONFIG, dict(idle.config, staged=True))
    elif condition == 'host-change':
        idle.reply['pending_host'] = 'future.invalid'
    elif condition == 'non-private':
        a.RUNTIME.chmod(0o755)
    elif condition == 'move':
        idle.reply['move_evidence'] = True
    a.synchronize()
    assert not idle.launches() and not idle.ticket.exists()
    assert not idle.restarts() and idle.connect()


@pytest.mark.parametrize('result', ['[{"id":123}]', 'null', 'true', '0', '{}', 'missing', 'exit-code', 'timeout'])
def test_occtl_must_return_empty_array_at_dispatch_and_start(idle, lab, result):
    def command(*args, **kwargs):
        if args[0] == 'occtl':
            if result == 'timeout':
                raise subprocess.TimeoutExpired(args, 3)
            return SimpleNamespace(returncode=int(result == 'exit-code'),
                                   stdout='[]' if result == 'exit-code' else result)
        return lab.command(*args, **kwargs)
    a = idle.a
    a.command = command
    a.synchronize()
    assert not idle.launches()
    a.command = lab.command
    a.synchronize()
    assert idle.ticket.exists()
    a.command = command
    try:
        a.activate_idle_device()
    except (subprocess.TimeoutExpired, json.JSONDecodeError):
        assert result in ('timeout', 'missing')
    assert not idle.restarts() and not idle.ticket.exists()
    a.command = lab.command
    a.synchronize()
    assert len(idle.launches()) == 2


@pytest.mark.parametrize('change', [
    'ticket-expired', 'lease-replaced', 'agent-replaced', 'reregistered', 'vpn-edited', 'no-longer-healthy',
    'public-ticket', 'symlink-ticket', 'withdrawn', 'subsequent-heartbeat', 'install-in-progress',
])
def test_ticket_rechecked_before_apply(idle, lab, change):
    a = idle.a
    a.synchronize()
    ticket = a.read_json(idle.ticket, {})
    if change == 'ticket-expired':
        a.write_json(idle.ticket, dict(ticket, at=a.boot_seconds() - 46))
    elif change == 'lease-replaced':
        a.write_json(a.SNAPSHOT, dict(a.read_json(a.SNAPSHOT, {}), deadline=0))
    elif change == 'agent-replaced':
        a.NODE_VERSION.write_text('other release')
    elif change == 'reregistered':
        a.write_json(a.CONFIG, dict(idle.config, key='a' * 24 + '.' + 'c' * 43))
    elif change == 'vpn-edited':
        lab.config.write_text(CONFIG + '# newer config\n')
    elif change == 'no-longer-healthy':
        a.local_health = lambda config: {'vpn_ready': False}
    elif change == 'public-ticket':
        idle.ticket.chmod(0o644)
    elif change == 'symlink-ticket':
        other = idle.ticket.with_name('other')
        idle.ticket.rename(other)
        idle.ticket.symlink_to(other)
    elif change == 'withdrawn':
        a.disable_device_login()
    elif change == 'subsequent-heartbeat':
        idle.reply.pop('device_activation')
        a.synchronize()
    elif change == 'install-in-progress':
        with a.ENGINE_LOCK.open('a') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            with pytest.raises(BlockingIOError):
                a.activate_idle_device()
        assert not idle.restarts()
        return
    a.activate_idle_device()
    assert not idle.restarts() and not lab.ca.exists()


def test_failed_dispatch_invalidates_authorization_without_failing_sync(idle, lab):
    def command(*args, **kwargs):
        if args[0] == 'systemd-run':
            raise subprocess.TimeoutExpired(args, 3)
        return lab.command(*args, **kwargs)
    idle.a.command = command
    idle.a.synchronize()
    assert not idle.ticket.exists() and not idle.restarts() and idle.connect()


def test_restart_failure_rolls_back_and_blocks_retry_storm(idle, lab):
    a = idle.a
    a.synchronize()
    def command(*args, **kwargs):
        if 'restart' in args and not idle.restarts():
            lab.calls.append(args)
            raise subprocess.CalledProcessError(1, args)
        return lab.command(*args, **kwargs)
    a.command = command
    with pytest.raises(subprocess.CalledProcessError):
        a.activate_idle_device()
    assert idle.restarts() == 2 and not lab.ca.exists() and lab.config.read_text() == CONFIG
    for _ in range(3):
        a.synchronize()
        assert idle.requests[-1]['checks']['device_gateway'] == 'off'
        assert idle.requests[-1]['checks']['device_activation_failed'] == idle.order['id']
    idle.order['id'] = 'f' * 32
    a.synchronize()
    assert len(idle.launches()) == 1 and idle.connect()


def test_timer_defers_only_during_ongoing_transition(idle, lab):
    a = idle.a
    a.synchronize()
    snap = a.SNAPSHOT.read_bytes()
    seen = []

    def command(*args, **kwargs):
        if 'restart' in args:
            seen.append(True)
            with (a.RUNTIME / 'sync.lock').open('a') as lock:
                with pytest.raises(BlockingIOError):
                    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            size = len(idle.requests)
            a.synchronize()
            assert len(idle.requests) == size and a.SNAPSHOT.read_bytes() == snap
        return lab.command(*args, **kwargs)

    a.command = command
    a.activate_idle_device()
    assert seen == [True] and a.device_attempt()['phase'] == 'done'
    a.synchronize()
    assert 'device_activation_failed' not in idle.requests[-1]['checks']


def test_worker_requires_lease_headroom_even_with_fresh_ticket(idle):
    a = idle.a
    a.synchronize()
    a.write_json(a.SNAPSHOT, dict(a.read_json(a.SNAPSHOT, {}), deadline=a.boot_seconds() + 120))
    a.write_json(idle.ticket, dict(a.read_json(idle.ticket, {}), binding=a.device_idle_binding(idle.config)))
    a.activate_idle_device()
    assert not idle.restarts() and not a.device_attempt()


def test_new_session_during_validation_defers_without_failure_or_restart(idle, lab):
    a = idle.a
    a.synchronize()

    def command(*args, **kwargs):
        result = lab.command(*args, **kwargs)
        if args[0] == 'occtl' and any(cmd[0] == 'ocserv' for cmd in lab.calls):
            result.stdout = '[{"status":"connected"}]'
        return result

    a.command = command
    a.activate_idle_device()
    assert not idle.restarts() and not a.device_attempt() and lab.config.read_text() == CONFIG
    a.command = lab.command
    a.synchronize()
    assert 'device_activation_failed' not in idle.requests[-1]['checks']
    assert len(idle.launches()) == 2


def test_failure_report_sends_only_current_order_id_for_same_registration(idle):
    a = idle.a
    old = dict(idle.order)
    for order, expected in ((old, old['id']), (dict(old, expires=1), None), (dict(old, id='invalid'), None),
                            (dict(old, host='other.invalid'), None)):
        a.save_device_attempt(order, 'failed')
        checks = {}
        a.report_device_failure(idle.config, checks)
        assert checks == ({} if expected is None else {'device_activation_failed': expected})
    a.save_device_attempt(old, 'failed')
    a.write_json(a.CONFIG, dict(idle.config, key='a' * 24 + '.' + 'c' * 43))
    checks = {}
    a.report_device_failure(a.read_json(a.CONFIG, {}), checks)
    assert not checks


def test_real_admin_request_via_authenticated_sync_preserves_other_node(gated):
    """Reuse the actual helper and Flask node API with two synthetic servers."""
    h, _, (selected, other), _ = gated
    h.os.geteuid = os.geteuid
    meta = h.load_meta()
    row = meta['users']['alice']
    row.update(profile_token='A' * 43, nodes=[selected.id])
    h.save_meta(meta)
    before = h.META.read_bytes(), h.PASSWD.read_bytes()
    version = (Path(__file__).parents[1] / 'VERSION').read_text().strip()
    for server in (selected, other):
        a = server.agent
        a.write_json(a.CONFIG, dict(a.read_json(a.CONFIG, {}), panel='https://panel.example.test'))
        a.OCSERV.write_text(CONFIG)
        a.ENGINE_LOCK = a.CONFIG.parent / 'install.lock'
        a.NODE_VERSION = a.CONFIG.parent / 'VERSION'
        a.NODE_VERSION.write_text(version)
        a.report_update = lambda: {'version': version, 'update_status': {}}
        a.repair_transport = lambda **kwargs: None
        a.synchronize()
        a.synchronize()
    ref = {'username': 'alice', 'expected_profile': row['profile_token']}
    case = h.locked_action(dict(ref, op='device_list'))
    assert not case['ready'] and case['activation']['eligible']
    request = h.locked_action(dict(ref, op='device_schedule', targets=case['activation']['targets']))
    assert request['activation']['scheduled'] and not request['until']
    for server in (selected, other):
        server.agent.synchronize()
    a = selected.agent
    assert (a.RUNTIME / 'device-idle.json').is_file()
    assert not (other.agent.RUNTIME / 'device-idle.json').exists()
    a.activate_idle_device()
    assert a.device_enabled() and not other.agent.device_enabled()
    a.synchronize()
    a.synchronize()
    current = h.locked_action(dict(ref, op='device_list'))
    assert current['ready'] and not current['activation']['scheduled']
    assert not current['until'] and not current['devices']
    assert (h.META.read_bytes(), h.PASSWD.read_bytes()) == before


@pytest.mark.parametrize('change', ['late-session', 'expired'])
def test_final_validation_refuses_late_change_without_restart(idle, lab, change):
    a = idle.a
    a.synchronize()
    last_check = ('ocserv', '-t', '-c', str(lab.config))

    def command(*args, **kwargs):
        result = lab.command(*args, **kwargs)
        if args == last_check and change == 'expired':
            a.boot_seconds = lambda: float('inf')
        if args[0] == 'occtl' and change == 'late-session' and last_check in lab.calls:
            result.stdout = '[{"status":"connected"}]'
        return result

    a.command = command
    a.activate_idle_device()
    assert last_check in lab.calls and not idle.restarts() and not a.device_attempt()
    assert not lab.ca.exists() and lab.config.read_text() == CONFIG


def test_slow_listeners_get_bounded_detached_retry_only(idle, lab):
    a = idle.a
    a.synchronize()
    delays = []
    a.time = SimpleNamespace(monotonic=time.monotonic, time=time.time, sleep=delays.append,
                             clock_gettime=time.clock_gettime, CLOCK_BOOTTIME=time.CLOCK_BOOTTIME)
    checks = iter((True, False, False, True))  # preflight, then three post-start probes
    a.local_health = lambda config: {'vpn_ready': next(checks)}
    a.activate_idle_device()
    assert idle.restarts() == 1 and a.device_enabled() and delays == [0.4, 0.8]
    a.local_health = lambda config: {'vpn_ready': True}
    a.disable_device_login()
    checks = iter((False, True))  # manual failure and rollback
    a.local_health = lambda config: {'vpn_ready': next(checks)}
    with pytest.raises(RuntimeError, match='health check'):
        a.apply_device_trust(idle.config, EMPTY, manual=True)
    assert delays == [0.4, 0.8] and lab.config.read_text() == CONFIG


@pytest.mark.parametrize('change', ['config-during-health', 'lease-at-final-check',
                                   'revocation-at-final-check', 'version-at-final-check'])
def test_changes_during_preparation_do_not_restart_or_replace_settings(idle, lab, change):
    a = idle.a
    a.synchronize()
    before = a.PASSWD.read_bytes(), (a.LIMITS / 'alice').read_bytes(), a.CONFIG.read_bytes()
    expected = CONFIG
    changed = []

    def health(config):
        nonlocal expected
        if change == 'config-during-health' and not changed:
            expected += 'dpd = 61\n'
            lab.config.write_text(expected)
            changed.append(True)
        return {'vpn_ready': True}

    def command(*args, **kwargs):
        result = lab.command(*args, **kwargs)
        if args == ('ocserv', '-t', '-c', str(lab.config)) and not changed:
            if change == 'lease-at-final-check':
                a.write_json(a.SNAPSHOT, dict(a.read_json(a.SNAPSHOT, {}), deadline=0))
            elif change == 'revocation-at-final-check':
                a.write_json(a.REVOCATIONS, ['alice'])
            elif change == 'version-at-final-check':
                a.NODE_VERSION.write_text('replacement')
            changed.append(True)
        return result

    a.local_health = health
    a.command = command
    a.activate_idle_device()
    assert changed and not idle.restarts() and not lab.ca.exists() and not a.device_attempt()
    assert lab.config.read_text() == expected
    assert before == (a.PASSWD.read_bytes(), (a.LIMITS / 'alice').read_bytes(), a.CONFIG.read_bytes())


@pytest.mark.parametrize('record', [b'[]', b'{"order": null}', b'{"phase":"running","retry_after":"never"}',
                                     b'{', b'{}' + b' ' * 4096])
def test_damaged_records_cannot_activate_or_interfere_with_password_sync(idle, lab, record):
    a = idle.a
    a.synchronize()
    a.atomic_write(idle.ticket, record)
    a.activate_idle_device()
    a.atomic_write(a.RUNTIME / 'device-attempt.json', record)
    a.synchronize()
    assert len(idle.launches()) == 1 and not idle.ticket.exists() and not idle.restarts()
    assert lab.config.read_text() == CONFIG and idle.connect()


@pytest.mark.parametrize('restored', [True, False])
def test_failed_health_never_replays_even_with_a_recovered_ticket(idle, lab, restored):
    a = idle.a
    a.synchronize()
    ticket = idle.ticket.read_bytes()
    a.time = SimpleNamespace(monotonic=time.monotonic, time=time.time, sleep=lambda _: None,
                             clock_gettime=time.clock_gettime, CLOCK_BOOTTIME=time.CLOCK_BOOTTIME)
    a.local_health = lambda config: {'vpn_ready': not idle.restarts() or idle.restarts() == 2 and restored}
    with pytest.raises(RuntimeError, match='health check' if restored else 'rollback requires inspection'):
        a.activate_idle_device()
    assert idle.restarts() == 2 and lab.config.read_text() == CONFIG and not lab.ca.exists()
    assert a.device_attempt()['phase'] == 'failed'
    a.local_health = lambda config: {'vpn_ready': True}
    a.atomic_write(idle.ticket, ticket)
    a.activate_idle_device()
    a.synchronize()
    assert idle.requests[-1]['checks']['device_activation_failed'] == idle.order['id']
    assert idle.restarts() == 2 and len(idle.launches()) == 1 and not idle.ticket.exists() and idle.connect()


def test_worker_command_requires_root_and_a_fresh_authorization(idle, lab, monkeypatch):
    a = idle.a
    monkeypatch.setattr(a.sys, 'argv', ['any-node', 'activate-idle-device'])
    with monkeypatch.context() as context:
        context.setattr(a.os, 'geteuid', lambda: 1001)
        with pytest.raises(ValueError, match='root'):
            a.main()
    a.activate_idle_device()
    assert not idle.restarts() and not a.device_attempt() and lab.config.read_text() == CONFIG


@pytest.mark.parametrize('phase', ['running', 'failed'])
def test_interrupted_transition_never_grants_devices_from_files_alone(idle, lab, issued, phase):
    a = idle.a
    a.synchronize()
    a.activate_idle_device()
    # Files were staged but the worker's success record was never written.
    a.save_device_attempt(idle.order, phase)
    before = lab.ca.read_bytes(), lab.config.read_bytes(), a.PASSWD.read_bytes()
    idle.reply['device_trust'], group = issued[0]
    for _ in range(2):
        a.synchronize()
        checks = idle.requests[-1]['checks']
        assert checks['device_gateway'] == 'error' and checks['device_activation_failed'] == idle.order['id']
        assert idle.connect() and not idle.connect(device_group=group)
    with pytest.raises(RuntimeError, match='interrupted'):
        a.synchronize(enable_devices=True)
    assert before == (lab.ca.read_bytes(), lab.config.read_bytes(), a.PASSWD.read_bytes())
    assert idle.restarts() == 1
    a.disable_device_login()
    a.synchronize(enable_devices=True)
    a.synchronize()
    assert idle.requests[-1]['checks']['device_gateway'] == 'ready'
    assert idle.connect() and idle.connect(device_group=group)


def test_node_cannot_activate_a_panel_password_store(idle, lab):
    a = idle.a
    initial = CONFIG.replace('/run/ocserv-node/ocpasswd', '/etc/ocserv/ocpasswd')
    lab.config.write_text(initial)
    a.synchronize()
    with pytest.raises(ValueError, match='password store'):
        a.activate_idle_device()
    assert not idle.restarts() and lab.config.read_text() == initial and not lab.ca.exists()
    assert a.device_attempt()['phase'] == 'failed' and idle.connect()
