"""Transactional Smart DNS edits and archive restores on an isolated panel."""
import json
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from test_restore_integration import installed, seed, PANEL, VPN


@pytest.fixture
def dns(installed):
    h = installed
    seed(h, 'alice')
    h.CONFIG.write_text('ipv4-network = 10.77.0.0/24\ndns = 9.9.9.9\nmtu = 1260\n'
                        '[vhost:test.example]\nmtu = 1240\n')
    for path in (h.DNS_ROUTER, h.DNS_ROUTER_UNIT):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch()
    h.verify_restored_panel = Mock()
    h.active = {VPN, PANEL}
    h.calls = []
    h.fail = []

    def run(args, **kw):
        h.calls.append(args)
        code, stdout = 0, ''
        if h.fail and args == h.fail[0]:
            h.fail.pop(0)
            code = 1
        elif args[0] == 'systemctl':
            op, service = args[1], args[-1]
            if op == 'is-active':
                code, stdout = (0, 'active') if service in h.active else (3, 'inactive')
            elif op == 'show':
                stdout = '123'
            elif op == 'start':
                h.active.add(service)
            elif op == 'stop':
                h.active.discard(service)
            else:
                assert op == 'kill' and service == VPN
        elif args[0] == 'ss':
            assert h.DNS_SERVICE in h.active
            stdout = 'udp UNCONN users:(("python",pid=123,fd=5))\ntcp LISTEN users:(("python",pid=123,fd=4))'
        else:
            assert args[0] in ('ocserv', h.NAT)
        return SimpleNamespace(returncode=code, stdout=stdout, stderr='')

    h.run = run
    return h


def enable(h, address='1.1.1.1'):
    return h.action({'op': 'save_dns_routing', 'enabled': True, 'default_upstreams': [address]})


def test_edits_preserve_original_dns_and_custom_mtu(dns):
    h = dns
    original = h.CONFIG.read_bytes()
    enable(h)
    assert h.calls.index([h.NAT, '--apply']) < h.calls.index(['systemctl', 'start', h.DNS_SERVICE])
    enable(h, '8.8.8.8')
    assert h.dns_routing_config()['fallback_dns'] == ['9.9.9.9']
    h.action({'op': 'save_dns_routing', 'enabled': False})
    assert h.CONFIG.read_bytes() == original
    assert h.DNS_SERVICE not in h.active
    assert not h.dns_routing_config()['enabled']


@pytest.mark.parametrize('operation', ['edit', 'disable', 'manual'])
def test_failure_restores_previous_dns_rules_service_and_ocserv(dns, operation):
    h = dns
    enable(h)
    before = h.CONFIG.read_bytes(), h.DNS_ROUTING.read_bytes()
    h.calls.clear()
    h.fail = [[h.NAT, '--apply']]
    with pytest.raises(RuntimeError, match='DNS forwarding'):
        if operation == 'manual':
            h.save_dns(['8.8.8.8'])
        else:
            h.save_dns_routing({'enabled': operation == 'edit', 'default_upstreams': ['8.8.8.8']})
    assert before == (h.CONFIG.read_bytes(), h.DNS_ROUTING.read_bytes())
    assert h.DNS_SERVICE in h.active
    assert h.calls.count([h.NAT, '--apply']) == 2
    assert [h.NAT, '--check'] in h.calls


@pytest.mark.parametrize('fault', ['listener', 'reload', 'firewall'])
def test_failed_initial_activation_leaves_no_redirect_or_router(dns, fault):
    h = dns
    before = h.CONFIG.read_bytes()
    h.fail = [{'listener': ['ss', '-H', '-lnutp', 'sport = :5353'],
               'reload': ['systemctl', 'kill', '--kill-who=main', '--signal=HUP', VPN],
               'firewall': [h.NAT, '--check']}[fault]]
    with pytest.raises(RuntimeError):
        enable(h)
    assert before == h.CONFIG.read_bytes()
    assert h.DNS_SERVICE not in h.active and not h.DNS_ROUTING.exists()
    assert h.calls[-2:] == [[h.NAT, '--apply'], [h.NAT, '--check']]


@pytest.mark.parametrize('missing', [True, False])
def test_restore_reconciles_disabled_or_missing_and_enabled_dns(dns, missing):
    h = dns
    if not missing:
        h.save_dns_routing({'enabled': False})
    _, off = h.create_backup()
    enable(h)
    _, on = h.create_backup()
    h.calls.clear()
    assert h.apply_backup_archive(off)['restored']
    assert h.active == {VPN, PANEL}
    assert [h.NAT, '--apply'] in h.calls
    assert h.DNS_ROUTING.exists() != missing
    assert h.configured_dns(h.CONFIG.read_text()) == ['9.9.9.9']
    h.calls.clear()
    assert h.apply_backup_archive(on)['restored']
    assert h.active == {VPN, PANEL, h.DNS_SERVICE}
    assert h.calls.index([h.NAT, '--check']) < h.calls.index(['systemctl', 'start', VPN])
    assert h.configured_dns(h.CONFIG.read_text()) == ['10.77.0.1']


@pytest.mark.parametrize('failure', ['after_dns', 'during_dns', 'rollback_dns'])
def test_restore_rollback_recovers_previous_dns_and_services(dns, failure):
    h = dns
    _, off = h.create_backup()
    enable(h)
    before = h.CONFIG.read_bytes(), h.DNS_ROUTING.read_bytes()
    h.fail = [['systemctl', 'start', PANEL]] if failure != 'during_dns' else [[h.NAT, '--apply']]
    if failure == 'rollback_dns':
        h.fail.append([h.NAT, '--check'])
    with pytest.raises(RuntimeError, match='VPS intervention' if failure == 'rollback_dns' else 'states restored'):
        h.apply_backup_archive(off)
    assert before == (h.CONFIG.read_bytes(), h.DNS_ROUTING.read_bytes())
    assert {VPN, PANEL} <= h.active
    if failure != 'rollback_dns':
        assert h.DNS_SERVICE in h.active


def test_invalid_backup_dns_rejected_before_service_stop(dns):
    h = dns
    enable(h)
    h.CONFIG.write_text(h.CONFIG.read_text().replace('10.77.0.1', '8.8.8.8'))
    h.calls.clear()
    with pytest.raises(ValueError, match='Smart DNS address'):
        h.create_backup()
    assert not h.calls


def test_legacy_fallback_doh_url_is_not_written_to_ocserv(dns):
    h = dns
    enable(h)
    routing = h.dns_routing_config()
    routing['fallback_dns'] = ['https://dns.example.test/dns-query', '9.9.9.9']
    h.DNS_ROUTING.write_text(json.dumps(routing))
    _, on = h.create_backup()
    assert h.apply_backup_archive(on)['restored']
    h.save_dns_routing({'enabled': False})
    assert h.configured_dns(h.CONFIG.read_text()) == ['9.9.9.9']
