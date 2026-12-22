"""Exercise the temporary hub MSS rule without invoking nft or touching host networking."""
import re
import subprocess
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from test_gateway_reload import load


PEER = '10.78.0.17'
CHECK = ('nft', '-c', '-f', '-')
APPLY = ('nft', '-f', '-')


def no_table(*args, check=True, data=None):
    assert args[0] == 'nft'
    if 'list' in args:
        assert data is None
        missing = 'table' in args
        if missing and check:
            raise subprocess.CalledProcessError(1, args)
        return SimpleNamespace(returncode=int(missing), stdout='')
    assert args in (CHECK, APPLY) and data
    return SimpleNamespace(returncode=0, stdout='')


@pytest.fixture
def trial():
    h = load('scripts/gateway-recovery.py', 'set_trial')
    h['command'] = Mock(side_effect=no_table)
    return h


BAD_PEERS = (
    '10.78.0.0', '10.78.0.1', '10.78.0.255', '10.78.1.2', '203.0.113.1',
    '::ffff:10.78.0.2', '10.78.0.2/32', '10.78.0.2\n', '10.78.0.2; flush ruleset',
    None, 0x0a4e0002,
)
BAD_PORTS = (-1, 0, 80, 18080, 65536, True, 443.0, '443', None)


@pytest.mark.parametrize('peer,port', [(peer, 443) for peer in BAD_PEERS] + [(PEER, port) for port in BAD_PORTS])
def test_invalid_target_never_reaches_nft(trial, peer, port):
    with pytest.raises(ValueError):
        trial['set_trial'](peer, port, 60)
    with pytest.raises(ValueError):
        trial['active_trial'](peer, port)
    with pytest.raises(ValueError):
        trial['remove_trial'](peer, port)
    trial['command'].assert_not_called()


@pytest.mark.parametrize('seconds', [-1, 0, 601, True, 5.0, '60', None])
def test_trial_must_expire_within_ten_minutes(trial, seconds):
    with pytest.raises(ValueError):
        trial['set_trial'](PEER, 443, seconds)
    trial['command'].assert_not_called()


def test_repeated_removal_of_absent_trial_is_read_only(trial):
    assert not trial['active_trial'](PEER, 443)
    trial['remove_trial'](PEER, 443)
    trial['remove_trial'](PEER, 443)
    assert all('list' in call.args for call in trial['command'].call_args_list)


@pytest.mark.parametrize('peer,port,seconds', [
    ('10.78.0.2', 1, 1), (PEER, 8443, 125), ('10.78.0.254', 65535, 600),
])
def test_checked_transaction_only_changes_new_tcp_connections_for_selected_gateway(trial, peer, port, seconds):
    trial['set_trial'](peer, port, seconds)
    writes = [call for call in trial['command'].call_args_list if 'list' not in call.args]
    assert [call.args for call in writes] == [CHECK, APPLY]
    rules = writes[0].kwargs['data']
    assert writes[1].kwargs['data'] == rules
    assert 'type ipv4_addr; flags timeout;' in rules
    assert f'affected {{ {peer} timeout {seconds}s }}' in rules
    assert set(re.findall(r'\b10\.78\.0\.\d+\b', rules)) - {'10.78.0.1'} == {peer}
    assert 'flush ruleset' not in rules and 'udp' not in rules
    changes = [line for line in rules.splitlines() if line.startswith('add rule ')]
    assert len(changes) == 2
    for interface, address, service in [('iifname', 'saddr @affected ip daddr 10.78.0.1', 'dport'),
                                        ('oifname', 'saddr 10.78.0.1 ip daddr @affected', 'sport')]:
        line, = [line for line in changes if interface in line]
        assert f'{interface} "userrtm-hub"' in line and f'ip {address} ' in line
        assert re.search(rf'tcp {service} {port}\b', line)
        assert 'tcp flags & syn == syn' in line
        assert 'maxseg size > 1160' in line and 'maxseg size set 1160' in line


def test_failed_preflight_does_not_apply_partial_changes(trial):
    def reject(*args, check=True, data=None):
        if args == CHECK:
            raise subprocess.CalledProcessError(1, args)
        return no_table(*args, check=check, data=data)

    trial['command'].side_effect = reject
    with pytest.raises(subprocess.CalledProcessError):
        trial['set_trial'](PEER, 443, 60)
    assert [call.args for call in trial['command'].call_args_list if 'list' not in call.args] == [CHECK]


@pytest.mark.parametrize('listing', [
    None, 'table ip userrtm_trial_17_443 {}',
    'comment "userrtm-trial-v1/10.78.0.18/443"',
    'comment "userrtm-trial-v1/10.78.0.17/4430"',
])
def test_unknown_or_unreadable_table_is_never_replaced_or_deleted(trial, listing):
    def foreign(*args, check=True, data=None):
        assert 'list' in args and data is None
        if 'tables' in args:
            return SimpleNamespace(returncode=0, stdout='table ip userrtm_trial_17_443\n')
        return SimpleNamespace(returncode=int(listing is None), stdout=listing or '')

    trial['command'].side_effect = foreign
    with pytest.raises(ValueError):
        trial['set_trial'](PEER, 443, 60)
    with pytest.raises(ValueError):
        trial['remove_trial'](PEER, 443)
    with pytest.raises(ValueError):
        trial['active_trial'](PEER, 443)


def test_active_trial_is_not_extended_and_expired_table_can_be_reused_then_removed(trial):
    table = 'userrtm_trial_17_443'
    remove = f'delete table ip {table}\n'
    listing = ''
    active = False
    applied = []

    def nft(*args, check=True, data=None):
        nonlocal listing, active
        if listing and 'list' in args:
            assert args[-1] == table
            return SimpleNamespace(returncode=0, stdout=listing)
        if 'get' in args:
            assert args == ('nft', 'get', 'element', 'ip', table, 'affected', '{', PEER, '}')
            return SimpleNamespace(returncode=int(not active), stdout='')
        if args == APPLY:
            applied.append(data)
            listing = '' if data == remove else data
            active = bool(listing)
        return no_table(*args, check=check, data=data)

    trial['command'].side_effect = nft
    trial['set_trial'](PEER, 443, 60)
    assert trial['active_trial'](PEER, 443)
    with pytest.raises(ValueError):
        trial['set_trial'](PEER, 443, 600)
    assert len(applied) == 1
    # The kernel ages out the set element independently of the SSH process.
    active = False
    assert not trial['active_trial'](PEER, 443)
    trial['set_trial'](PEER, 443, 30)
    assert applied[1].startswith(remove + f'create table ip {table}\n')
    assert trial['active_trial'](PEER, 443)
    trial['remove_trial'](PEER, 443)
    trial['remove_trial'](PEER, 443)
    assert not trial['active_trial'](PEER, 443)
    assert len(applied) == 3 and applied[-1] == remove
    assert [call.kwargs['data'] for call in trial['command'].call_args_list if call.args == CHECK] == applied
