"""Fresh/resumed panel installation with private SQLite, PEMs and simulated units."""
import shutil

import pytest

from test_panel_install78 import CREDENTIALS, DOMAINS, admins, lab


@pytest.mark.parametrize('fault', [
    'https', 'nat', 'dead-ocserv-nat.service', 'dead-ocserv.service',
    'dead-ocserv-panel.service', 'dead-ocserv-panel-expire.timer', 'udp', 'foreign',
])
def test_failure_never_commits_and_retry_does_not_restart_vpn(lab, fault):
    first = lab.run(DOMAINS + CREDENTIALS, fresh=True, fail=fault)
    assert first.returncode and 'Installation complete.' not in first.stdout, first
    assert lab.state.read_text().startswith('services\n')
    saved = admins(lab)
    assert len(saved) == 1
    retry = lab.run()
    assert retry.returncode == 0 and not lab.state.exists(), retry
    assert admins(lab) == saved
    assert 'local-https 1.8.78' in lab.log()
    assert lab.log().splitlines().count('systemctl restart ocserv.service') == 1
    assert lab.log().count('certbot certonly') == 1


@pytest.mark.parametrize('series', ['22.04', '24.04', '26.04'])
def test_release_matrix_interrupted_acme_and_reboot(lab, series):
    (lab.root / 'etc/os-release').write_text(f'ID=ubuntu\nVERSION_ID="{series}"\n')
    for command, output in [('dpkg', 'amd64'), ('dpkg-query', '1.1.3-1')]:
        exe = lab.root / 'bin' / command
        exe.write_text(f'#!/bin/bash\necho {output}\n')
        exe.chmod(0o755)
    (lab.src / 'scripts/jammy-engine.py').write_text(
        "import os\nwith open(os.environ['LOG'], 'a') as log: print('stock-engine', file=log)\n")
    assert lab.run(DOMAINS, fresh=True, fail='acme').returncode == 34
    assert lab.state.read_text().startswith('certificate\n')
    assert lab.run(CREDENTIALS, fail='timer').returncode == 32
    (lab.root / 'started').unlink()
    result = lab.run()
    assert result.returncode == 0, result
    assert (lab.root / 'started').is_file()
    assert lab.log().count('stock-engine') == int(series == '22.04')
    assert lab.log().count('certbot certonly') == 2
    assert lab.log().count('updater --setup') == 1
    assert lab.log().splitlines().count('python app.py bootstrap') == 1
    assert 'systemctl enable --now ocserv.service' not in lab.log()
    assert 'local-https 1.8.78' in lab.log()
    assert 'usermod -aG ssl-cert' not in lab.log()
    assert all('ssh' not in line for line in lab.log().splitlines() if line.startswith('ufw '))
    unit = lab.root / 'etc/systemd/system/userrtm-dns-router.service.d/90-userrtm-nat.conf'
    desired = unit.read_text()
    assert 'Requires=ocserv-nat.service' in desired and 'After=ocserv-nat.service' in desired
    assert 'ExecStartPre=' in desired and 'ocserv-nat --check' in desired
    assert 'https://profile.example.test:8443' in (lab.root / 'var/lib/ocserv-panel/network.json').read_text()


def test_interrupted_network_never_restarts_active_clients(lab):
    result = lab.run(DOMAINS + CREDENTIALS, fresh=True, fail='clients')
    assert result.returncode != 0 and 'Installation complete.' not in result.stdout
    assert 'systemctl restart ocserv.service' not in lab.log()
    assert lab.state.is_file()


def test_broken_key_on_retry_keeps_panel_files(lab):
    assert lab.run(DOMAINS + CREDENTIALS, fail='timer', fresh=True).returncode == 32
    lineage = lab.root / 'etc/letsencrypt/live/vpn.example.test'
    previous = lab.root / 'etc/ocserv-panel/tls/privkey.pem'
    saved = previous.read_bytes()
    (lineage / 'privkey.pem').write_text('broken')
    result = lab.run()
    assert result.returncode and lab.state.is_file()
    assert previous.read_bytes() == saved
    shutil.copyfile(previous, lineage / 'privkey.pem')
    assert lab.run().returncode == 0


def test_no_extra_privilege_from_insecure_source(lab):
    (lab.src / 'helper/ocserv-panel-helper').chmod(0o666)
    result = lab.run(DOMAINS + CREDENTIALS, fresh=True)
    assert result.returncode and not lab.state.exists()
    assert 'apt-get' not in lab.log()


def test_restricted_firewall_is_not_widened(lab):
    script = lab.root / 'bin/ufw'
    script.write_text(script.read_text().replace("echo 'Status: active'",
        "printf 'Status: active\\n8443/tcp ALLOW IN 192.0.2.0/24\\n443/udp DENY IN Anywhere\\n'"))
    result = lab.run(DOMAINS + CREDENTIALS, fresh=True)
    assert 'ufw allow 8443/tcp' not in lab.log()
    assert 'ufw allow 443/udp' not in lab.log()
    assert 'ufw delete' not in lab.log()
    assert 'Installation complete.' not in result.stdout


def test_setup_failure_never_enables_a_restart_hook(lab):
    script = lab.src / 'update_panel.py'
    script.write_text(script.read_text() + "\nif '--setup' in sys.argv: sys.exit(71)\n")
    result = lab.run(DOMAINS + CREDENTIALS, fresh=True)
    assert result.returncode == 71
    hook = lab.root / 'etc/letsencrypt/renewal-hooks/deploy/restart-ocserv-services'
    assert not hook.exists() or not (hook.stat().st_mode & 0o111 and 'restart ocserv.service' in hook.read_text())


def test_bad_certificate_sync_keeps_both_files(lab):
    import subprocess
    assert lab.run(DOMAINS + CREDENTIALS, fresh=True).returncode == 0
    pair = [lab.root / 'etc/ocserv-panel/tls' / name for name in ('fullchain.pem', 'privkey.pem')]
    original = [path.read_bytes() for path in pair]
    incoming = lab.root / 'etc/letsencrypt/live/vpn.example.test'
    (incoming / 'privkey.pem').write_text('invalid')
    sync = lab.root / 'usr/local/sbin/ocserv-panel-sync-cert'
    result = subprocess.run(['/bin/bash', sync, incoming], capture_output=True, timeout=8,
                            env={'PATH': str(lab.root / 'bin'), 'ROOT': str(lab.root),
                                 'INSTALL': shutil.which('install'), 'LOG': str(lab.root / 'log')})
    assert result.returncode and [path.read_bytes() for path in pair] == original


@pytest.mark.parametrize('fault', ['mismatch', 'permissions', 'symlink'])
def test_resumed_service_requires_trusted_installed_tls(lab, fault):
    assert lab.run(DOMAINS + CREDENTIALS, fresh=True, fail='timer').returncode == 32
    copy = lab.root / 'etc/ocserv-panel/tls/privkey.pem'
    source = lab.root / 'etc/letsencrypt/live/vpn.example.test/privkey.pem'
    if fault == 'mismatch':
        copy.write_text('broken')
    elif fault == 'symlink':
        copy.unlink()
        copy.symlink_to(source)
    else:
        copy.chmod(0o644)
    result = lab.run()
    assert result.returncode and lab.state.is_file()
    assert 'Installation complete.' not in result.stdout
    assert lab.log().splitlines().count('systemctl restart ocserv.service') == 1
