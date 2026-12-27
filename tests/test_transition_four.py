"""Exercise the actual ingress renderer and registry checks without a running VPN."""
import base64
import json
from pathlib import Path
import runpy
from unittest.mock import Mock

import pytest

from test_overlay66 import overlay  # noqa: F401
from test_transition65 import stopped, txn  # noqa: F401
from test_transition68 import setup_mobile

ROOT = Path(__file__).resolve().parents[1]
BASE = ('# preserve this file\nmtu = 1320\ndpd = 90\n'
        'auth = "plain[passwd=/etc/ocserv/ocpasswd]"\ndns = 10.77.0.1\n')
OLD = 'old.example.test'


@pytest.fixture(scope='module')
def installed():
    hub = runpy.run_path(str(ROOT / 'scripts/tunnel-hub.py'))
    helper = runpy.run_path(str(ROOT / 'helper/ocserv-panel-helper'))
    hub['vpn_ports'] = lambda helper: (443, 8443)
    return hub, helper


@pytest.fixture
def transition(installed):
    hub, helper = installed
    t = runpy.run_path(str(ROOT / 'scripts/ocserv-transition.py'))['trial'].__globals__
    t.update(helper=helper.copy(), hub=hub, COMPAT=True, MOBILE=True)
    return t


def inventory(t, count=4):
    gateways = {
        str(i): dict(hub_key=base64.b64encode(bytes([i]) * 32).decode(),
                     hub_address=f'10.78.0.{i + 1}',
                     applied=dict(target='local', domain=f'entry{i}.example.test'))
        for i in range(1, count + 1)
    }
    rows = [g['hub_key'] + '\t' + g['hub_address'] + '/32' for g in gateways.values()]

    def run(*args, **kwargs):
        assert args == ('wg', 'show', t['hub']['WG'], 'allowed-ips')
        return '\n'.join(reversed(rows))

    t['run'] = run
    t['helper']['load_tunnels'] = lambda: dict(gateways=gateways)
    return gateways, rows


@pytest.mark.parametrize('count', [4, 5])
def test_complete_inventory(transition, count):
    gateways, _ = inventory(transition, count)
    layout = transition['topology']()
    assert layout['names'] == sorted(g['applied']['domain'] for g in gateways.values())
    assert (layout['tcp'], layout['udp']) == (443, 8443)


def test_three_is_not_enough(transition):
    inventory(transition, 3)
    with pytest.raises(RuntimeError):
        transition['topology']()


@pytest.mark.parametrize('change', [
    {'removing': True}, {'hub_key': ''}, {'hub_address': '10.78.0.1'},
    {'hub_address': '10.78.0.3'},
    {'applied': dict(target='remote', domain='entry1.example.test')},
    {'applied': dict(target='local', domain='bad name')},
    {'applied': dict(target='local', domain='entry2.example.test')},
])
def test_cannot_ignore_an_invalid_fifth_gateway(transition, change):
    gateways, _ = inventory(transition, 5)
    gateways['1'].update(change)
    with pytest.raises(RuntimeError):
        transition['topology']()


@pytest.mark.parametrize('problem', ['missing', 'extra', 'duplicate', 'address', 'subnet', 'multiple'])
def test_wireguard_must_match_exactly(transition, problem):
    _, rows = inventory(transition, 5)
    if problem == 'missing':
        rows.pop()
    elif problem == 'extra':
        rows.append(base64.b64encode(b'x' * 32).decode() + '\t10.78.0.88/32')
    elif problem == 'duplicate':
        rows.append(rows[0])
    elif problem == 'address':
        rows[0] = rows[0].replace('10.78.0.2', '10.78.0.88')
    elif problem == 'subnet':
        rows[0] = rows[0].replace('/32', '/24')
    else:
        rows[0] += ' 10.78.0.88/32'
    with pytest.raises(RuntimeError):
        transition['topology']()


@pytest.mark.parametrize('count', [4, 5])
@pytest.mark.parametrize('recovery', [False, True])
def test_only_retired_bytes_removed(transition, count, recovery):
    t, hub = transition, transition['hub']
    t.update(MOBILE=not recovery, MOBILE_RECOVERY=recovery)
    inventory(t, count)
    names = t['topology']()['names']
    text = hub['vhost_config'](BASE, set(names), retired={OLD, 'older.example.test'})
    # A local per-entry override must survive removal of the retired block.
    prefix = f'[vhost:{names[0]}]\nmtu = '
    assert prefix + '1320' in text
    text = text.replace(prefix + '1320', prefix + '1290')
    start = text.index(hub['RETIRED_BEGIN'])
    end = text.index(hub['RETIRED_END'] + '\n') + len(hub['RETIRED_END']) + 1
    cleaned = t['ingress_candidate'](text, names)
    # Include the single separator line or the next hub sync will rewrite the file.
    assert cleaned == text[:start - 1] + text[end:]
    assert hub['vhost_config'](cleaned, set(names)) == cleaned
    assert t['ingress_candidate'](cleaned, names) == cleaned


@pytest.fixture
def managed(transition):
    names = [f'entry{i}.example.test' for i in range(1, 5)]
    text = transition['hub']['vhost_config'](BASE, set(names), retired={OLD})
    return names, text


@pytest.mark.parametrize('marker', ['BEGIN', 'END', 'RETIRED_BEGIN', 'RETIRED_END'])
@pytest.mark.parametrize('copies', [0, 2])
def test_missing_or_duplicate_boundary(transition, managed, marker, copies):
    names, text = managed
    line = transition['hub'][marker] + '\n'
    with pytest.raises(RuntimeError):
        transition['ingress_candidate'](text.replace(line, line * copies), names)


@pytest.mark.parametrize('problem', [
    'overlap', 'duplicate-active', 'duplicate-retired', 'unexpected-active', 'missing-active',
    'other-section', 'foreign-directive', 'misplaced-end', 'nonterminal', 'wrong-key',
])
def test_ambiguous_vhosts_refused(transition, managed, problem):
    names, text = managed
    hub = transition['hub']
    end = hub['RETIRED_END']
    if problem == 'overlap':
        edited = hub['vhost_config'](BASE, set(names), retired={names[0]})
    elif problem == 'duplicate-active':
        edited = text.replace(f'[vhost:{names[0]}]', f'[vhost:{names[0]}]\n[vhost:{names[0]}]')
    elif problem == 'duplicate-retired':
        body = text.split(hub['RETIRED_BEGIN'] + '\n')[1].split(end)[0]
        edited = text.replace(end, body + end)
    elif problem == 'unexpected-active':
        edited = hub['vhost_config'](BASE, set(names) | {'extra.example.test'}, retired={OLD})
    elif problem == 'missing-active':
        edited = hub['vhost_config'](BASE, set(names[1:]), retired={OLD})
    elif problem == 'other-section':
        edited = text.replace(end, '[other]\n' + end)
    elif problem == 'foreign-directive':
        edited = text.replace(end, 'connect-script = /opt/custom.sh\n' + end)
    elif problem == 'misplaced-end':
        edited = text.replace(end + '\n', '') + end + '\n'
    elif problem == 'nonterminal':
        edited = text.replace(end, end + '\nmtu = 1280')
    else:
        edited = text.replace(str(hub['lineage'](OLD) / 'privkey.pem'), '/opt/custom.key')
    assert edited != text
    with pytest.raises(RuntimeError):
        transition['ingress_candidate'](edited, names)


def test_no_retired_cleanup_on_sleep_overlay(transition, managed):
    names, text = managed
    transition.update(MOBILE=False, SLEEP=True)
    with pytest.raises(RuntimeError):
        transition['ingress_candidate'](text, names)


def test_unstable_post_boot_spacing_refused(transition, managed):
    names, text = managed
    hub = transition['hub']
    start = text.index(hub['RETIRED_BEGIN'])
    end = text.index(hub['RETIRED_END']) + len(hub['RETIRED_END']) + 1
    with pytest.raises(RuntimeError, match='hub would rewrite'):
        transition['ingress_candidate'](text[:start] + text[end:], names)


@pytest.mark.parametrize('outcome', ['session', 'gateway-change', 'interrupted-write', 'failed-health', 'expiry'])
def test_mobile_cold_start_guards(overlay, installed, managed, outcome):
    t = overlay
    setup_mobile(t, via_oneconnect=False)
    names, text = managed
    before = text.encode()
    hub, helper = installed
    after = hub['vhost_config'](BASE, set(names)).encode()
    t['config'].write_bytes(before)
    t['hub'].update(hub)
    t['helper'].update(validate_endpoint_host=helper['validate_endpoint_host'])
    t['validate_original'] = lambda: (before, after, {'names': names})
    t['topology'] = lambda: {'names': names[1:] if outcome == 'gateway-change' else names}
    simulated_backup = t['save_backup']

    def backup(directory, *args):
        record = simulated_backup(directory, *args)
        record['retired_cleanup'] = True
        t['write'](directory / 'manifest.json', json.dumps(record).encode())
        return record

    t['save_backup'] = backup
    stops = stopped(t)
    override = t['DROP'].read_bytes()
    if outcome in ('session', 'gateway-change'):
        # A new client or a changed registry after backup aborts before stop.
        if outcome == 'session':
            t['require_idle'] = Mock(side_effect=[None, RuntimeError('busy')])
        with pytest.raises(RuntimeError, match='busy|Gateway inventory'):
            t['dispatch']('trial')
        assert stopped(t) == stops
        assert t['config'].read_bytes() == before and t['DROP'].read_bytes() == override
        assert (t['current']() / 'status').read_text() == 'aborted'
        return
    if outcome == 'expiry':
        t['dispatch']('trial')
        t['dispatch']('expire', t['current']().name)
    else:
        if outcome == 'interrupted-write':
            write = t['write']

            def fail_once(path, *args):
                if path == t['config']:
                    t['write'] = write
                    raise RuntimeError('interrupted')
                return write(path, *args)

            t['write'] = fail_once
        else:
            t['health'].side_effect = [RuntimeError('candidate'), None]
        with pytest.raises(RuntimeError, match='interrupted|candidate'):
            t['dispatch']('trial')
    assert (t['current']() / 'status').read_text() == 'restored'
    assert (t['current']() / 'config').read_bytes() == before
    assert t['config'].read_bytes() == after and t['DROP'].read_bytes() == override
