"""Exercise the actual production reload path inside check-openconnect.sh's test namespace."""
import base64
import hashlib
import os
import runpy
import signal
import subprocess
import sys
import time
from contextlib import contextmanager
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


@contextmanager
def gateway_client(directory, domain, cert):
    """Log in through the new SNI with the existing account and its actual device limit."""
    pub = subprocess.check_output(['openssl', 'x509', '-in', str(cert), '-pubkey', '-noout'])
    der = subprocess.check_output(['openssl', 'pkey', '-pubin', '-outform', 'DER'], input=pub)
    pin = base64.b64encode(hashlib.sha256(der).digest()).decode()
    log = directory / 'client-changed.log'
    args = ['openconnect', '--protocol=anyconnect', '--user=fixture', '--non-inter', '--passwd-on-stdin',
            f'--servercert=pin-sha256:{pin}', '--script=/bin/true', '--interface=changedtun',
            f'--resolve={domain}:192.0.2.2', f'https://{domain}']
    with log.open('wb') as stdout:
        client = subprocess.Popen(args, stdin=sys.stdin.buffer, stdout=stdout, stderr=subprocess.STDOUT)
        try:
            for _ in range(100):
                assert client.poll() is None, 'Could not log in through the new gateway name.'
                if b'Established DTLS connection' in log.read_bytes():
                    break
                time.sleep(0.2)
            else:
                raise RuntimeError('No DTLS connection through the new gateway name.')
            sockets = transport_sockets(client.pid)
            assert set(sockets) == {'tcp', 'udp'}
            yield
            assert transport_sockets(client.pid) == sockets, 'The changed SNI client lost its original sockets.'
        finally:
            client.terminate()
            try:
                client.wait(timeout=5)
            except subprocess.TimeoutExpired:
                client.kill()
                client.wait()


def check_capacity_reload(helper, fixture_command, server):
    """Keep the live fixture's workers connected while raising only the global cap."""
    config = helper['CONFIG']
    original = config.read_bytes()
    assert original.count(b'max-clients = 16\n') == 1
    expected = original.replace(b'max-clients = 16\n', b'max-clients = 100\n')
    run = helper['run']
    validated = False

    def fixture_run(args, **kwargs):
        nonlocal validated
        if args[0] == 'systemctl':
            if args[1] == 'kill':
                assert validated and config.read_bytes() == expected
                backup, = config.parent.glob(config.name + '.backup.*')
                assert backup.stat().st_mode & 0o777 == 0o600 and backup.read_bytes() == original
            return fixture_command(*args, **kwargs)
        if args[:3] == ['ocserv', '-t', '-c'] and Path(args[3]).read_bytes() == expected:
            assert config.read_bytes() == original
            result = run(args, **kwargs)
            assert result.returncode == 0
            validated = True
            return result
        return run(args, **kwargs)

    helper['run'] = fixture_run
    try:
        result = helper['locked_action']({'op': 'raise_capacity', 'confirm': '16-to-100'})
    finally:
        helper['run'] = run
    assert result['changed'] and result['ocserv_max_clients'] == 100
    assert validated and config.read_bytes() == expected
    comm = Path(f'/proc/{server}/comm').read_bytes().strip()
    print('Fixture ocserv process', comm, helper['vpn_file_limits'](str(server)), flush=True)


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
    def check_primary():
        # The old name must continue serving the original leaf, even during activation.
        hub['wait_for_ingress']('192.0.2.2', 443, 'relay.example.test', directory / 'fullchain.pem')
        time.sleep(0.5)
        assert transport_sockets(client) == active, 'The active client lost its original TLS or DTLS socket.'
        assert (directory / 'ocpasswd').read_bytes() == credentials
        assert (directory / 'limits/fixture').read_bytes() == limit
        os.kill(server, 0)

    print('Activating gateway SNI', flush=True)
    try:
        assert hub['reconcile_vhosts'](helper, {domain})
    except RuntimeError as err:
        # A failed dry run remains a hard failure. In this disposable lab
        # only, also measure the initial single-host profile on its own.
        if not os.getenv('LAB_VERSION') or signals or helper['CONFIG'].read_text() != original:
            raise
        print('LAB BLOCKED gateway configuration rejected before reload:', err, flush=True)
        candidate = hub['vhost_config'](original, {domain}, copy_legacy_udp=hub['legacy_vhost_udp']())
        probe = directory / 'probe-gateway.conf'
        probe.write_text(candidate)
        result = subprocess.run(['ocserv', '-t', '-c', str(probe)], capture_output=True, timeout=7)
        print('LAB repeated gateway config_exit', result.returncode, flush=True)
        check_primary()
        check_capacity_reload(helper, fixture_command, server)
        check_primary()
        print('LAB single-host control only, gateway compatibility still FAILED', flush=True)
        return
    hub['wait_for_ingress']('192.0.2.2', 443, domain, path / 'fullchain.pem')
    check_primary()
    # Simulate a main listener accepting TCP in the kernel but unable to
    # process the ClientHello. Only the fixture process can be paused.
    assert Path(f'/proc/{server}/ns/net').samefile('/proc/self/ns/net')
    os.environ['SSL_CERT_FILE'] = str(path / 'fullchain.pem')
    assert hub['local_tls_status'](helper, domain, 443) == 'ok'
    try:
        os.kill(server, signal.SIGSTOP)
        time.sleep(0.1)
        assert hub['local_tls_status'](helper, domain, 443, handshake_timeout=0.6) == 'tls_timeout'
    finally:
        os.kill(server, signal.SIGCONT)
    assert hub['local_tls_status'](helper, domain, 443, handshake_timeout=4) == 'ok'
    check_primary()
    print('Local TLS stall and recovery verified on ocserv. Active client sockets preserved.', flush=True)
    with gateway_client(directory, domain, path / 'fullchain.pem'):
        assert signals == [signal.SIGHUP]
        check_capacity_reload(helper, fixture_command, server)
        assert signals == [signal.SIGHUP, signal.SIGHUP]
        check_primary()
        hub['wait_for_ingress']('192.0.2.2', 443, domain, path / 'fullchain.pem')
        print('Retiring gateway SNI with DTLS clients on both names', flush=True)
        assert hub['reconcile_vhosts'](helper, set())
        check_primary()
    current = helper['CONFIG'].read_text()
    assert len(signals) == 2
    assert current.partition(hub['BEGIN'])[0].strip() == original.replace('max-clients = 16', 'max-clients = 100').strip()
    assert hub['managed_names'](current) == (set(), {domain})
    assert str(path / 'fullchain.pem') in current and str(path / 'privkey.pem') in current
    print('Global capacity 16 to 100 verified with one HUP, backup and preserved client sockets.', flush=True)
    print('Gateway SNI activation and retirement verified over WireGuard. Both clients kept their TLS and DTLS sockets.')


if __name__ == '__main__':
    main()
