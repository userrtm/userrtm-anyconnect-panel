"""Optional Tiran DNS ACLs and the lifecycle of an enrolled peer."""
import json

import pytest

from test_yt_exit import WG, config, ex, host, peer


@pytest.fixture
def pilot(tmp_path, monkeypatch):
    path = tmp_path / 'pilot.json'
    monkeypatch.setitem(ex, 'PILOT', path)
    path.write_text(json.dumps(dict(exit_id=config()['exit_id'], peer_key=peer(2)['public_key'],
                                    ip=peer(2)['ip'])))
    path.chmod(0o600)
    return path


def nft_writes(host):
    return [data for args, data in host.commands if args == ('nft', '-f', '-')]


def test_only_matching_peer_on_private_port_and_recover_after_removal(host, pilot):
    engine = ex['Network'](config(peer(2), peer(3)), host.wg_key)
    engine.start()
    table = engine.state['table']
    rules, = nft_writes(host)
    assert f'add element inet {table} dns4 {{ 10.244.231.2 }}' in rules
    assert rules.index('@dns4') < rules.index(f'iifname "{WG}" drop')
    for proto in ('udp', 'tcp'):
        dest = f'ip daddr 10.244.231.1 {proto} dport 30553'
        permit = f'iifname "{WG}" ip saddr @dns4 {dest} counter name "from_de" meta mark set {ex["MARK"]} accept'
        assert rules.index(permit) < rules.index(f'iifname != "lo" {dest} drop')
        assert (('INPUT', '-i', WG, '-s', '10.244.231.2', '-d', '10.244.231.1', '-p', proto,
                 '--dport', '30553', '-m', 'mark', '--mark', ex['MARK'], '-m', 'comment',
                 '--comment', table, '-j', 'ACCEPT') in host.access)
    commands = [args[:3] for args, _ in host.commands]
    assert commands.index(('nft', '-f', '-')) < commands.index(('ip', '-4', 'addr'))
    # The recovery journal must suffice even after the pilot has been removed.
    pilot.unlink()
    ex['cleanup']()
    host.clean()
    ex['Network'](config(peer(2)), host.wg_key).start()
    assert 'dns4 { 10.244.231.2 }' not in nft_writes(host)[-1]
    assert 'ip daddr 10.244.231.1 udp dport 30553 drop' in nft_writes(host)[-1]
    assert len(host.access) == 2
    ex['cleanup']()
    host.clean()


@pytest.mark.parametrize('change', [
    {'ip': '10.244.231.1'}, {'ip': '10.244.231.255'}, {'ip': '8.8.8.8'},
    {'peer_key': 'A'*43+'='}, {'exit_id': 'b'*24}, {'injected': True},
    'permissions', 'symlink', 'malformed',
])
def test_bad_pilot_keeps_guard_and_normal_tunnel(host, pilot, change):
    if change == 'permissions':
        pilot.chmod(0o644)
    elif change == 'symlink':
        pilot.symlink_to(pilot.rename(pilot.with_suffix('.orig')))
    elif change == 'malformed':
        pilot.write_text('{')
    else:
        pilot.write_text(json.dumps({**json.loads(pilot.read_text()), **change}))
    engine = ex['Network'](config(peer(2)), host.wg_key)
    engine.start()
    rules, = nft_writes(host)
    assert 'iifname != "lo" ip daddr 10.244.231.1 udp dport 30553 drop' in rules
    assert f'add element inet {engine.state["table"]} dns4' not in rules
    assert len(host.access) == 2 and engine.tick()['state'] == 'ready'
    engine.close()
    host.clean()


@pytest.mark.parametrize('replacement', [
    [], [peer(3)], [dict(peer(3), ip=peer(2)['ip'])], [dict(peer(2), ip=peer(3)['ip'])],
])
def test_dns_permission_revoked_before_reassigning_tunnel(host, pilot, replacement):
    engine = ex['Network'](config(peer(2)), host.wg_key)
    engine.start()
    table = engine.state['table']
    host.commands.clear()
    engine.reconfigure(config(*replacement))
    writes = nft_writes(host)
    assert writes[0] == f'flush set inet {table} dns4\n'
    assert f'add element inet {table} dns4' not in writes[-1]
    assert host.commands.index((('nft', '-f', '-'), writes[0])) < next(
        i for i, (args, _) in enumerate(host.commands) if args[:2] == ('wg', 'set'))
    engine.reconfigure(config(peer(2)))
    assert f'add element inet {table} dns4 {{ 10.244.231.2 }}' in nft_writes(host)[-1]
    engine.close()
    host.clean()


def test_reconfigure_restores_dns_if_wg_sync_fails(host, pilot):
    engine = ex['Network'](config(peer(2)), host.wg_key)
    engine.start()
    host.fail_once = ('wg', 'set', WG, 'peer')
    with pytest.raises(RuntimeError, match='simulated'):
        engine.reconfigure(config(peer(3)))
    assert f'add element inet {engine.state["table"]} dns4 {{ 10.244.231.2 }}' in nft_writes(host)[-1]
    assert host.peers == {peer(2)['public_key']: '10.244.231.2/32'}
    engine.close()
    host.clean()


def test_corrupt_recovery_record_rejected_before_host_commands(host):
    ex['journal'](dict(table='userrtm_yt_al_' + '1'*16, port=51986, wan='eth0', ifindex=3, guard=True,
                       dns_ip='0.0.0.0/0'))
    with pytest.raises(ValueError):
        ex['cleanup']()
    assert not host.commands
