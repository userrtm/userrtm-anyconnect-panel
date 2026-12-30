"""The local idle queue never talks to a real service or a customer."""
import fcntl
import json
import subprocess
import time
from types import SimpleNamespace

import pytest

from test_nodes import load, ROOT

JOB = '0f' * 16
RESTART = ('systemctl', 'restart', 'ocserv.service')
AUTH = 'auth = "plain[passwd=/etc/ocserv/ocpasswd]"\n'
HOOK = '/usr/local/sbin/ocserv-panel-traffic'
CONFIG = (AUTH + f'connect-script = {HOOK}\ndisconnect-script = {HOOK}\nmtu = 1320\n'
          + '# BEGIN UserrTM ingress vhosts\n[vhost:test.invalid]\n' + AUTH
          + '# END UserrTM ingress vhosts\n')


@pytest.fixture
def local(tmp_path):
    h = load('idle_hub99', ROOT / 'helper/ocserv-panel-helper')
    for key in ('META', 'CONFIG', 'CONFIG_LOCK', 'CUSTOMER_LOCK', 'NODES', 'PASSWD', 'DEVICE_GATE'):
        setattr(h, key, tmp_path / getattr(h, key).name)
    h.META.write_text(json.dumps({'users': {'sam': {'tunnel_all': True, 'nodes': ['x', 'y']}}}))
    h.PASSWD.write_text('sam:*:lab-only\n')
    h.CONFIG.write_text(CONFIG)
    h.TRAFFIC = tmp_path / 'traffic'
    h.TRAFFIC.write_text('TUNNEL_POLICY_VERSION = 1\nDEVICE_ADMISSION = 1\n')
    h.TRAFFIC.chmod(0o755)
    # The managed configuration contains production hook names; use a stub
    # executable in this fixture and test the version marker independently.
    h.tunnel_hook_ready = lambda: True
    h.calls = []
    h.job = {'id': JOB, 'expires': int(time.time()) + 600}
    h.active_local_activation = lambda key: key == JOB
    h.inventories = []
    h.launches = []
    h.fail = None

    def command(*args, **kwargs):
        h.calls.append(args)
        if args == h.fail:
            h.fail = None
            raise subprocess.CalledProcessError(1, args)
        if args == RESTART:
            with h.CUSTOMER_LOCK.open('a') as lock:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            with h.DEVICE_GATE.open('a') as gate:
                with pytest.raises(BlockingIOError):
                    fcntl.flock(gate, fcntl.LOCK_SH | fcntl.LOCK_NB)
        reply = h.inventories.pop(0) if args[0] == 'occtl' and h.inventories else '[]'
        return SimpleNamespace(returncode=0, stdout=reply)

    h.device_gateway_command = command
    h.run = lambda args, **kw: h.launches.append(args) or SimpleNamespace(returncode=0)
    return h


def test_local_start_uses_fixed_detached_unit_and_never_changes_settings(local):
    h = local
    assert h.start_local_activation(h.job) == 'started'
    assert h.launches == [['systemd-run', '--quiet', '--no-block', '--collect',
                           '--property=Restart=no', '--property=UMask=0077',
                           '--unit=userrtm-device-local', '/usr/local/sbin/ocserv-panel-helper',
                           '--device-idle', JOB]]
    assert h.CONFIG.read_text() == CONFIG
    assert h.calls == [('occtl', '--json', 'show', 'users')]


def test_local_only_once_preserves_credentials_and_assignments(local):
    h = local
    before = h.META.read_bytes(), h.PASSWD.read_bytes()
    assert h.run_local_activation(JOB) == 'ready'
    assert h.run_local_activation(JOB) == 'ready'
    assert h.start_local_activation(h.job) == 'ready'
    assert h.calls.count(RESTART) == 1 and not h.launches
    assert h._local_activation_marker().stat().st_mode & 0o777 == 0o600
    assert h._local_activation_marker().parent.stat().st_mode & 0o777 == 0o700
    assert h.CONFIG.read_text().count('enable-auth = "certificate"') == 2
    assert h.device_gateway_module()['prepare_config'](
        h.CONFIG.read_text(), h.CONFIG.parent / 'userrtm-devices', enabled=False) == CONFIG
    assert (h.META.read_bytes(), h.PASSWD.read_bytes()) == before


@pytest.mark.parametrize('bad', ['x', 'a' * 31, 'g' * 32, 'f' * 32, None, JOB + '\n', '-h'])
def test_local_invalid_or_replaced_request_never_launched(local, bad):
    h = local
    assert h.start_local_activation(dict(h.job, id=bad)) == 'cancelled'
    assert h.run_local_activation(bad) == 'cancelled'
    assert h.start_local_activation(dict(h.job, expires=0)) == 'cancelled'
    assert not h.launches and not h.calls


@pytest.mark.parametrize('raw', ['[{}]', 'null', 'true', '0', '{}', 'oops', ''])
def test_local_requires_exact_empty_list(local, raw):
    h = local
    h.inventories = [raw, raw]
    assert h.start_local_activation(h.job) in ('waiting', 'failed')
    assert h.run_local_activation(JOB) in ('waiting', 'failed')
    assert not h.launches and RESTART not in h.calls
    assert h.CONFIG.read_text() == CONFIG


@pytest.mark.parametrize('index', [1, 2, 3])
def test_local_new_session_before_restart_returns_to_queue(local, index):
    h = local
    h.inventories = ['[]'] * index + ['[{"id":123}]']
    assert h.run_local_activation(JOB) == 'waiting'
    assert RESTART not in h.calls and h.CONFIG.read_text() == CONFIG
    assert h.run_local_activation(JOB) == 'ready'
    assert h.calls.count(RESTART) == 1


def test_local_cancel_at_last_validation_restores_without_restart(local):
    h = local
    final = ('ocserv', '-t', '-c', str(h.CONFIG))
    h.active_local_activation = lambda key: key == JOB and final not in h.calls
    assert h.run_local_activation(JOB) == 'cancelled'
    assert final in h.calls and RESTART not in h.calls
    assert h.CONFIG.read_text() == CONFIG and not h.local_device_enabled()


@pytest.mark.parametrize('lock_name', ['CONFIG_LOCK', 'CUSTOMER_LOCK', 'DEVICE_GATE'])
def test_local_contention_defers(local, lock_name):
    h = local
    with getattr(h, lock_name).open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        assert h.run_local_activation(JOB) == 'waiting'
    assert h.local_activation_status(JOB) == 'waiting'
    assert RESTART not in h.calls and h.CONFIG.read_text() == CONFIG


@pytest.mark.parametrize('problem', ['restart', 'validate', 'custom', 'old-hook'])
def test_local_failed_request_has_no_restart_loop(local, problem):
    h = local
    if problem == 'restart':
        h.fail = RESTART
    if problem == 'validate':
        h.fail = ('ocserv', '-t', '-c', str(h.CONFIG))
    if problem == 'custom':
        h.CONFIG.write_text(CONFIG.replace(AUTH, 'auth = "pam"\n'))
    if problem == 'old-hook':
        h.TRAFFIC.write_text('TUNNEL_POLICY_VERSION = 1\n')
    original = h.CONFIG.read_bytes()
    if problem in ('old-hook', 'custom'):
        assert h.start_local_activation(h.job) == 'failed' and not h.launches
    assert h.run_local_activation(JOB) == 'failed'
    assert h.CONFIG.read_bytes() == original
    assert h.calls.count(RESTART) == (2 if problem == 'restart' else 0)  # includes rollback
    h.calls.clear()
    assert h.start_local_activation(h.job) == h.run_local_activation(JOB) == 'failed'
    assert not h.launches and not h.calls


def test_local_interrupted_update_does_not_race(local):
    h = local
    h.CONFIG.with_name('userrtm-panel-update-backup-pending.json').touch()
    assert h.start_local_activation(h.job) == h.run_local_activation(JOB) == 'waiting'
    assert not h.calls and not h.launches


def test_local_untrusted_attempt_file_is_rejected(local):
    h = local
    marker = h._local_activation_marker(create=True)
    marker.symlink_to(h.PASSWD)
    assert h.run_local_activation(JOB) == 'failed'
    assert h.PASSWD.read_text() == 'sam:*:lab-only\n'
    assert not h.calls


def test_local_staged_files_never_make_enrollment_ready(local):
    h = local
    command = h.device_gateway_command
    checks = []

    def observe(*args, **kwargs):
        result = command(*args, **kwargs)
        if 'enable-auth' in h.CONFIG.read_text():
            checks.append(args)
            assert not h.local_device_enabled()
            assert not h.device_readiness('sam', {'nodes': ['local']}, {'nodes': {}})[0]
        return result

    h.device_gateway_command = observe
    assert h.run_local_activation(JOB) == 'ready'
    assert RESTART in checks and checks[-1][0] == 'occtl'
    assert h.local_device_enabled()


@pytest.mark.parametrize('bad', ['partial', 'comment', 'empty', 'link', 'old-hook', 'started', 'failed'])
def test_local_unconfirmed_files_are_not_accepted_as_ready(local, bad):
    h = local
    assert h.run_local_activation(JOB) == 'ready'
    ca = h.CONFIG.parent / 'userrtm-devices' / 'device-ca.pem'
    if bad == 'partial':
        h.CONFIG.write_text(h.CONFIG.read_text().replace('enable-auth = "certificate"\n', '', 1))
    elif bad == 'comment':
        h.CONFIG.write_text(CONFIG + '# ca-cert = ' + str(ca) + '\n')
    elif bad == 'old-hook':
        h.TRAFFIC.write_text('TUNNEL_POLICY_VERSION = 1\n')
    elif bad == 'empty':
        ca.write_bytes(b'')
    elif bad == 'link':
        ca.unlink()
        ca.symlink_to(h.PASSWD)
    else:
        h._local_activation_record(JOB, bad)
        if bad == 'started':
            h._local_activation_marker().write_text(JOB + ' started 1')
    assert not h.local_device_enabled()
    assert h.local_activation_status(JOB) == 'failed'
    assert h.sync_local_devices() == 'off'
    if bad in ('started', 'failed'):
        new = '1' * 32
        h.active_local_activation = lambda key: key == new
        assert h.run_local_activation(new) == 'failed'
    assert h.calls.count(RESTART) == 1


@pytest.mark.parametrize('raw', ['x waiting 1', JOB + ' waiting never', JOB + ' broken 1', ''])
def test_local_corrupt_attempt_is_fail_closed(local, raw):
    h = local
    marker = h._local_activation_marker(create=True)
    marker.write_text(raw)
    marker.chmod(0o600)
    assert h.run_local_activation(JOB) == 'failed' and not h.calls


def test_local_registration_cannot_use_node_password_path(local):
    h = local
    text = CONFIG.replace('/etc/ocserv/ocpasswd', '/run/ocserv-node/ocpasswd')
    h.CONFIG.write_text(text)
    assert h.start_local_activation(h.job) == h.run_local_activation(JOB) == 'failed'
    assert h.CONFIG.read_text() == text and not h.launches and RESTART not in h.calls


def test_local_account_write_during_final_validation_defers_restart(local):
    h = local
    command = h.device_gateway_command
    with h.CUSTOMER_LOCK.open('a') as writer:
        def contend(*args, **kwargs):
            result = command(*args, **kwargs)
            if args == ('ocserv', '-t', '-c', str(h.CONFIG)):
                fcntl.flock(writer, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return result

        h.device_gateway_command = contend
        assert h.run_local_activation(JOB) == 'waiting'
        assert h.CONFIG.read_text() == CONFIG and RESTART not in h.calls
    h.device_gateway_command = command
    assert h.run_local_activation(JOB) == 'ready'
    assert h.calls.count(RESTART) == 1


@pytest.mark.parametrize('failures', [1, 3, 6])
def test_local_control_socket_and_rollback_are_verified_once(local, monkeypatch, failures):
    h = local
    command = h.device_gateway_command
    monkeypatch.setattr(h.time, 'sleep', lambda delay: None)
    probes = []

    def health(*args, **kwargs):
        result = command(*args, **kwargs)
        if args[0] == 'occtl' and RESTART in h.calls:
            probes.append(h.CONFIG.read_text())
            if len(probes) <= failures:
                if len(probes) % 2:
                    raise subprocess.TimeoutExpired(args, 1)
                result.stdout = '{}'
        return result

    h.device_gateway_command = health
    if failures == 1:
        assert h.run_local_activation(JOB) == 'ready'
        assert len(probes) == 2 and h.calls.count(RESTART) == 1
        assert h.local_device_enabled()
    else:
        assert h.run_local_activation(JOB) == 'failed'
        assert len(probes) == min(failures + 1, 6)
        assert probes[3] == h.CONFIG.read_text() == CONFIG
        assert not h.local_device_enabled() and h.calls.count(RESTART) == 2
        h.calls.clear()
        assert h.run_local_activation(JOB) == h.start_local_activation(h.job) == 'failed'
        assert not h.calls and not h.launches


def test_manual_recovery_after_failed_job_does_not_repeat_activation(local):
    h = local
    h.fail = ('ocserv', '-t', '-c', str(h.CONFIG))
    assert h.run_local_activation(JOB) == 'failed'
    assert h.sync_local_devices() == 'off'
    assert h.sync_local_devices('enable') == 'ready'
    assert h.local_device_enabled() and h.run_local_activation(JOB) == 'ready'
    assert h.calls.count(RESTART) == 1
    assert h.sync_local_devices('disable') == 'disabled'
    assert h.CONFIG.read_text() == CONFIG and not h.local_device_enabled()
    assert h.run_local_activation(JOB) == 'failed' and h.calls.count(RESTART) == 2
