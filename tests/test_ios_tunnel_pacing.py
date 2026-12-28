"""Private fixture accounts only. No command acts on the host network."""
import fcntl
import sqlite3
import time
import struct
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from test_restore_integration import installed, load_module
from test_flow66 import probe


@pytest.fixture
def api():
    return load_module('pacing', 'scripts/ios-tunnel-pacing.py')


@pytest.fixture
def account(api, probe, tmp_path):
    p = probe
    h = p.h
    h.time.time = lambda: 1800000001
    h.time.strptime = time.strptime
    row = p.rows[2]
    for other in p.rows:
        if other is not row:
            other["Username"] = "control"
    row.update({'Device Type': 'iPhone17,1', 'Device Platform': 'apple-ios', 'vhost': p.names[2]})
    row['raw_connected_at'] = 1750000000
    h.save_meta({'tunnel_policy': {'managed': p.names}, 'users': {
        'alice': {'tunnel': p.names[2], 'profile_token': 'A' * 43}}})
    traffic = load_module('trial_traffic', 'helper/panel-traffic')
    traffic.DB = tmp_path / 'empty.db'
    return SimpleNamespace(h=h, p=p, row=row, key=p.names[2], traffic=traffic,
                           select=lambda: api.select_target(vars(h), vars(traffic), 'alice'))


def test_select_valid_tunnel_only(account):
    target, key, token = account.select()
    assert target == ('vpns2', '192.168.10.12', 1262, 12, '102', '1750000000', '10.78.0.4', 'dtls')
    assert key == account.key and token == 'A'*43
    account.row.pop('Device Platform')
    assert account.select()[0] == target


@pytest.mark.parametrize('bad', ['ios_missing','other_os','tcp','unassigned','expired','revoked',
                                  'node','local','unverified','two','user_changed','vhost','removing',
                                  'wrong_device','unknown_address','stale','worker_race','no_token'])
def test_reject_ambiguous_or_unrelated_target(account, bad):
    a = account
    row, h = a.row, a.h
    meta, gates = h.load_meta(), h.load_tunnels()
    record, gate = meta['users']['alice'], gates['gateways'][a.key]
    if bad == 'ios_missing':
        row.pop('Device Type')
    elif bad == 'other_os':
        row['Device Platform'] = 'Android'
    elif bad == 'tcp':
        row['DTLS cipher'] = '(no dtls)'
    elif bad == 'unassigned':
        record['tunnel'] = a.p.names[0]
    elif bad == 'expired':
        record['expires_at'] = 10
    elif bad == 'revoked':
        record['status'] = 'disabled'
    elif bad == 'node':
        gate['applied']['target'] = '1'*24
    elif bad == 'local':
        row['IP'] = '192.0.2.4'
    elif bad == 'unverified':
        gate['hub_key'] = ''
    elif bad == 'two':
        a.p.rows.append(dict(row))
    elif bad == 'user_changed':
        row['Username'] = 'bob'
    elif bad == 'vhost':
        row['vhost'] = a.p.names[1]
    elif bad == 'removing':
        gate['removing'] = True
    elif bad == 'wrong_device':
        row['Device'] = 'eth0'
    elif bad == 'unknown_address':
        del row['IP']
    elif bad == 'stale':
        gate['registered_at'] = row['raw_connected_at'] + 100
    elif bad == 'worker_race':
        h.read_tunnel_sessions = Mock(side_effect=[[row], [dict(row, ID=3849)]])
    elif bad == 'no_token':
        record.pop('profile_token')
    h.save_meta(meta)
    h.save_tunnels(gates)
    with pytest.raises((ValueError, RuntimeError)):
        a.select()


@pytest.mark.parametrize('bad', [0, -5, True, 51, 3.9, '20', 65536])
def test_bounded_rates_and_handles(api, bad):
    with pytest.raises(ValueError):
        api.add_pacing(12, 4242, bad)
    with pytest.raises(ValueError):
        api.packet(12, bad if bad != 51 else 0xff00)


def test_packet_binds_kernel_identity_and_exclusive_flag(api):
    for rate, op in [(8, 36), (None, 37)]:
        data = api.packet(17, 0x92ad, rate)
        size, typ, flags, seq, pid = struct.unpack_from('=IHHII', data)
        assert size == len(data) and typ == op and seq == 1 and not pid
        assert flags == (0x605 if rate else 5)
        assert struct.unpack_from('=BxxxiIII', data, 16) == (0, 17, 0x92ad0000, 0xffffffff, 0)
        assert b'fq\0' in data and b'vpns' not in data


def test_update_lock_respected(api, tmp_path):
    api.UPDATE = tmp_path / 'updater'
    api.update_idle()
    assert not api.UPDATE.exists()
    with api.UPDATE.open('wb') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        with pytest.raises(api.Stop):
            api.update_idle()
    api.update_idle()


def test_timer_request_is_specific_and_private(api):
    run = Mock(return_value=SimpleNamespace(returncode=0))
    api.subprocess = SimpleNamespace(run=run)
    unit = api.arm_cleanup(7, 0x1234, 180)
    args = run.call_args.args[0]
    assert '--unit='+unit in args and '--on-active=195s' in args
    assert args[-1] == api.packet(7, 0x1234).hex()
    assert 'alice' not in str(args) and 'vpns' not in str(args)
    run.return_value.returncode = 1
    with pytest.raises(api.Stop):
        api.arm_cleanup(7, 0x1234, 180)


@pytest.fixture
def trial(api, account):
    api.update_idle = Mock()
    api.ephemeral_tun = Mock()
    api.secrets = SimpleNamespace(randbelow=lambda _: 0x30)
    api.same_device = Mock(return_value=True)
    state = SimpleNamespace(before={'kind':'fq_codel','handle':'0:','root':True},
                            during={'kind':'fq','handle':'1030:','root':True,
                                    'options':{'maxrate':1000000}}, identity=account.select())
    state.queue = state.before
    api.queues = lambda dev: [state.queue]
    api.add_pacing = Mock(side_effect=lambda *a: setattr(state, 'queue', state.during))
    api.del_pacing = Mock(side_effect=lambda *a: setattr(state, 'queue', state.before))
    api.arm_cleanup = Mock(return_value='unit')
    api.disarm = Mock()
    api.observe = Mock()
    state.current = Mock(return_value=state.identity)
    state.run = lambda: api.trial({}, state.current, state.identity, 180, 8)
    return state


def test_controlled_trial_private_output_and_cleanup(api, trial, capsys):
    trial.run()
    api.arm_cleanup.assert_called_once_with(12, 0x1030, 180)
    api.add_pacing.assert_called_once_with(12, 0x1030, 8)
    api.del_pacing.assert_called_once_with(12, 0x1030)
    api.disarm.assert_called_once_with('unit')
    assert trial.queue is trial.before and api.observe.call_count == 2
    output = capsys.readouterr().out
    for private in ['alice', 'A'*43, 'vpns', '10.78', '192.168', 'example.test']:
        assert private not in output


@pytest.mark.parametrize('condition', ['interrupt','operator','drops','backlog','missing_rate',
                                      'reconnect','queue_read_error','updater','wrong_rate','missing_interface'])
def test_rollback_on_early_stop_or_session_change(api, trial, condition):
    if condition == 'interrupt':
        api.observe.side_effect = [None, KeyboardInterrupt()]
    elif condition == 'operator':
        trial.during['handle'] = 'face:'
    elif condition == 'drops':
        trial.during['drops'] = 3
    elif condition == 'backlog':
        trial.during['qlen'] = 80
    elif condition == 'missing_rate':
        del trial.during['options']['maxrate']
    elif condition == 'reconnect':
        trial.current.side_effect = [trial.identity, None]
    elif condition == 'queue_read_error':
        api.observe.side_effect = [None, OSError()]
    elif condition == 'updater':
        api.update_idle.side_effect = [None, api.Stop('update')]
    elif condition == 'wrong_rate':
        trial.during['options']['maxrate'] = 99999
    elif condition == 'missing_interface':
        api.same_device.side_effect = [True, False, False]
    with pytest.raises((api.Stop, KeyboardInterrupt, KeyError, OSError)):
        trial.run()
    if condition in ('operator', 'missing_interface'):
        api.del_pacing.assert_not_called()
    else:
        api.del_pacing.assert_called_once_with(12, 0x1030)
    if condition == 'operator':
        api.disarm.assert_not_called()


@pytest.mark.parametrize('condition', ['timer','existing','backlog','reassignment','stale','inactive'])
def test_no_mutation_on_failed_preflight(api, trial, condition):
    if condition == 'timer':
        api.arm_cleanup.side_effect = api.Stop('timer')
    elif condition == 'existing':
        trial.before['handle'] = '1:'
    elif condition == 'backlog':
        trial.before['backlog'] = 625
    elif condition == 'reassignment':
        trial.current.return_value = None
    elif condition == 'stale':
        api.same_device.return_value = False
    elif condition == 'inactive':
        api.update_idle.side_effect = api.Stop('update')
    with pytest.raises(api.Stop):
        trial.run()
    api.add_pacing.assert_not_called()
    api.del_pacing.assert_not_called()


def test_verify_start_time_and_hook_attribution(account):
    account.row['raw_connected_at'] = None
    account.row['Connected at'] = '2025-11-30 15:10'
    account.traffic.session_detail = Mock(wraps=account.traffic.session_detail)
    assert account.select()[0][5] == '2025-11-30 15:10'
    sample, active = account.traffic.session_detail.call_args.args
    assert 'Connected at' not in sample and active == {}
    account.row['raw_connected_at'] = 9999999999
    with pytest.raises(RuntimeError):
        account.select()


def test_never_clean_a_foreign_queue_on_explicit_add_denial(api, trial):
    def raced(*_):
        trial.queue = trial.during
        raise FileExistsError(17, 'foreign')
    api.add_pacing.side_effect = raced
    with pytest.raises(FileExistsError):
        trial.run()
    api.del_pacing.assert_not_called()
    api.disarm.assert_called_once_with('unit')


def test_uncertain_ack_recovers_by_handle(api, trial):
    def lost(*_):
        trial.queue = trial.during
        raise TimeoutError('no acknowledgement')
    api.add_pacing.side_effect = lost
    with pytest.raises(TimeoutError):
        trial.run()
    api.del_pacing.assert_called_once_with(12, 0x1030)
    api.disarm.assert_called_once_with('unit')


def test_independent_expiry_kept_if_remove_fails(api, trial):
    api.del_pacing.side_effect = OSError('fixture')
    with pytest.raises(api.Stop, match='zamanlayıcısı'):
        trial.run()
    api.disarm.assert_not_called()


def test_observation_uses_counters_not_video_claims(api, account, capsys):
    identity = account.select()
    clock = [0.0]
    api.time = SimpleNamespace(monotonic=lambda: clock[0],
                               sleep=lambda n: clock.__setitem__(0, clock[0]+n))
    api.same_device = lambda *a: True
    api.update_idle = Mock()
    hub = dict(probe_tun_bytes=lambda _: (clock[0]*125000, 20),
               probe_echo=Mock(return_value=dict(sent=5, received=5, latency_ms=156.2, jitter_ms=33.1)))
    api.observe(hub, identity, lambda: identity, 15)
    log = capsys.readouterr().out
    assert '156.2 ms' in log and '33.1 ms' in log and '1.00 Mbit/sn' in log
    assert 'alice' not in log and 'TikTok' not in log
    hub['probe_tun_bytes'] = Mock(side_effect=[(9876, 90), (42, 91)])
    with pytest.raises(api.Stop):
        api.observe(hub, identity, lambda: identity, 15)


def test_occtl_16_with_real_device_record_and_stale_record(account):
    row = account.row
    del row['Device Type'], row['Device Platform']
    row['Remote IP'] = row.pop('IP')
    row['Last connected at'] = '2025-06-15 17:06'
    row['User-Agent'] = 'Cisco Secure Client'
    with sqlite3.connect(account.traffic.DB) as db:
        db.execute('CREATE TABLE active_devices(username TEXT, session_id TEXT, connected_at INT, '
                   'model TEXT, platform TEXT, agent TEXT)')
        db.execute('INSERT INTO active_devices VALUES(?,?,?,?,?,?)',
                   ('alice', '102', row['raw_connected_at'], 'iPhone17,1', 'apple-ios', ''))
        db.commit()
        assert account.select()[0][0] == 'vpns2'
        db.execute('UPDATE active_devices SET connected_at=connected_at-60')
        db.commit()
        with pytest.raises(RuntimeError):
            account.select()


@pytest.mark.parametrize('bits,valid', [('0x1001', True), ('0x1801', False), ('0x1002', False)])
def test_require_nonpersistent_tun(api, bits, valid, tmp_path):
    api.same_device = Mock(return_value=True)
    (tmp_path/'vpns2').mkdir()
    (tmp_path/'vpns2'/'tun_flags').write_text(bits)
    api.Path = lambda _: tmp_path
    if valid:
        api.ephemeral_tun('vpns2', 12)
    else:
        with pytest.raises(api.Stop):
            api.ephemeral_tun('vpns2', 12)
