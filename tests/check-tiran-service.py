"""GitHub-hosted Ubuntu only. Smoke-test the production systemd sandbox in a new network namespace."""
from contextlib import ExitStack
import json
import os
from pathlib import Path
import runpy
import secrets
import subprocess as sp
import sys
import tempfile
import time


def run(*argv):
    return sp.run(argv, check=True, text=True, stdout=sp.PIPE, timeout=30).stdout.strip()


def cleanup(*argv):
    sp.run(argv, check=False, timeout=30)


def probe(module):
    if not run('ip', 'netns', 'identify').startswith('tiran-ci-') or run('ip', 'route', 'show', 'default'):
        raise SystemExit('Expected an isolated DNS namespace')
    host, port = module['HUB'], module['DNS_PORT']
    deadline = time.monotonic() + 15
    while not module['dns_check'](host, port):
        if time.monotonic() >= deadline:
            raise RuntimeError('Service failed the production DNS probes')
        time.sleep(.2)
    for tcp in (False, True):
        assert module['answers'](host, port, 'seed.tiran.test', tcp) == {'0.0.0.0'}
        assert module['answers'](host, port, 'www.youtube.com', tcp) == {'9.77.0.9'}


def smoke(module):
    binary = module['binary']()
    name = 'tiran-ci-' + secrets.token_hex(6)
    unit = Path('/run/systemd/system') / (name + '.service')
    ns = ('ip', 'netns', 'exec', name)
    with ExitStack() as stack:
        work = Path(stack.enter_context(tempfile.TemporaryDirectory(dir='/usr/local/lib', prefix=name)))
        private = work / 'private'
        private.mkdir(mode=0o700)
        module.update(PRIVATE=private, FILES=work)
        write = module['write']
        write(work/'AdGuardHome', binary, 0o755)
        write(work/'1.txt', b'! Title: DNS fixture\n||seed.tiran.test^\n', 0o644)
        cfg = module['settings']('10.244.231.2')
        cfg['dns'].update(upstream_dns=['127.0.0.1:50553'], bootstrap_dns=['127.0.0.1:50553'], fallback_dns=[])
        cfg['filtering']['filters_update_interval'] = 0
        write(private/'initial.yaml', json.dumps(cfg).encode())
        write(private/'pilot.json', b'{}')
        work.chmod(0o755)

        run('ip', 'netns', 'add', name)
        stack.callback(run, 'ip', 'netns', 'del', name)
        run('ip', '-n', name, 'link', 'set', 'lo', 'up')
        dev = module['WG']['exit']
        run('ip', '-n', name, 'link', 'add', dev, 'type', 'dummy')
        run('ip', '-n', name, 'addr', 'add', module['HUB'] + '/24', 'dev', dev)
        run('ip', '-n', name, 'link', 'set', dev, 'up')
        upstream = stack.enter_context(sp.Popen([*ns, 'dnsmasq', '--keep-in-foreground',
            '--conf-file=/dev/null', '--pid-file=', '--bind-interfaces', '--no-hosts', '--no-resolv',
            '--listen-address=127.0.0.1', '--port=50553', '--address=/#/9.77.0.9']))
        stack.callback(upstream.terminate)

        service = module['unit']().replace('userrtm-tiran-agh', name)
        assert service.count('[Service]') == 1 and f'RuntimeDirectory={name}' in service
        service = service.replace('[Service]', f'[Service]\nNetworkNamespacePath=/run/netns/{name}')
        with unit.open('x') as out:
            stack.callback(run, 'systemctl', 'daemon-reload')
            stack.callback(unit.unlink)
            out.write(service)
        unit.chmod(0o644)
        run('systemctl', 'daemon-reload')
        stack.callback(cleanup, 'systemctl', 'stop', unit.name)
        try:
            for action in ('start', 'restart'):
                run('systemctl', action, unit.name)
                run(*ns, sys.executable, '-I', __file__, 'probe')
                pid = int(run('systemctl', 'show', '--value', '-p', 'MainPID', unit.name))
                assert pid > 1 and Path(f'/proc/{pid}').stat().st_uid != 0
                assert Path(f'/proc/{pid}/ns/net').samefile('/run/netns/' + name)
                assert upstream.poll() is None
                print(f'Private systemd DNS passed {action}, sandbox, filter, UDP and TCP checks')
        except BaseException:
            cleanup('journalctl', '--no-pager', '-n', '35', '-u', unit.name)
            raise


if __name__ == '__main__':
    if (os.geteuid() != 0 or os.environ.get('GITHUB_ACTIONS') != 'true'
            or os.environ.get('RUNNER_ENVIRONMENT') != 'github-hosted'):
        raise SystemExit('Only run as root in a disposable GitHub-hosted runner')
    os.umask(0o077)
    mod = runpy.run_path('scripts/tiran-dns.py')['unit'].__globals__
    if sys.argv[1:] == ['probe']:
        probe(mod)
    elif len(sys.argv) == 1:
        smoke(mod)
    else:
        raise SystemExit('Unexpected test arguments')
