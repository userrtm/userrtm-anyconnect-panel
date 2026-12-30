"""Synthetic Node certificate changes. No system service or external CA is used."""
import subprocess
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from test_gateway_reload import NAME, ROOT, certificate
from test_restore_integration import load_module


@pytest.fixture
def node(tmp_path):
    agent = load_module('g4_certificate', 'scripts/node-agent.py')
    agent.TRAFFIC = str(ROOT / 'helper/panel-traffic')
    agent.OCSERV = tmp_path / 'ocserv.conf'
    agent.prepare_runtime = Mock()
    previous = certificate(tmp_path / 'previous', NAME)
    issued = certificate(tmp_path / 'issued', NAME)
    agent.OCSERV.write_text(agent.initial_certificate_config(*previous, 443))
    agent.OCSERV.chmod(0o640)
    state = SimpleNamespace(active=False, boot='disabled', changes=[], fail='', fail_rollback='')
    agent.local_health = Mock(side_effect=RuntimeError('test health failure'))

    def command(tool, *args, check=True, **kwargs):
        if tool in ('openssl', 'ocserv'):
            return SimpleNamespace(returncode=0)
        assert tool == 'systemctl' and args[-1] == 'ocserv.service'
        op = args[0]
        if op == 'is-active':
            return SimpleNamespace(returncode=0 if state.active else 3)
        if op == 'show':
            field = args[2]
            value = {'ActiveState': 'active' if state.active else 'inactive', 'UnitFileState': state.boot}[field]
            return SimpleNamespace(returncode=0, stdout=value + '\n')
        state.changes.append(op)
        if op == state.fail_rollback:
            if check:
                raise subprocess.CalledProcessError(1, args)
            return SimpleNamespace(returncode=1)
        if op == 'enable':
            state.boot = 'enabled'
        elif op == 'disable':
            state.boot = 'disabled'
            if '--now' in args:
                state.active = False
        elif op in ('stop', 'start'):
            state.active = op == 'start'
        else:
            assert op == 'kill' and '--signal=HUP' in args and '--kill-who=main' in args
        if op == state.fail:
            # Even a timed-out start/enable can have changed systemd state.
            raise subprocess.TimeoutExpired(args, 1)
        return SimpleNamespace(returncode=0)

    agent.command = command
    return agent, state, issued, previous


@pytest.mark.parametrize('active', [False, True])
@pytest.mark.parametrize('boot', ['enabled', 'disabled'])
def test_health_failure_preserves_activity_boot_and_files_independently(node, active, boot):
    agent, state, issued, previous = node
    state.active, state.boot = active, boot
    files = [agent.OCSERV, *previous, *issued]
    before = [(path.read_bytes(), path.stat().st_mode) for path in files]
    with pytest.raises(RuntimeError, match='test health failure'):
        agent.certificate({'host': NAME, 'port': 443}, issued)
    assert (state.active, state.boot) == (active, boot)
    assert [(path.read_bytes(), path.stat().st_mode) for path in files] == before
    if active:
        assert state.changes == ['kill', 'kill']
    elif boot == 'enabled':
        assert state.changes == ['start', 'stop']
    else:
        assert state.changes == ['enable', 'start', 'stop', 'disable']


@pytest.mark.parametrize('boot, failure', [('enabled', 'start'), ('disabled', 'start'), ('disabled', 'enable')])
def test_initial_issuance_failure_removes_candidate_even_after_partial_systemd_change(node, boot, failure):
    agent, state, issued, _ = node
    agent.OCSERV.unlink()
    state.boot, state.fail = boot, failure
    with pytest.raises(subprocess.TimeoutExpired):
        agent.certificate({'host': NAME, 'port': 443}, issued)
    assert not agent.OCSERV.exists()
    assert not state.active and state.boot == boot
    agent.local_health.assert_not_called()


@pytest.mark.parametrize('boot', ['masked', 'enabled-runtime', 'static', ''])
def test_unrestorable_boot_state_blocks_stopped_service_change(node, boot):
    agent, state, issued, _ = node
    state.boot = boot
    before = agent.OCSERV.read_bytes()
    with pytest.raises(RuntimeError, match='state'):
        agent.certificate({'host': NAME, 'port': 443}, issued)
    assert agent.OCSERV.read_bytes() == before and not state.changes
    agent.local_health.assert_not_called()


def test_reload_failure_recovers_stopped_daemon_with_old_configuration(node):
    agent, state, issued, _ = node
    state.active = True
    before = agent.OCSERV.read_bytes()

    def lost_service(_):
        state.active = False
        raise RuntimeError('daemon exited')

    agent.local_health.side_effect = lost_service
    with pytest.raises(RuntimeError, match='daemon exited'):
        agent.certificate({'host': NAME, 'port': 443}, issued)
    assert agent.OCSERV.read_bytes() == before
    assert state.active and state.boot == 'disabled'
    assert state.changes == ['kill', 'start']


def test_unexpected_error_during_health_check_still_restores_configuration(node):
    agent, state, issued, _ = node
    state.boot = 'enabled'
    before = agent.OCSERV.read_bytes()
    agent.local_health.side_effect = KeyError('incomplete health report')
    with pytest.raises(KeyError):
        agent.certificate({'host': NAME, 'port': 443}, issued)
    assert not state.active and state.boot == 'enabled'
    assert agent.OCSERV.read_bytes() == before


def test_stopped_enabled_success_does_not_change_boot_policy(node):
    agent, state, issued, _ = node
    state.boot = 'enabled'
    agent.local_health = Mock(return_value={'vpn_ready': True})
    agent.certificate({'host': NAME, 'port': 443}, issued)
    assert state.active and state.boot == 'enabled'
    assert state.changes == ['start']


@pytest.mark.parametrize('failure', ['stop', 'disable', 'kill'])
def test_rollback_command_failure_is_reported_and_independent_steps_still_run(node, failure):
    agent, state, issued, _ = node
    state.active = failure == 'kill'
    before = agent.OCSERV.read_bytes()
    agent.local_health.side_effect = lambda _: fail_health(state, failure)
    with pytest.raises(RuntimeError, match='rollback'):
        agent.certificate({'host': NAME, 'port': 443}, issued)
    assert agent.OCSERV.read_bytes() == before
    if failure == 'stop':
        assert state.boot == 'disabled'
    if failure == 'disable':
        assert not state.active


def fail_health(state, failure):
    state.fail_rollback = failure
    raise RuntimeError('test health failure')
