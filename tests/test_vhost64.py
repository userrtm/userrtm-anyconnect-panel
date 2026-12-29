"""ocserv 1.3.0 to 1.6.1 migration of five managed SNI entries, without a daemon."""
from pathlib import Path
import runpy
import subprocess
from unittest.mock import Mock, call

import pytest

HUB = Path(__file__).resolve().parents[1] / 'scripts/tunnel-hub.py'
DOMAINS = {f'entry{i}.example.test' for i in range(1, 6)}
FIFTH = 'entry5.example.test'
GLOBAL = '''tcp-port = 443
udp-port = 444
server-cert = /primary/fullchain.pem
server-key = /primary/privkey.pem
auth = "certificate"
auth = "pam"
enable-auth = "gssapi"
acct = "radius[config=/etc/radius.conf]"
select-group = members[All members]
select-group = guests[Guest access]
config-per-user = /etc/ocserv/users
connect-script = /opt/hook
disconnect-script = /opt/hook
ipv4-network = 192.0.2.0/24
dns = 192.0.2.1
dns = 192.0.2.2
nbns = 192.0.2.3
split-dns = a.example.test
split-dns = b.example.test
route = 10.1.0.0/16
route = 10.2.0.0/16
no-route = 10.1.1.0/24
no-route = 10.1.2.0/24
'''


@pytest.fixture
def hub(tmp_path):
    module = runpy.run_path(str(HUB))['vhost_config'].__globals__
    module['LE'] = tmp_path
    return module


@pytest.mark.parametrize('stdout,stderr,legacy', [
    ('OpenConnect VPN Server 1.3.0', '', True),
    ('ocserv 1.4.0-1', '', True),
    ('ocserv 1.4.1', '', False),
    ('', 'notice\nOpenConnect VPN Server 1.6.1', False),
    ('  ocserv v1.6.1+build', '', False),
    ('unrecognized 1.6.1', '', True),
])
def test_version_scoped_listener(hub, stdout, stderr, legacy):
    hub['command'] = Mock(return_value=subprocess.CompletedProcess([], 0, stdout, stderr))
    assert hub['legacy_vhost_udp']() is legacy
    result = hub['vhost_config'](GLOBAL, DOMAINS, copy_legacy_udp=legacy)
    assert result.count('udp-port = 444\n') == (6 if legacy else 1)
    assert result.count('tcp-port = 443\n') == 1
    for script in ('connect-script', 'disconnect-script'):
        assert result.splitlines().count(f'{script} = /opt/hook') == 1


def test_failed_version_check_never_migrates_udp(hub):
    hub['command'] = Mock(return_value=subprocess.CompletedProcess([], 1, 'ocserv 1.6.1', 'error'))
    assert hub['legacy_vhost_udp']()


@pytest.mark.parametrize('output', ['unknown', 'ocserv 1.1.3', 'OpenConnect VPN Server 1.6.1'])
def test_mounted_version_is_required_before_provisioning(hub, output):
    binary = '/opt/userrtm-ocserv/1.6.1/sbin/ocserv'
    hub['command'] = Mock(return_value=subprocess.CompletedProcess([], 0, output, ''))
    if output == 'unknown':
        with pytest.raises(RuntimeError, match='version'):
            hub['legacy_vhost_udp'](binary)
    else:
        assert hub['legacy_vhost_udp'](binary) == ('1.1.3' in output)
    hub['command'].assert_called_once_with(binary, '--version', check=False, timeout=5)


@pytest.mark.parametrize('changed', [True, False])
def test_jammy_new_tunnel_validates_both_configs_with_active_engine(hub, setup, changed):
    config, helper, _ = setup
    original = config.read_bytes()
    engine = ('/opt/userrtm-ocserv/1.6.1/sbin/ocserv', '42', 'a' * 32, (1, 2, 3, 4))
    hub['vhost_daemon'] = Mock(side_effect=[engine, None if changed else engine])
    hub['legacy_vhost_udp'] = Mock(return_value=False)
    checked = []

    def check(path, *, binary):
        assert binary == engine[0]
        assert path.read_text().count('udp-port = 444') == 1
        checked.append(path)

    helper['config_check'] = check
    domains = DOMAINS | {'new.example.test'}
    if changed:
        with pytest.raises(RuntimeError, match='changed during validation'):
            hub['reconcile_vhosts'](helper, domains)
        assert config.read_bytes() == original
        assert not any(c.args[1] == 'kill' for c in hub['command'].call_args_list)
    else:
        assert hub['reconcile_vhosts'](helper, domains)
        assert config.read_text().count('udp-port = 444') == 1
    assert len(checked) == 2
    hub['legacy_vhost_udp'].assert_called_once_with(engine[0])


def section(text, name):
    return text.split(f'[vhost:{name}]\n', 1)[1].split('server-cert = ', 1)[0]


def test_five_hosts_replace_lists_and_keep_accounting(hub):
    render = hub['vhost_config']
    old = render(GLOBAL, DOMAINS, copy_legacy_udp=True)
    old_fifth = section(old, FIFTH)
    custom = old_fifth.replace('dns = 192.0.2.1\ndns = 192.0.2.2', 'dns = 192.0.2.99')
    custom = custom.replace('10.2.0.0/16', '10.5.0.0/16').replace('192.0.2.3', '192.0.2.55')
    custom = custom.replace('auth = "pam"', 'auth = "plain"').replace('acct = "radius[config=/etc/radius.conf]"', '')
    old = old.replace(f'[vhost:{FIFTH}]\n' + old_fifth, f'[vhost:{FIFTH}]\n' + custom)
    # Change shared defaults in the same migration. Only previous copies follow.
    old = old.replace('192.0.2.2', '192.0.2.22', 1).replace('10.2.0.0/16', '10.3.0.0/16', 1)
    current = render(old, DOMAINS)
    assert render(current, DOMAINS) == current
    assert current.count('udp-port = ') == 1
    for name in DOMAINS:
        local = section(current, name)
        assert 'auth = "certificate"\nauth = "pam"\nenable-auth = "gssapi"\nacct = "radius[config=/etc/radius.conf]"' in local
        assert 'select-group = members[All members]\nselect-group = guests[Guest access]' in local
        assert 'split-dns = a.example.test\nsplit-dns = b.example.test' in local
        assert 'no-route = 10.1.1.0/24\nno-route = 10.1.2.0/24' in local
        assert 'config-per-user = /etc/ocserv/users' in local
        local_dns = [s for s in local.splitlines() if s.startswith('dns = ')]
        if name == FIFTH:
            assert local_dns == ['dns = 192.0.2.99']
            assert 'nbns = 192.0.2.55' in local
            assert 'route = 10.1.0.0/16\nroute = 10.5.0.0/16' in local
            assert '10.3.0.0/16' not in local
        else:
            assert local_dns == ['dns = 192.0.2.1', 'dns = 192.0.2.22']
            assert 'nbns = 192.0.2.3' in local
            assert 'route = 10.1.0.0/16\nroute = 10.3.0.0/16' in local


def test_unmanaged_hosts_keep_everything_but_listener_copies(hub):
    custom = '[vhost:custom.example.test]\n# udp-port = 445\nauth = "pam"\ndns = 192.0.2.42\n'
    duplicate = ' UDP-port = "444" # inherited\n'
    assert hub['vhost_config'](GLOBAL + custom + duplicate, set()) == GLOBAL + custom


@pytest.mark.parametrize('port', ['445', 'abc', '444 or 445', ''])
def test_non_duplicate_listener_aborts_before_modification(hub, port):
    old = hub['vhost_config'](GLOBAL, DOMAINS, copy_legacy_udp=True)
    conflicting = old.replace(f'[vhost:{FIFTH}]\nudp-port = 444', f'[vhost:{FIFTH}]\nudp-port = {port}')
    with pytest.raises(ValueError, match='udp-port'):
        hub['vhost_config'](conflicting, DOMAINS)


@pytest.fixture
def setup(hub, tmp_path):
    config = tmp_path / 'ocserv.conf'
    config.write_text(hub['vhost_config'](GLOBAL, DOMAINS, copy_legacy_udp=True))
    hub['legacy_vhost_udp'] = lambda: False
    hub['command'] = Mock(return_value=subprocess.CompletedProcess([], 0))
    hub['wait_for_ingress'] = Mock()
    checked = []

    def validate(path):
        text = path.read_text()
        assert text.count('udp-port = 444') == 1
        checked.append(text)

    def write(path, data, *args):
        path.write_bytes(data)

    helper = dict(CONFIG=config, CONFIG_LOCK=tmp_path / 'lock', config_check=validate,
                  write_config_file=write, validate_endpoint_port=int,
                  global_config_lines=lambda text: ([text.split(hub['BEGIN'])[0]], []),
                  get_settings=lambda: {'port': 443, 'domain': 'primary.example.test'})
    return config, helper, checked


def test_udp_only_cleanup_no_hup_preserves_backup_and_retired_names(hub, setup):
    config, helper, checked = setup
    original = config.read_text()
    assert hub['reconcile_vhosts'](helper, DOMAINS - {FIFTH})
    assert config.with_suffix('.conf.userrtm-previous').read_text() == original
    assert hub['managed_names'](config.read_text()) == (DOMAINS - {FIFTH}, {FIFTH})
    assert checked[0] == config.read_text()
    assert not hub['reconcile_vhosts'](helper, DOMAINS - {FIFTH})
    assert all(c.args[:2] == ('systemctl', 'is-active') for c in hub['command'].call_args_list)


def test_failed_refresh_never_reloads_stale_udp_ports(hub, setup):
    config, helper, checked = setup
    previous = config.read_text().replace('acct = "radius[config=/etc/radius.conf]"', 'acct = "pam"', 1)
    config.write_text(previous)
    hub['wait_for_ingress'].side_effect = RuntimeError('primary certificate')
    with pytest.raises(RuntimeError, match='primary certificate'):
        hub['reconcile_vhosts'](helper, DOMAINS)
    assert len(checked) == 2
    assert config.read_text() == checked[-1] == hub['remove_vhost_udp_ports'](previous)
    assert config.with_suffix('.conf.userrtm-previous').read_text() == previous


def test_failed_new_sni_reloads_only_checked_compatible_rollback(hub, setup):
    config, helper, checked = setup
    new = 'new.example.test'
    hub['wait_for_ingress'].side_effect = RuntimeError('wrong certificate')
    with pytest.raises(RuntimeError, match='wrong certificate'):
        hub['reconcile_vhosts'](helper, DOMAINS | {new})
    assert len(checked) == 2
    assert config.read_text() == checked[-1]
    assert hub['managed_names'](config.read_text()) == (DOMAINS, {new})
    signals = [item for item in hub['command'].call_args_list if item.args[1] != 'is-active']
    assert signals == [call('systemctl', 'kill', '--kill-who=main', '--signal=HUP', 'ocserv.service', timeout=10)] * 2


def test_rejected_staging_never_mutates_config_or_reloads(hub, setup):
    config, helper, _ = setup
    original = config.read_bytes()
    helper['config_check'] = Mock(side_effect=RuntimeError('invalid candidate'))
    with pytest.raises(RuntimeError, match='invalid candidate'):
        hub['reconcile_vhosts'](helper, DOMAINS)
    assert config.read_bytes() == original
    assert not config.with_suffix('.conf.userrtm-previous').exists()
    assert hub['command'].call_count == 1
    assert hub['command'].call_args.args[:2] == ('systemctl', 'is-active')
