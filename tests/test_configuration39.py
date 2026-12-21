"""Network settings survive independent certificate and automatic gateway changes."""
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from test_gateway_reload import NAME, OLD, ROOT, certificate, hub_config, load, service_calls


@pytest.fixture
def node(tmp_path):
    agent = load('scripts/node-agent.py', 'certificate')
    agent.update(OCSERV=tmp_path / 'ocserv.conf', TRAFFIC=str(ROOT / 'helper/panel-traffic'),
                 prepare_runtime=Mock(), command=Mock(return_value=SimpleNamespace(returncode=0)),
                 local_health=Mock(return_value={'vpn_ready': True}))
    return agent


def test_node_certificate_only_changes_primary_pair(node, tmp_path):
    cert, key = certificate(tmp_path / 'live', NAME)
    old = node['initial_certificate_config']('/old.pem', '/old.key', 444)
    old = old.replace('mtu = 1320', 'mtu = 1255').replace('1.1.1.1', '9.9.9.9')
    old += ('no-route = 10.1.0.0/16\n# server-cert = /ignore.pem\n'
            f'[vhost:{OLD}]\nserver-cert = /vhost.pem\nserver-key = /vhost.key\nmtu = 1280\n')
    conf = node['OCSERV']
    conf.write_text(old)
    conf.chmod(0o640)
    node['certificate']({'host': NAME, 'port': 444}, (cert, key))
    assert conf.read_text() == old.replace('/old.pem', str(cert)).replace('/old.key', str(key))
    assert conf.stat().st_mode & 0o777 == 0o640
    assert any(c.args[:3] == ('ocserv', '-t', '-c') for c in node['command'].call_args_list)
    node['local_health'].assert_called_once()


def test_node_certificate_restores_original_after_health_error(node, tmp_path):
    old = node['initial_certificate_config']('/old.pem', '/old.key', 443).replace('1320', '1290')
    node['OCSERV'].write_text(old)
    node['local_health'].side_effect = RuntimeError('unhealthy')
    with pytest.raises(RuntimeError, match='unhealthy'):
        node['certificate']({'host': NAME, 'port': 443}, certificate(tmp_path / 'live', NAME))
    assert node['OCSERV'].read_text() == old


def test_node_first_install_and_ambiguous_pairs(node):
    configure = node['certificate_config']
    package = 'auth = "pam"\nserver-cert = /package.pem\n'
    initial, managed = configure(package, '/new.pem', '/new.key', 443, False)
    assert not managed
    assert 'server-cert = /new.pem' in initial and 'mtu = 1320' in initial
    assert 'passwd=/run/ocserv-node/ocpasswd' in initial and 'tcp-port = 443' in initial
    with pytest.raises(ValueError, match='unmanaged'):
        configure(package, '/new.pem', '/new.key', 443, True)
    with pytest.raises(ValueError, match='single global'):
        configure(initial + 'server-key = /second.key\n', '/new.pem', '/new.key', 443, True)
    with pytest.raises(ValueError, match='single global'):
        configure(initial.replace('server-cert = /new.pem', ''), '/new.pem', '/new.key', 443, False)


def test_ingress_edits_are_per_domain_and_never_copy_old_policy(hub_config):
    _, hub = hub_config
    render = hub['vhost_config']
    config = ('auth = "pam"\nmax-same-clients = 1\nmtu = 1320\ndns = 1.1.1.1\ndns = 8.8.8.8\n'
              'route = default\ntls-priorities = NORMAL\n')
    old = render(config, {OLD, NAME})
    prefix, host = old.split(f'[vhost:{OLD}]')
    host = host.replace('mtu = 1320', 'mtu = 1260').replace('dns = 1.1.1.1', 'dns = 9.9.9.9')
    host = host.replace('route = default', 'route = 10.0.0.0/8\nno-route = 10.0.1.0/24')
    host = host.replace('max-same-clients = 1', 'max-same-clients = 500').replace('NORMAL', 'OLD')
    original = prefix + f'[vhost:{OLD}]' + host
    # Change global values at the same time as one gateway's configuration.
    changed = original.replace('1320', '1310', 1).replace('1.1.1.1', '8.8.4.4', 1)
    changed = changed.replace('auth = "pam"', 'auth = "plain"', 1)
    result = render(changed, {OLD, NAME})
    assert render(result, {OLD, NAME}) == result
    inherited, local = result.split(f'[vhost:{OLD}]')
    assert inherited.count('mtu = 1310') == inherited.count('dns = 8.8.4.4') == 2
    assert 'mtu = 1260' in local and 'dns = 9.9.9.9\ndns = 8.8.8.8' in local
    assert 'route = 10.0.0.0/8\n' in local and 'no-route = 10.0.1.0/24' in local
    assert 'route = default' not in local
    assert result.count('max-same-clients = 1') == result.count('tls-priorities = NORMAL') == 3
    assert result.count('auth = "plain"') == 3 and 'max-same-clients = 500' not in local
    retired = render(result, {NAME}, retired={OLD})
    assert render(retired, {NAME, OLD}) == result
    assert 'mtu = 1260' not in render(result.replace('mtu = 1260\n', ''), {NAME, OLD})


def test_legacy_local_overrides_survive_first_sync_without_hup(hub_config):
    helper, hub = hub_config
    path = helper['CONFIG']
    old = ''.join(line for line in path.read_text().splitlines(True)
                  if not line.startswith(hub['NETWORK_DEFAULTS']))
    before, entry = old.split(hub['BEGIN'])
    entry = entry.replace('mtu = 1320', 'mtu = 1260\ndns = 9.9.9.9')
    path.write_text(before + hub['BEGIN'] + entry)
    assert hub['reconcile_vhosts'](helper, {OLD})
    assert 'mtu = 1260\ndns = 9.9.9.9' in path.read_text()
    assert not hub['reconcile_vhosts'](helper, {OLD})
    assert not service_calls(hub)
