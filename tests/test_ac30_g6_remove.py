"""Run only the menu's uninstall function in a private tree with fake services."""
import fcntl
import re
import shutil
import subprocess
from pathlib import Path

import pytest

import update_panel as updater


SCRIPTS = Path(__file__).resolve().parents[1] / 'scripts'
SYSTEM = 'etc/systemd/system/'
HUB = 'userrtm-tunnel-hub'
BACKUP = 'userrtm-panel-backup'
MANUAL = 'userrtm-panel-manual-backup-0123456789abcdef.service'
DNS = 'userrtm-dns-router.service'


def put(root, path, text='keep'):
    item = root / path
    item.parent.mkdir(parents=True, exist_ok=True)
    item.write_text(text.replace('/usr/local/', f'{root}/usr/local/').replace('/opt/', f'{root}/opt/'))
    return item


@pytest.fixture
def tree(tmp_path):
    root = tmp_path
    for name in ('run', 'var/lib', 'bin'):
        (root / name).mkdir(parents=True)
    for name in ('flock', 'grep', 'cat', 'cmp', 'awk', 'python3'):
        (root / 'bin' / name).symlink_to(shutil.which(name))
    for name, body in {
        DNS: updater.DNS_ROUTER_UNIT_TEXT,
        BACKUP + '.service': updater.BACKUP_UNIT_TEXT,
        BACKUP + '.timer': updater.BACKUP_TIMER_TEXT,
        'ocserv-panel-update.service': updater.UNIT_TEXT,
    }.items():
        put(root, SYSTEM + name, body)
    for script in ('install-core.sh', 'install-tunnel.sh'):
        for name, body in re.findall(
                r"cat > /etc/systemd/system/([\w.-]+) <<'?\w+'?\n(.*?)\n(?:TIMER|UNIT)\n",
                (SCRIPTS / script).read_text(), re.S):
            put(root, SYSTEM + name, body)
    put(root, 'etc/ocserv/ocserv.conf', 'connect-script = /usr/local/sbin/ocserv-panel-traffic\n')
    put(root, 'etc/wireguard/userrtm-hub.conf', 'Address = 10.78.0.1/24\nListenPort = 51821\n')
    put(root, 'etc/ocserv-panel/tunnel-hub.json', '{}')
    put(root, 'usr/local/sbin/ocserv-nat', '#!/bin/bash\necho nat "$@" >> "$log"\n').chmod(0o700)
    for name in ('userrtm-dns-router', HUB, 'ocserv-panel-helper', 'ocserv-panel-traffic'):
        put(root, 'usr/local/sbin/' + name)
    for name in ('etc/ocserv/ocpasswd', 'etc/ocserv/passwd', 'etc/ocserv/config-per-user/demo',
                 'etc/ocserv-panel/users.json', 'var/lib/ocserv-panel/panel.db', 'opt/ocserv-panel/VERSION',
                 'var/lib/ocserv-panel/backup.tar', 'opt/ocserv-panel/notes', 'etc/letsencrypt/live/test/cert.pem',
                 SYSTEM + DNS + '.d/90-userrtm-nat.conf', SYSTEM + DNS + '.d/custom.conf',
                 SYSTEM + 'ocserv.service.d/80-userrtm-jammy.conf', SYSTEM + 'ssh.service'):
        put(root, name)
    return root


def uninstall(root, confirm='DELETE ANYCONNECT PANEL', **options):
    source = (SCRIPTS / 'any-menu.sh').read_text().split('\nwhile true; do', 1)[0]
    source = source.replace('if [[ $EUID -ne 0 ]]', 'if false')
    source = re.sub(r'/(?:var/|etc/|opt/|run/|sys/|usr/local/)', lambda m: str(root) + m[0], source)
    source += r"""
systemctl() {
  echo "$*" >> "$log"
  case "$1" in
    list-units)
      if [[ $* == *manual-backup* && ! -f manual-stopped ]]; then echo "$MANUAL loaded active running"; fi
      if [[ $* == *tunnel-speed* && ! -f speed-stopped ]]; then echo 'userrtm-tunnel-speed.service loaded active'; fi
      if [[ $* == *restore-* && -n ${BUSY:-} ]]; then echo 'userrtm-panel-restore-abcdef.service loaded activating'; fi
      if [[ $* == *dns-router* && -n ${STUCK:-} ]]; then echo 'userrtm-dns-router.service loaded active'; fi ;;
    disable|stop)
      if [[ -n ${FAIL:-} && $* == *"$FAIL"* ]]; then return 1; fi
      if [[ $* == *userrtm-tunnel-speed.service* ]]; then : > speed-stopped; fi
      if [[ $* == *"$MANUAL"* ]]; then : > manual-stopped; fi ;;
  esac
}
nft() {
  echo "nft $*" >> "$log"
  if [[ $* == 'list tables' ]]; then echo 'table ip userrtm_hub'; fi
  if [[ $* == 'list table ip userrtm_hub' && -z ${CUSTOM_NFT:-} ]]; then echo 'comment "userrtm-hub-v2/443/443"'; fi
}
ip() { echo 'via dev fake'; }
ufw() { echo "ufw $*" >> "$log"; echo 'Status: active'; }
iptables() { echo "iptables $*" >> "$log"; }
apt-get() { echo "apt $*" >> "$log"; }
mv() {
  for arg; do [[ $arg == -* || $arg == "$PWD/"* ]] || exit 99; done
  /bin/mv "$@"
}
rm() {
  for arg; do [[ $arg == -* || $arg == "$PWD/"* ]] || exit 99; done
  /bin/rm "$@"
}
uninstall_panel
"""
    log = root / 'log'
    log.touch()
    result = subprocess.run(['/bin/bash', '-c', source], cwd=root, input=confirm + '\n', text=True,
                            capture_output=True, timeout=10,
                            env={'log': str(log), 'PATH': str(root / 'bin'), 'MANUAL': MANUAL, **options})
    return result, log.read_text()


def test_remove_managed_jobs_only(tree):
    result, log = uninstall(tree)
    assert result.returncode == 0, result.stderr
    stopped = [line for line in log.splitlines() if line.startswith(('stop ', 'disable --now '))]
    for name in (HUB + '.timer', HUB + '.service', BACKUP + '.timer', BACKUP + '.service',
                 'ocserv-panel-expire.timer', 'ocserv-panel-expire.service', 'ocserv-panel-update.service',
                 DNS, 'ocserv-nat.service', 'ocserv-panel.service'):
        assert any(name in line for line in stopped), name
        assert not (tree / SYSTEM / name).exists()
    assert (tree / 'manual-stopped').exists()
    assert (tree / 'speed-stopped').exists()
    assert any('wg-quick@userrtm-hub.service' in line for line in stopped)
    disabled = [line for line in log.splitlines() if line.startswith('disable ')]
    for name in (HUB + '.timer', BACKUP + '.timer', 'ocserv-panel-expire.timer', DNS,
                 'ocserv-nat.service', 'ocserv-panel.service', 'ocserv.service', 'wg-quick@userrtm-hub.service'):
        assert any(name in line.split() for line in disabled), name
    assert log.index(DNS) < log.index('nat --remove')
    assert 'nft delete table ip userrtm_hub' in log
    assert 'daemon-reload' in log
    for name in ('usr/local/sbin/userrtm-dns-router', 'usr/local/sbin/' + HUB, SYSTEM + DNS + '.d/90-userrtm-nat.conf',
                 SYSTEM + 'ocserv.service.d/80-userrtm-jammy.conf'):
        assert not (tree / name).exists()
    for name in ('ssh.service', 'certbot.timer', 'wg-quick@userrtm.service', 'userrtm-tunnel.timer',
                 'ufw ', 'apt ', 'iptables ', 'userrtm-node'):
        assert name not in log
    for name in ('etc/ocserv/ocpasswd', 'etc/ocserv/passwd', 'etc/ocserv/config-per-user/demo',
                 'etc/ocserv-panel/users.json', 'var/lib/ocserv-panel/panel.db', 'var/lib/ocserv-panel/backup.tar',
                 'etc/letsencrypt/live/test/cert.pem', 'opt/ocserv-panel/notes', SYSTEM + 'userrtm-tunnel.timer',
                 SYSTEM + DNS + '.d/custom.conf', SYSTEM + 'ssh.service'):
        assert (tree / name).is_file(), name


def test_remove_without_hub_preserves_independent_wireguard(tree):
    for suffix in ('.timer', '.service'):
        (tree / SYSTEM / (HUB + suffix)).unlink()
    (tree / 'etc/ocserv-panel/tunnel-hub.json').unlink()
    result, log = uninstall(tree)
    assert result.returncode == 0 and 'wg-quick' not in log and 'nft ' not in log
    assert (tree / 'etc/wireguard/userrtm-hub.conf').exists()


@pytest.mark.parametrize('option', [{'FAIL': DNS}, {'STUCK': '1'}, {'BUSY': '1'}])
def test_failure_never_unlinks_files_or_removes_protection(tree, option):
    result, log = uninstall(tree, **option)
    assert result.returncode != 0
    assert 'nat --remove' not in log
    assert (tree / SYSTEM / DNS).exists()
    assert (tree / 'usr/local/sbin/ocserv-panel-helper').exists()


@pytest.mark.parametrize('condition', ['cancel', 'pending', 'symlink', 'custom'])
def test_safety_gate_before_stopping_any_service(tree, condition):
    if condition == 'pending':
        put(tree, 'etc/ocserv/userrtm-panel-update-backup-pending.json')
    if condition == 'custom':
        put(tree, SYSTEM + DNS, 'ExecStart=/bin/false\n')
    if condition == 'symlink':
        (tree / SYSTEM / DNS).unlink()
        (tree / SYSTEM / DNS).symlink_to(tree / SYSTEM / 'ssh.service')
    result, log = uninstall(tree, 'NO' if condition == 'cancel' else 'DELETE ANYCONNECT PANEL')
    assert (result.returncode == 0) == (condition == 'cancel')
    assert not re.search(r'(?m)^(disable|stop|nat|apt|ufw) ', log)
    assert (tree / SYSTEM / 'ocserv-panel.service').exists()


def test_missing_unit_with_live_dns_keeps_nat_protection(tree):
    (tree / SYSTEM / DNS).unlink()
    result, log = uninstall(tree, STUCK='1')
    assert result.returncode != 0 and 'nat --remove' not in log
    assert (tree / 'usr/local/sbin/userrtm-dns-router').exists()


@pytest.mark.parametrize('case', ['dropin', 'wireguard', 'pam', 'service'])
def test_unrecognized_target_blocks_removal_before_stopping_any_service(tree, case):
    if case == 'dropin':
        (tree / SYSTEM / 'ocserv-panel.service.d').symlink_to(tree / SYSTEM / 'ocserv.service.d')
    elif case == 'wireguard':
        put(tree, 'etc/wireguard/userrtm-hub.conf', 'Address = 192.0.2.1/24\n')
    elif case == 'pam':
        put(tree, 'etc/pam.d/ocserv', 'auth include ocserv-panel-web-login\naccount include ocserv-panel-web-login\n')
    else:
        put(tree, 'etc/ocserv/ocserv.conf', '# connect-script = /usr/local/sbin/ocserv-panel-traffic\n')
    result, log = uninstall(tree)
    assert result.returncode != 0
    assert not re.search(r'(?m)^(disable|stop|nat|apt|ufw) ', log)
    assert (tree / SYSTEM / 'ocserv-panel.service').exists()


def test_preserve_non_panel_files_and_foreign_deploy_hook(tree):
    hook = put(tree, 'etc/letsencrypt/renewal-hooks/deploy/restart-ocserv-services', 'echo local\n')
    logo = put(tree, 'opt/ocserv-panel/static/my-logo.png')
    stock = put(tree, 'opt/ocserv-panel/static/app.js')
    result, _ = uninstall(tree)
    assert result.returncode == 0
    assert hook.read_text() == 'echo local\n' and logo.read_text() == 'keep'
    assert not stock.exists()


def test_restore_managed_pam_and_preserve_unrecognized_nft_table(tree):
    pam = put(tree, 'etc/pam.d/ocserv', 'auth include ocserv-panel-web-login\naccount include ocserv-panel-web-login\n')
    put(tree, 'etc/ocserv-panel/pam-ocserv.original', 'original\n')
    hook = put(tree, 'etc/letsencrypt/renewal-hooks/deploy/restart-ocserv-services',
               'exec /usr/bin/python3 -I /opt/ocserv-panel/update_panel.py --renew-certificate vpn.test\n')
    result, log = uninstall(tree, CUSTOM_NFT='1')
    assert result.returncode == 0 and pam.read_text() == 'original\n'
    assert not hook.exists() and 'nft delete' not in log


@pytest.mark.parametrize('name', ['ocserv-panel-update.lock', 'userrtm-panel-install.lock'])
def test_install_or_update_in_progress(tree, name):
    with (tree / 'run' / name).open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        result, log = uninstall(tree)
        assert result.returncode != 0 and not log
