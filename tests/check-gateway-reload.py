"""Exercise the actual production reload path inside check-openconnect.sh's test namespace."""
import os
import runpy
import signal
import subprocess
import sys
import time
from pathlib import Path


def transport_sockets(pid):
    """Match the client's original sockets so a hidden reconnect cannot pass this test."""
    process = Path('/proc') / str(pid)
    descriptors = set()
    for entry in (process / 'fd').iterdir():
        try:
            descriptors.add(os.readlink(entry))
        except FileNotFoundError:
            continue
    sockets = {}
    for family in ('tcp', 'tcp6', 'udp', 'udp6'):
        path = process / 'net' / family
        if not path.is_file():
            continue
        for line in path.read_text().splitlines()[1:]:
            fields = line.split()
            if f'socket:[{fields[9]}]' in descriptors and fields[2].endswith(':01BB'):
                sockets[family[:3]] = fields[9]
    return sockets


def main():
    directory = Path(sys.argv[1])
    server, client = map(int, sys.argv[2:])
    assert subprocess.check_output(['ip', 'netns', 'identify'], text=True).strip() == 'userrtm-test-hub'
    assert directory == Path(os.environ['USERRTM_TEST_DIR'])
    assert server > 1 and client > 1
    assert Path(f'/proc/{server}/exe').resolve().name == 'ocserv'
    assert Path(f'/proc/{client}/exe').resolve().name == 'openconnect'
    active = transport_sockets(client)
    assert set(active) == {'tcp', 'udp'}, 'Expected established gateway TCP and UDP sockets before HUP.'
    hub = runpy.run_path('scripts/tunnel-hub.py')['reconcile_vhosts'].__globals__
    helper = runpy.run_path('helper/ocserv-panel-helper')['config_check'].__globals__
    helper.update(CONFIG=directory / 'session.conf', CONFIG_LOCK=directory / 'config.lock',
                  VPN_DOMAIN=directory / 'vpn-domain')
    helper['VPN_DOMAIN'].write_text('relay.example.test')
    hub['LE'] = directory
    domain = 'changed.example.test'
    path = hub['lineage'](domain)
    path.mkdir()
    original = helper['CONFIG'].read_text()
    credentials = (directory / 'ocpasswd').read_bytes()
    limit = (directory / 'limits/fixture').read_bytes()
    subprocess.run(['openssl', 'req', '-x509', '-nodes', '-newkey', 'rsa:2048', '-days', '1',
                    '-subj', f'/CN={domain}', '-addext', f'subjectAltName=DNS:{domain}',
                    '-keyout', str(path / 'privkey.pem'), '-out', str(path / 'fullchain.pem')],
                   check=True, capture_output=True)
    command = hub['command']
    signals = []

    def fixture_command(*args, **kwargs):
        if args[0] != 'systemctl':
            return command(*args, **kwargs)
        if args[1:] == ('kill', '--kill-who=main', '--signal=HUP', 'ocserv.service'):
            signals.append(signal.SIGHUP)
            os.kill(server, signal.SIGHUP)
        else:
            assert args[1:] == ('is-active', '--quiet', 'ocserv.service'), args
            os.kill(server, 0)
        return subprocess.CompletedProcess(args, 0)

    hub['command'] = fixture_command
    for desired in ({domain}, set()):
        print('Activating gateway SNI' if desired else 'Retiring gateway SNI', flush=True)
        assert hub['reconcile_vhosts'](helper, desired)
        if desired:
            hub['wait_for_ingress']('192.0.2.2', 443, domain, path / 'fullchain.pem')
        # The old name must continue serving the original leaf, even during activation.
        hub['wait_for_ingress']('192.0.2.2', 443, 'relay.example.test', directory / 'fullchain.pem')
        time.sleep(0.5)
        assert transport_sockets(client) == active, 'The active client lost its original TLS or DTLS socket.'
        assert (directory / 'ocpasswd').read_bytes() == credentials
        assert (directory / 'limits/fixture').read_bytes() == limit
        os.kill(server, 0)
    current = helper['CONFIG'].read_text()
    assert len(signals) == 1 and current.partition(hub['BEGIN'])[0].strip() == original.strip()
    assert hub['managed_names'](current) == (set(), {domain})
    assert str(path / 'fullchain.pem') in current and str(path / 'privkey.pem') in current
    print('Gateway SNI activation and rollback verified over WireGuard with unchanged TLS and DTLS client sockets.')


if __name__ == '__main__':
    main()
