"""Update the installed panel from an official GitHub release, preserving VPS settings."""
import argparse
import base64
import fcntl
import hashlib
import http.client
import io
import json
import os
import re
import runpy
import secrets
import shutil
import ssl
import stat
import sys
import subprocess
import tarfile
import tempfile
import time
import zlib
from contextlib import ExitStack
from pathlib import Path
from urllib.request import Request, urlopen

REPO = "userrtm/userrtm-anyconnect-panel"
TUNNEL_POLICY_VERSION = 1
MULTI_TUNNEL_ACCESS = 1
NODE_ACCESS_VERSION = 1
APP = Path("/opt/ocserv-panel")
PRIVATE_RECOVERY = Path("/var/lib/userrtm-panel-recovery")
CONFIG = Path("/etc/ocserv/ocserv.conf")
STATUS = Path("/etc/ocserv-panel/update-status.json")
HOOK = "/usr/local/sbin/ocserv-panel-traffic"
UNIT = Path("/etc/systemd/system/ocserv-panel-update.service")
PANEL_UNIT = Path("/etc/systemd/system/ocserv-panel.service")
DNS_ROUTER_UNIT = Path("/etc/systemd/system/userrtm-dns-router.service")
BACKUP_UNIT = Path("/etc/systemd/system/userrtm-panel-backup.service")
BACKUP_TIMER = Path("/etc/systemd/system/userrtm-panel-backup.timer")
PANEL_SPEED_ACCESS = Path("/etc/systemd/system/ocserv-panel.service.d/90-userrtm-speed.conf")
VERSION_RE = re.compile(r"(0|[1-9]\d{0,3})\.(0|[1-9]\d{0,3})\.(0|[1-9]\d{0,3})")
FILES = {
    "scripts/tunnel-hub.py": Path("/usr/local/sbin/userrtm-tunnel-hub"),
    "VERSION": APP / "VERSION",
    "app.py": APP / "app.py",
    "update_panel.py": APP / "update_panel.py",
    "templates/index.html": APP / "templates/index.html",
    "templates/login.html": APP / "templates/login.html",
    "static/app.js": APP / "static/app.js",
    "static/style.css": APP / "static/style.css",
    "static/openconnect-icon.png": APP / "static/openconnect-icon.png",
    "static/cisco-secure-client-icon.png": APP / "static/cisco-secure-client-icon.png",
    "static/userrtm-vpn-logo.svg": APP / "static/userrtm-vpn-logo.svg",
    "helper/ocserv-panel-helper": Path("/usr/local/sbin/ocserv-panel-helper"),
    "helper/dns-router.py": Path("/usr/local/sbin/userrtm-dns-router"),
    "helper/panel-traffic": Path(HOOK),
    "scripts/any-menu.sh": Path("/usr/local/bin/any"),
    "scripts/ocserv-nat": Path("/usr/local/sbin/ocserv-nat"),
}
UNIT_TEXT = """[Unit]
Description=UserrTM AnyConnect Panel software update
After=network-online.target
Wants=network-online.target

[Service]
Type=oneshot
ExecStart=/usr/bin/python3 -I /opt/ocserv-panel/update_panel.py --online
TimeoutStartSec=240
UMask=0022
"""
DNS_ROUTER_UNIT_TEXT = """[Unit]
Description=UserrTM per-domain VPN DNS router
After=network-online.target ocserv.service
Wants=network-online.target

[Service]
Type=simple
ExecStart=/usr/bin/python3 -I /usr/local/sbin/userrtm-dns-router
Restart=on-failure
RestartSec=2
User=root
Group=root
NoNewPrivileges=true
ProtectSystem=strict
ProtectHome=true
ReadWritePaths=/etc/ocserv-panel
PrivateTmp=true

[Install]
WantedBy=multi-user.target
"""
# Older updaters only fetch the existing FILES allowlist. Include both
# generated helpers here and verify parity with the installer in CI.
DNS_GUARD_TEXT = b"""[Unit]
Requires=ocserv-nat.service
After=ocserv-nat.service

[Service]
ReadWritePaths=-/run/xtables.lock
ExecStartPre=/usr/local/sbin/ocserv-nat --check
"""
CERT_SYNC_TEXT = b"""#!/usr/bin/env bash
set -Eeuo pipefail
LINEAGE="${1:?Usage: ocserv-panel-sync-cert /etc/letsencrypt/live/<domain>}"
[[ -r "$LINEAGE/fullchain.pem" && -r "$LINEAGE/privkey.pem" ]] || {
  echo "Certificate or private key is unavailable in $LINEAGE" >&2
  exit 1
}
tls=/etc/ocserv-panel/tls
stage="$(mktemp -d "$tls/.sync.XXXXXX")"
trap 'rm -rf -- "$stage"' EXIT
for pem in fullchain.pem privkey.pem; do
  [[ ! -L "$tls/$pem" ]]
  install -o root -g ocserv-panel -m 0640 "$LINEAGE/$pem" "$stage/$pem"
done
/usr/bin/python3 -I -c 'import ssl,sys; ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER).load_cert_chain(
    sys.argv[1], sys.argv[2], password=b"")' "$stage/fullchain.pem" "$stage/privkey.pem"
openssl x509 -in "$stage/fullchain.pem" -noout -checkend 0 >/dev/null
if [[ -f $tls/fullchain.pem ]]; then cp -p "$tls/fullchain.pem" "$stage/previous"; fi
mv -fT "$stage/fullchain.pem" "$tls/fullchain.pem"
if ! mv -fT "$stage/privkey.pem" "$tls/privkey.pem"; then
  if [[ -f $stage/previous ]]; then mv -fT "$stage/previous" "$tls/fullchain.pem"
  else rm -f "$tls/fullchain.pem"; fi
  exit 1
fi
"""
# Exact generated ocserv-panel-sync-cert from the previous installer.
LEGACY_SYNC_SHA256 = 'fd6c35044d54a62b91fdc8cd4957312d8bf6dc037738cf5f7659227d9f74562d'

BACKUP_UNIT_TEXT = """[Unit]
Description=Send a scheduled AnyConnect panel backup to Telegram when due
After=network-online.target
Wants=network-online.target

[Service]
Type=oneshot
ExecStart=/usr/local/sbin/ocserv-panel-helper --telegram-backup
UMask=0077
"""
BACKUP_TIMER_TEXT = """[Unit]
Description=Check whether a Telegram panel backup is due

[Timer]
OnBootSec=1h
OnUnitActiveSec=1h
Persistent=true
AccuracySec=1min
Unit=userrtm-panel-backup.service

[Install]
WantedBy=timers.target
"""
PANEL_SPEED_ACCESS_TEXT = ""
SPEED_SYSCTL = Path("/etc/sysctl.d/90-userrtm-speed.conf")
BBR_MODULES_LOAD = Path("/etc/modules-load.d/userrtm-bbr.conf")


NODE_ROOT = Path("/usr/local/lib/userrtm-node")
NODE_STATE = Path("/etc/ocserv-node")
NODE_SYNC_LOCK = Path("/run/ocserv-node/sync.lock")
NODE_INSTALL_LOCK = Path("/run/userrtm-node-install.lock")
NODE_FILES = {
    "VERSION": "VERSION",
    "update_panel.py": "update_panel.py",
    "scripts/node-agent.py": "any-node",
    "scripts/ocserv-nat": "ocserv-nat",
    "helper/panel-traffic": "ocserv-panel-traffic",
    "helper/ocserv-panel-helper": "ocserv-node-connectivity",
}


def version_number(version):
    if not VERSION_RE.fullmatch(version):
        raise ValueError("Invalid release version.")
    return tuple(map(int, version.split(".")))


def github_read(url, limit):
    request = Request(url, headers={
        "Accept": "application/vnd.github+json", "User-Agent": "UserrTM-panel-updater",
    })
    try:
        with urlopen(request, timeout=5) as response:
            if response.geturl() != url:
                raise ValueError("Unexpected release metadata origin.")
            data = response.read(limit + 1)
    except http.client.HTTPException as exc:
        raise ValueError("Incomplete response while checking the release.") from exc
    if len(data) > limit:
        raise ValueError("Release metadata is too large.")
    return data


def api_json(path):
    result = json.loads(github_read(f"https://api.github.com/repos/{REPO}/{path}", 1024 * 1024))
    if not isinstance(result, dict):
        raise ValueError("Invalid GitHub response.")
    return result


def update_candidate():
    """Resolve the same tested release for panel checks, installs and managed nodes.

    The release is created in the last job of tunnel-validation. Until that
    workflow finishes successfully, even a visible GitHub release is ineligible.
    Never fall back to a branch if any of the checks below is unavailable.
    """
    release = api_json("releases/latest")
    tag = release.get("tag_name")
    if (release.get("draft") is not False or release.get("prerelease") is not False
            or not release.get("published_at") or not isinstance(tag, str)
            or not tag.startswith("v") or not tag.isascii()):
        raise ValueError("No published stable release was found.")
    version = tag[1:]
    version_number(version)

    # Our release job creates a lightweight tag at the tested commit.
    ref = api_json(f"git/ref/tags/{tag}")
    obj = ref.get("object")
    if (ref.get("ref") != f"refs/tags/{tag}" or not isinstance(obj, dict)
            or obj.get("type") != "commit" or not isinstance(obj.get("sha"), str)
            or not re.fullmatch(r"[0-9a-f]{40}", obj["sha"])
            or release.get("target_commitish") not in (obj["sha"], "main")):
        raise ValueError("The release tag does not match the published commit.")
    revision = obj["sha"]
    workflow = "tunnel-validation.yml"
    runs = api_json(f"actions/workflows/{workflow}/runs?branch=main&event=push"
                    f"&head_sha={revision}&per_page=1").get("workflow_runs")
    expected = {"event": "push", "head_branch": "main", "head_sha": revision,
                "status": "completed", "conclusion": "success"}
    path = f".github/workflows/{workflow}"
    paths = (path, path + "@main", path + "@refs/heads/main", path + "@" + revision)
    if (not isinstance(runs, list) or not runs or not isinstance(runs[0], dict)
            or runs[0].get("path") not in paths
            or any(runs[0].get(k) != v for k, v in expected.items())):
        raise ValueError("The release has no verified successful main workflow.")
    declared = github_read(f"https://raw.githubusercontent.com/{REPO}/{revision}/VERSION", 32)
    if declared.decode("ascii").strip() != version:
        raise ValueError("The package version does not match its release tag.")
    return version, revision


def latest_release():
    return update_candidate()[0]


def writer_identity(pid):
    """Distinguish a surviving updater from a reused PID, including after a reboot."""
    try:
        fields = Path(f'/proc/{pid}/stat').read_text().rsplit(')', 1)[1].split()
        if fields[0] == 'Z':
            return ''
        return Path('/proc/sys/kernel/random/boot_id').read_text().strip() + ':' + fields[19]
    except FileNotFoundError:
        return ''
    except (OSError, UnicodeError, IndexError):
        return None  # Restricted procfs: retain the existing stale-job fallback.


def read_status():
    try:
        status = json.loads(STATUS.read_text())
        if not isinstance(status, dict):
            return {"phase": "idle"}
        pid, identity = status.pop('pid', None), status.pop('writer', None)
        if status.get('phase') == 'running':
            live = writer_identity(pid) if type(pid) is int and pid > 0 and identity else None
            if (live != identity if live is not None else time.time() - status.get("updated_at", 0) > 300):
                status["phase"] = "interrupted"
        return status
    except (OSError, ValueError, TypeError):
        return {"phase": "idle"}


def sync_directory(path):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def replace_file(destination, contents, mode, owner=(0, 0)):
    with tempfile.NamedTemporaryFile(dir=destination.parent, prefix=f'.{destination.name}-', delete=False) as temporary:
        path = Path(temporary.name)
        try:
            temporary.write(contents)
            temporary.flush()
            os.fchmod(temporary.fileno(), mode)
            os.fchown(temporary.fileno(), *owner)
            os.fsync(temporary.fileno())
            os.replace(path, destination)
            sync_directory(destination.parent)
        finally:
            path.unlink(missing_ok=True)


def update_status(phase, version="", error="", *, stage="", run_id=""):
    writer = {'pid': os.getpid(), 'writer': writer_identity(os.getpid())} if phase == 'running' else {}
    replace_file(STATUS, json.dumps({**writer, "phase": phase, "version": version, "error": error,
                                     "stage": stage, "run_id": run_id,
                                     "updated_at": int(time.time())}).encode(), 0o644)


def ignore_progress(stage):
    pass


def fetch_release(version, revision, destination, *, report=ignore_progress, files=None):
    url = f"https://codeload.github.com/{REPO}/tar.gz/{revision}"
    with urlopen(url, timeout=12) as response:
        if response.geturl() != url:
            raise ValueError("Unexpected release download origin.")
        archive = response.read(8 * 1024 * 1024 + 1)
    if len(archive) > 8 * 1024 * 1024:
        raise ValueError("Release archive is too large.")
    report("validating")
    bundle = destination / "release.tar.gz"
    bundle.write_bytes(archive)
    expected = set(files) if files is not None else set(FILES) | {"requirements.txt"}
    extracted = set()
    with tarfile.open(bundle, "r:gz") as tar:
        for index, entry in enumerate(tar):
            if index > 500 or entry.size > 8 * 1024 * 1024:
                raise ValueError("Unexpected release archive contents.")
            relative = entry.name.partition("/")[2]
            if relative in expected:
                if not entry.isfile() or relative in extracted:
                    raise ValueError("Release contains duplicate or invalid files.")
                target = destination / relative
                target.parent.mkdir(parents=True, exist_ok=True)
                with tar.extractfile(entry) as data, target.open("wb") as output:
                    shutil.copyfileobj(data, output)
                extracted.add(relative)
    if extracted != expected or (destination / "VERSION").read_text().strip() != version:
        raise ValueError("Release package is incomplete or does not match its version.")


def command(*args, check=True, timeout=35):
    return subprocess.run(args, check=check, timeout=timeout, text=True, capture_output=True)


ADGUARD_LEGACY_IP = "10.254.53.1"


def remove_legacy_adguard_dns(text):
    """Remove only the former local AdGuard resolver; preserve all other DNS entries."""
    parts = re.split(r"(?m)(^[ \t]*\[vhost:[^\n]+\][^\n]*\n)", text)
    changed = False
    directive = re.compile(r"(?m)^[ \t]*dns[ \t]*=[^\n]*(?:\n|$)")
    value_pattern = re.compile(r"^[ \t]*dns[ \t]*=[ \t]*([^\s#;]+)", re.M)
    for index in range(0, len(parts), 2):
        section = parts[index]
        values = value_pattern.findall(section)
        if ADGUARD_LEGACY_IP not in values:
            continue
        kept = [value for value in values if value != ADGUARD_LEGACY_IP]
        if index == 0 and not kept:
            kept = ["1.1.1.1", "1.0.0.1"]
        first = directive.search(section)
        replacement = "".join(f"dns = {value}\n" for value in kept)
        if first:
            section = section[:first.start()] + replacement + directive.sub("", section[first.end():])
        parts[index] = section
        changed = True
    return "".join(parts), changed


def remove_legacy_adguard_installation():
    """Remove the old panel-managed AdGuard service without changing other DNS settings."""
    unit = Path("/etc/systemd/system/userrtm-adguard.service")
    enabled_site = Path("/etc/nginx/sites-enabled/userrtm-adguard")
    available_site = Path("/etc/nginx/sites-available/userrtm-adguard")
    artifacts = (
        unit, enabled_site, available_site, Path("/opt/userrtm-adguard"),
        Path("/var/lib/userrtm-adguard"), Path("/etc/ocserv-panel/adguard-password"),
        Path("/etc/ocserv-panel/adguard-install.json"), Path("/etc/ocserv-panel/adguard-auto-dns"),
    )
    if not any(path.exists() or path.is_symlink() for path in artifacts):
        return

    for service in ("userrtm-adguard-install.service", "userrtm-adguard.service"):
        command("systemctl", "disable", "--now", service, check=False, timeout=30)

    iptables = ("iptables", "-w", "5")
    for protocol in ("udp", "tcp"):
        rule = ("-d", ADGUARD_LEGACY_IP + "/32", "-p", protocol, "--dport", "53",
                "-j", "USERRTM_ADGUARD_DNS")
        for _ in range(16):
            if command(*iptables, "-C", "INPUT", *rule, check=False).returncode:
                break
            if command(*iptables, "-D", "INPUT", *rule, check=False).returncode:
                break
    command(*iptables, "-F", "USERRTM_ADGUARD_DNS", check=False)
    command(*iptables, "-X", "USERRTM_ADGUARD_DNS", check=False)
    command("ip", "address", "del", ADGUARD_LEGACY_IP + "/32", "dev", "lo", check=False)

    for path in (enabled_site, available_site):
        if path.is_symlink() or path.is_file():
            path.unlink(missing_ok=True)
    for path in artifacts:
        if path.is_dir() and not path.is_symlink():
            shutil.rmtree(path, ignore_errors=True)
        else:
            path.unlink(missing_ok=True)

    command("systemctl", "daemon-reload", check=False)
    if shutil.which("nginx") and command("systemctl", "is-active", "--quiet", "nginx.service", check=False).returncode == 0:
        config_ok = command("nginx", "-t", check=False)
        if config_ok.returncode == 0:
            command("systemctl", "reload", "nginx.service", check=False)

    if shutil.which("ufw"):
        status = command("ufw", "status", check=False)
        if "Status: active" in status.stdout:
            command("ufw", "--force", "delete", "allow", "9443/tcp", check=False)

    command("userdel", "--remove", "userrtm-adguard", check=False, timeout=15)


def install_adguard_access():
    """Compatibility for the 1.7.26 updater; this now removes the retired integration."""
    return remove_legacy_adguard_installation()


MTU_UNIT = Path('/etc/systemd/system/ocserv.service.d/90-userrtm-mtu.conf')
MTU_UNIT_TEXT = "[Service]\nExecStartPre=/usr/bin/python3 -I /opt/ocserv-panel/update_panel.py --mtu-guard\n"
RECOVERY_UNIT = MTU_UNIT.with_name('40-userrtm-recovery.conf')
RECOVERY_UNIT_TEXT = "[Service]\nRestart=on-failure\nRestartSec=5s\n"
CERT_HOOK = Path('/etc/letsencrypt/renewal-hooks/deploy/restart-ocserv-services')
CERT_DIR = Path('/etc/letsencrypt/live')
CONFIG_LOCK = Path('/run/ocserv-panel-update.lock')


def managed_cert_hook():
    if not CERT_HOOK.is_file() or CERT_HOOK.is_symlink():
        return None
    content = CERT_HOOK.read_text()
    pattern = (r'#!/bin/sh\nset -eu\nif \[ "\$\{RENEWED_LINEAGE:-\}" = '
               r'"/etc/letsencrypt/live/([A-Za-z0-9.-]+)" \]; then\n'
               r'  /usr/local/sbin/ocserv-panel-sync-cert "\$RENEWED_LINEAGE"\nfi\n'
               r'systemctl restart ocserv\.service ocserv-panel\.service( nginx\.service)?\n')
    match = re.fullmatch(pattern, content)
    if match:
        renew = f'/usr/bin/python3 -I /opt/ocserv-panel/update_panel.py --renew-certificate {match[1]}'
        if match[2]:
            return (f'#!/bin/sh\nset -eu\n{renew}\n'
                    'if systemctl is-active --quiet nginx.service; then systemctl reload nginx.service; fi\n').encode()
        return f'#!/bin/sh\nexec {renew}\n'.encode()
    return None


def dns_guard_path():
    return DNS_ROUTER_UNIT.with_name(DNS_ROUTER_UNIT.name + '.d') / '90-userrtm-nat.conf'


def cert_sync_path():
    return FILES['helper/ocserv-panel-helper'].with_name('ocserv-panel-sync-cert')


def check_addon_parent(path):
    directory = path.parent
    if directory.is_symlink() or (directory.exists() and (
            not directory.is_dir() or directory.stat().st_uid != os.getuid() or directory.stat().st_mode & 0o022)):
        raise ValueError(f'Unsafe service file directory: {directory}')


def service_addons():
    """Upgrade only missing or recognized stock files. Respect masks and local overrides."""
    guard, sync = dns_guard_path(), cert_sync_path()
    changes = {}
    check_addon_parent(guard)
    check_addon_parent(sync)
    if not (guard.exists() or guard.is_symlink() or DNS_ROUTER_UNIT.is_symlink()):
        changes[guard] = (DNS_GUARD_TEXT, 0o644)
    if not sync.is_symlink() and (not sync.exists() or
            sync.is_file() and sync.stat().st_size <= 8192 and
            hashlib.sha256(sync.read_bytes()).hexdigest() == LEGACY_SYNC_SHA256):
        if sync.exists() and sync.stat().st_uid != os.getuid():
            raise ValueError('Unsafe certificate sync script owner.')
        changes[sync] = (CERT_SYNC_TEXT, 0o750)
    return changes


def managed_service_changes():
    changes = {MTU_UNIT: (MTU_UNIT_TEXT.encode(), 0o644), UNIT: (UNIT_TEXT.encode(), 0o644),
               DNS_ROUTER_UNIT: (DNS_ROUTER_UNIT_TEXT.encode(), 0o644),
               BACKUP_UNIT: (BACKUP_UNIT_TEXT.encode(), 0o644),
               BACKUP_TIMER: (BACKUP_TIMER_TEXT.encode(), 0o644),
               PANEL_SPEED_ACCESS: (PANEL_SPEED_ACCESS_TEXT.encode(), 0o644),
               RECOVERY_UNIT: (RECOVERY_UNIT_TEXT.encode(), 0o644)}
    changes.update(service_addons())
    hook = managed_cert_hook()
    if hook:
        changes[CERT_HOOK] = (hook, 0o755)
    return {path: desired for path, desired in changes.items()
            if not path.is_file() or path.read_bytes() != desired[0]}


def reload_ocserv():
    command('systemctl', 'kill', '--kill-who=main', '--signal=HUP', 'ocserv.service', timeout=10)
    command('systemctl', 'is-active', '--quiet', 'ocserv.service', timeout=5)


def renew_certificate(primary):
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9.-]*', primary):
        raise ValueError('Invalid primary certificate lineage.')
    lineage = Path(os.environ.get('RENEWED_LINEAGE', '/'))
    if lineage.parent != CERT_DIR:
        return
    with CONFIG_LOCK.open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        paths = re.findall(r'(?m)^\s*server-cert\s*=\s*"?([^"\s#;]+)', CONFIG.read_text())
        if str(lineage / 'fullchain.pem') in paths:
            command('ocserv', '-t', '-c', str(CONFIG))
            if service_active('ocserv.service'):
                reload_ocserv()
        if lineage.name == primary:
            command('/usr/local/sbin/ocserv-panel-sync-cert', str(lineage))
            if service_active('ocserv-panel.service'):
                command('systemctl', 'restart', 'ocserv-panel.service')


def mtu_guard():
    original = CONFIG.read_bytes()
    text = original.decode()
    # Removing a vhost during an ocserv reload can crash the active VPN.
    # This hook runs in ExecStartPre. Confirm the daemon has not started yet.
    begin = '# BEGIN UserrTM retired ingress vhosts\n'
    end = '# END UserrTM retired ingress vhosts\n'
    if text.count(begin) == text.count(end) == 1:
        outer = '# BEGIN UserrTM ingress vhosts\n'
        start = text.index(begin)
        finish = text.index(end) + len(end)
        if (start < finish and text[:start].endswith('\n') and text[finish - len(end) - 1] == '\n'
                and text[:start].rfind(outer) > text[:start].rfind('# END UserrTM ingress vhosts')
                and text.startswith('# END UserrTM ingress vhosts', finish)
                and text[start + len(begin):finish - len(end)].lstrip().startswith('[vhost:')):
            process = command('systemctl', 'show', '-p', 'MainPID', '--value', 'ocserv.service',
                              check=False, timeout=5)
            if process.returncode == 0 and process.stdout.strip() == '0':
                text = text[:start] + text[finish:]
    # Upgrading the panel alone must leave the running daemon's config intact.
    # Convert the old port copies only at start, with the new daemon installed.
    if has_vhost_udp(text) and modern_vhost_udp():
        normalized = remove_vhost_udp_ports(text)
        if normalized != text:
            process = command('systemctl', 'show', '-p', 'MainPID', '--value', 'ocserv.service',
                              check=False, timeout=5)
            if process.returncode or process.stdout.strip() != '0':
                raise RuntimeError('Cannot migrate UDP listeners while ocserv may be running.')
            text = normalized
    # The boot hook must not undo the administrator's MTU after an update.
    sections = re.split(r"(?m)(?=^[ \t]*\[|^# BEGIN UserrTM ingress vhosts$)", text, maxsplit=1)
    if not re.search(r"(?m)^[ \t]*mtu[ \t]*=", sections[0]):
        sections[0] = sections[0].rstrip("\n") + "\nmtu = 1320\n"
    candidate = "".join(sections).encode()
    if candidate == original:
        return
    stat = CONFIG.stat()
    owner = (stat.st_uid, stat.st_gid)
    with tempfile.NamedTemporaryFile(dir=CONFIG.parent) as staged:
        staged.write(candidate)
        staged.flush()
        command('ocserv', '-t', '-c', staged.name)
    if CONFIG.read_bytes() != original:
        raise RuntimeError('VPN configuration changed during startup validation.')
    backup = CONFIG.with_name(f'{CONFIG.name}.mtu-backup.{time.time_ns()}')
    replace_file(backup, original, 0o600, owner)
    replace_file(CONFIG, candidate, stat.st_mode & 0o777, owner)
    try:
        command('ocserv', '-t', '-c', str(CONFIG))
    except Exception:
        replace_file(CONFIG, original, stat.st_mode & 0o777, owner)
        raise


def setup_unit():
    for path, (content, mode) in managed_service_changes().items():
        path.parent.mkdir(parents=True, exist_ok=True)
        replace_file(path, content, mode)
    command("systemctl", "daemon-reload")
    # The fresh installer enables DNS. Repairing missing backup units must not
    # enable optional services or timers on an existing installation.


def try_enable_bbr_module():
    try:
        result = subprocess.run(['modprobe', 'tcp_bbr'], text=True, capture_output=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        result = subprocess.CompletedProcess(['modprobe', 'tcp_bbr'], 1, '', '')
    controls_path = Path('/proc/sys/net/ipv4/tcp_available_congestion_control')
    controls = controls_path.read_text().split() if controls_path.exists() else []
    available = 'bbr' in controls
    if available and result.returncode == 0:
        try:
            replace_file(BBR_MODULES_LOAD, b'tcp_bbr\n', 0o644)
        except OSError:
            pass
    return available


def speed_sysctl_apply(mode):
    previous_file = SPEED_SYSCTL.read_bytes() if SPEED_SYSCTL.is_file() else None
    previous_mode = SPEED_SYSCTL.stat().st_mode & 0o777 if SPEED_SYSCTL.is_file() else 0o644
    previous_owner = (SPEED_SYSCTL.stat().st_uid, SPEED_SYSCTL.stat().st_gid) if SPEED_SYSCTL.is_file() else (0, 0)
    previous_qdisc = Path('/proc/sys/net/core/default_qdisc').read_text().strip()
    cc_path = Path('/proc/sys/net/ipv4/tcp_congestion_control')
    previous_congestion = cc_path.read_text().strip() if cc_path.exists() else 'cubic'
    use_bbr = try_enable_bbr_module() if mode == 'auto' else mode == 'bbr'
    controls_path = Path('/proc/sys/net/ipv4/tcp_available_congestion_control')
    controls = controls_path.read_text().split() if controls_path.exists() else []
    if use_bbr and 'bbr' not in controls:
        raise RuntimeError('This VPS kernel does not expose BBR.')
    lines = ['net.core.default_qdisc=fq']
    if use_bbr:
        lines.append('net.ipv4.tcp_congestion_control=bbr')
    replace_file(SPEED_SYSCTL, ('\n'.join(lines) + '\n').encode(), 0o644, previous_owner)
    try:
        command('sysctl', '-w', 'net.core.default_qdisc=fq', timeout=10)
        if use_bbr:
            command('sysctl', '-w', 'net.ipv4.tcp_congestion_control=bbr', timeout=10)
    except Exception:
        if previous_file is None:
            SPEED_SYSCTL.unlink(missing_ok=True)
        else:
            replace_file(SPEED_SYSCTL, previous_file, previous_mode, previous_owner)
        command('sysctl', '-w', f'net.core.default_qdisc={previous_qdisc}', check=False, timeout=10)
        command('sysctl', '-w', f'net.ipv4.tcp_congestion_control={previous_congestion}', check=False, timeout=10)
        raise


def speed_sysctl_restore(encoded_file, qdisc, congestion):
    if encoded_file == '-':
        SPEED_SYSCTL.unlink(missing_ok=True)
    else:
        content = base64.urlsafe_b64decode(encoded_file.encode('ascii'))
        if len(content) > 4096:
            raise ValueError('Saved sysctl configuration is invalid.')
        replace_file(SPEED_SYSCTL, content, 0o644)
    if not re.fullmatch(r'[A-Za-z0-9_-]{1,32}', qdisc) or not re.fullmatch(r'[A-Za-z0-9_-]{1,32}', congestion):
        raise ValueError('Saved congestion settings are invalid.')
    command('sysctl', '-w', f'net.core.default_qdisc={qdisc}', timeout=10)
    command('sysctl', '-w', f'net.ipv4.tcp_congestion_control={congestion}', timeout=10)


def enforce_mtu(text):
    """Normalize MTU in global and virtual-host sections, preserving other settings."""
    parts = re.split(r"(?m)(^[ \t]*\[[^\n]+\][^\n]*\n)", text)
    for index in range(0, len(parts), 2):
        part = parts[index]
        pattern = r"(?m)^[ \t]*#?[ \t]*mtu[ \t]*=[^\n]*(?:\n|$)"
        matches = list(re.finditer(pattern, part))
        if matches:
            first = matches[0]
            part = part[:first.start()] + "mtu = 1320\n" + re.sub(pattern, "", part[first.end():])
        elif index == 0:
            part = part.rstrip("\n") + "\nmtu = 1320\n"
        parts[index] = part
    return "".join(parts)


def has_vhost_udp(text):
    section = re.search(r'(?im)^[ \t]*\[vhost:', text)
    return bool(section and re.search(r'(?im)^[ \t]*udp-port[ \t]*=', text[section.end():]))


def remove_vhost_udp_ports(text):
    """Drop only copies of the global UDP listener. Refuse ambiguous migrations."""
    output = []
    global_ports = set()
    scope = 'global'
    for line in text.splitlines(keepends=True):
        if line.lstrip().startswith('['):
            scope = 'vhost' if line.lstrip().lower().startswith('[vhost:') else 'other'
        if re.match(r'^[ \t]*udp-port[ \t]*=', line, re.I):
            value = re.fullmatch(r'("?)0*([0-9]{1,5})\1\s*(?:[#;].*)?', line.partition('=')[2].strip())
            port = int(value[2]) if value and int(value[2]) <= 65535 else None
            if scope == 'global':
                global_ports.add(port)
            elif scope == 'vhost':
                if port is None or global_ports != {port}:
                    raise ValueError('Cannot migrate a vhost udp-port that differs from the global listener.')
                continue
        output.append(line)
    return ''.join(output)


def ocserv_version(binary='ocserv'):
    result = command(binary, '--version', check=False, timeout=5)
    match = re.search(r'(?im)^[ \t]*(?:OpenConnect VPN Server|ocserv)[ \t]+v?(\d+)\.(\d+)\.(\d+)',
                      (result.stdout or '') + '\n' + (result.stderr or ''))
    return tuple(map(int, match.groups())) if match and not result.returncode else None


def modern_vhost_udp():
    try:
        version = ocserv_version()
        return version is not None and version >= (1, 4, 1)
    except (OSError, subprocess.SubprocessError):
        return False


def check_ocserv(binary):
    """Test a local candidate executable without installing it or changing the running service."""
    version = ocserv_version(binary)
    if version is None:
        raise ValueError('Cannot identify the candidate ocserv version.')
    original = CONFIG.read_bytes().decode()
    text = remove_vhost_udp_ports(original) if version >= (1, 4, 1) else original
    with tempfile.NamedTemporaryFile(dir=CONFIG.parent) as staged:
        staged.write(text.encode())
        staged.flush()
        command(binary, '-t', '-c', staged.name)
    if CONFIG.read_bytes() != original.encode():
        raise RuntimeError('VPN configuration changed during the check. Run the check again.')
    return {'version': '.'.join(map(str, version)),
            'vhosts': len(re.findall(r'(?im)^[ \t]*\[vhost:[^\]\n]+\]', text)),
            'udp_copies_removed': len(original.splitlines()) - len(text.splitlines())}


def ocserv_configuration(text):
    # Older releases added a marked block and copied its entries into managed ingress hosts.
    old_rules = re.compile(r"(?ms)^# BEGIN UserrTM direct IPv4 routes\n(.*?)^# END UserrTM direct IPv4 routes\n?")
    removed = {line.strip() for match in old_rules.finditer(text) for line in match[1].splitlines()
               if line.startswith("no-route = ")}
    text = old_rules.sub("", text)
    if removed:
        managed_ingress = re.compile(r"(?ms)(^# BEGIN UserrTM ingress vhosts\n)(.*?)(^# END UserrTM ingress vhosts$)")
        text = managed_ingress.sub(lambda match: match[1] + "".join(
            line for line in match[2].splitlines(keepends=True) if line.strip() not in removed
        ) + match[3], text)
    section = re.search(r"(?m)^(?:[ \t]*\[|# BEGIN UserrTM ingress vhosts$)", text)
    end = section.start() if section else len(text)
    global_config, vhosts = text[:end], text[end:]
    global_config, count = re.subn(r"(?m)^[ \t]*use-occtl[ \t]*=[^\n]*$", "use-occtl = true", global_config)
    if not count:
        global_config = global_config.rstrip() + "\nuse-occtl = true\n"
    for name in ("connect-script", "disconnect-script"):
        if not re.search(rf"(?m)^[ \t]*{name}[ \t]*=", global_config):
            global_config = global_config.rstrip() + f"\n{name} = {HOOK}\n"
    result = enforce_mtu(global_config + vhosts)
    # Older ocserv releases require the duplicated directive for vhost DTLS (#612).
    # Existing upgrader/installer validates the staged result with ocserv -t.
    if has_vhost_udp(result) and modern_vhost_udp():
        return remove_vhost_udp_ports(result)
    return result


def wait_for_panel(version, *, listener=None):
    unit = PANEL_UNIT.read_text()
    bind = re.search(r"--bind(?:=|\s+)(?:0\.0\.0\.0|127\.0\.0\.1):(\d+)\b", unit)
    cert = re.search(r'--certfile(?:=|\s+)"?([^"\s]+)', unit)
    expected_leaf = None
    if cert:
        # The certificate identifies a domain, not the loopback IP. Compare against
        # the configured leaf even when fullchain.pem also contains intermediates.
        leaf = Path(cert[1]).read_text().partition("-----END CERTIFICATE-----")
        expected_leaf = ssl.PEM_cert_to_DER_cert(leaf[0] + leaf[1])
    if not bind:
        raise RuntimeError("Could not determine the existing panel port.")
    deadline = time.monotonic() + 25
    while time.monotonic() < deadline:
        # The loopback health check uses the existing domain certificate.
        connection = http.client.HTTPSConnection("127.0.0.1", listener or int(bind[1]), timeout=2,
                                                 context=ssl._create_unverified_context())
        try:
            connection.connect()
            if expected_leaf and connection.sock.getpeercert(binary_form=True) != expected_leaf:
                raise ssl.SSLError("The running panel's TLS certificate differs from its configured certificate.")
            connection.request("GET", "/_local_health")
            response = connection.getresponse()
            payload = json.loads(response.read(4096)) if response.status == 200 else {}
            if isinstance(payload, dict) and payload.get("version") == version:
                return
        except (OSError, ValueError, http.client.HTTPException):
            pass
        finally:
            connection.close()
        time.sleep(1)
    raise RuntimeError("The panel did not start with the new version.")


# Keep the pending state in the unit itself. A reboot or SSH disconnect
# must never leave the old bind and the transition record out of step.
PORT_MARK = re.compile(r'^# UserrTM staged panel port (\d+) (\d+) (\d+)\n', re.M)
PANEL_DATA = Path('/var/lib/ocserv-panel/network.json')
PANEL_SETTINGS = Path('/etc/ocserv-panel')
AGENT_FILES = {
    'node': (NODE_STATE / 'node.json', NODE_SYNC_LOCK),
    'gateway': (Path('/etc/userrtm-tunnel/gateway.json'), Path('/run/userrtm-tunnel/sync.lock')),
}


def rewrite_existing(path, original, data):
    if path.is_symlink() or path.read_bytes() != original:
        raise RuntimeError(f'{path.name} değişti. İşlemi yeniden kontrol edin.')
    info = path.stat()
    replace_file(path, data, info.st_mode & 0o777, (info.st_uid, info.st_gid))


def agent_panel_cert(host, address, port):
    # No agent credentials, redirects or proxies during the probe. Respect
    # the gateway's pinned address while verifying TLS against its DNS name.
    import socket
    context = ssl.create_default_context()
    with socket.create_connection((address or host, port), timeout=6) as stream:
        with context.wrap_socket(stream, server_hostname=host) as tls:
            cert = tls.getpeercert(binary_form=True)
            client = http.client.HTTPSConnection(host, port, timeout=6, context=context)
            client.sock = tls
            try:
                client.request('GET', '/login', headers={'X-Check-Panel-Port': str(port)})
                with client.getresponse() as response:
                    if response.status != 200 or response.getheader('X-Panel-Listener') != str(port):
                        raise RuntimeError(f'TCP {port} üzerinde panel doğrulanamadı.')
            finally:
                client.close()
            return cert


def move_agent_port(role, old, new):
    from urllib.parse import urlsplit
    path, lockfile = AGENT_FILES[role]
    if not (1024 <= old <= 65535 and 1024 <= new <= 65535 and old != new):
        raise ValueError('Portlar 1024–65535 arasında ve farklı olmalıdır.')
    with ExitStack() as locks:
        paths = [lockfile, path.with_suffix('.lock')] if role == 'node' else [lockfile]
        for item in paths:
            lock = locks.enter_context(item.open('a'))
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        original = path.read_bytes()
        config = json.loads(original)
        url = urlsplit(config['panel'])
        if (url.scheme != 'https' or not url.hostname or url.username is not None
                or url.path not in ('', '/') or url.query or url.fragment or url.port != old):
            raise ValueError('Kayıtlı panel adresi eşleşmiyor.')
        # The previous verified destination remains usable even if a provider
        # subsequently stops forwarding the new port. Never store an agent key.
        receipt = path.with_suffix('.previous-port')
        cert = agent_panel_cert(url.hostname, config.get('panel_ip'), new)
        fingerprint = hashlib.sha256(cert).hexdigest()
        reverse = [url.hostname, config.get('panel_ip'), new, old, fingerprint]
        if not receipt.exists() or json.loads(receipt.read_bytes()) != reverse:
            if not cert or cert != agent_panel_cert(url.hostname, config.get('panel_ip'), old):
                raise RuntimeError('İki panelin TLS sertifikası aynı değil.')
            reverse[2:4] = old, new
            replace_file(receipt, json.dumps(reverse).encode(), 0o600, (os.getuid(), os.getgid()))
        config['panel'] = url._replace(netloc=url.netloc.rsplit(':', 1)[0] + f':{new}').geturl().rstrip('/')
        rewrite_existing(path, original, json.dumps(config).encode())
    print('Ajan adresi değiştirildi. Sonraki eşitlemeyi panelde 5. seçenekten kontrol edin.')


def pending_port_agents(port, since):
    now = int(time.time())
    pending = []
    for filename, field in [('nodes.json', 'nodes'), ('tunnel.json', 'gateways')]:
        path = PANEL_SETTINGS / filename
        if not path.exists():
            continue
        data = json.loads(path.read_bytes())
        if field == 'gateways' and field not in data:
            # First-generation single-gateway registrations.
            name = data.get('domain') or (data.get('applied') or {}).get('domain')
            data = {field: {name: data} if name else {}}
        for name, state in data[field].items():
            seen = state.get('last_seen') or 0
            active_change = any((state.get(k) or {}).get('expires_at', 0) > now
                                for k in ('change', 'replacement'))
            if active_change or state.get('panel_listener') != port or not (since < seen <= now and now - seen <= 65):
                pending.append(f'{field}/{name}')
    return pending


def check_listeners(ports):
    version = (APP / 'VERSION').read_text().strip()
    for port in ports:
        wait_for_panel(version, listener=port)


def reload_listeners(ports):
    command('systemctl', 'daemon-reload')
    command('systemctl', 'restart', 'ocserv-panel.service')
    check_listeners(ports)


def verify_port_subscription(network):
    helper = runpy.run_path(str(FILES["helper/ocserv-panel-helper"]))
    url = helper['validate_subscription_url'](json.loads(network[1]).get('subscription_base_url') or '')
    if url:
        helper['verify_subscription_origin'](url, require_probe=True)


def switch_listeners(before, after, unit, edited, *, since=None, network=None):
    import signal
    with CONFIG_LOCK.open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if since and pending_port_agents(after[0], since):
            raise RuntimeError('Ajan durumu değişti. İki port da korunuyor.')
        check_listeners(after if since else before)
        # Defer terminal disconnect and cancellation until commit or recovery.
        signals = signal.pthread_sigmask(signal.SIG_BLOCK, {signal.SIGHUP, signal.SIGTERM, signal.SIGINT})
        try:
            rewrite_existing(PANEL_UNIT, unit, edited)
            reload_listeners(after)
            if network:
                verify_port_subscription(network)
            if since:
                # Do not keep the customer lock across a restart. A new
                # registration or a late old-port sync must abort cutover.
                with (PANEL_SETTINGS / 'users.lock').open('a') as users:
                    fcntl.flock(users, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    if pending_port_agents(after[0], since):
                        raise RuntimeError('Ajan durumu değişti.')
                    if network:
                        if PANEL_DATA.read_bytes() != network[0]:
                            raise RuntimeError('Abonelik ayarı değişti. Geçiş durduruldu.')
                        if network[0] != network[1]:
                            rewrite_existing(PANEL_DATA, *network)
        except BaseException:
            if PANEL_UNIT.read_bytes() == edited:
                rewrite_existing(PANEL_UNIT, edited, unit)
                reload_listeners(before)
                print('Önceki panel portları geri yüklendi.')
            raise
        finally:
            signal.pthread_sigmask(signal.SIG_SETMASK, signals)


def change_panel_port():
    from urllib.parse import urlsplit
    unit = PANEL_UNIT.read_bytes()
    text = unit.decode()
    match = PORT_MARK.search(text)
    binds = re.findall(r'--bind 0\.0\.0\.0:(\d+)\b', text)
    if (len(binds) != (2 if match else 1) or text.count('--bind') != len(binds)
            or '--certfile' not in text):
        raise ValueError('Özel servis yapılandırması korundu. Portlar otomatik değiştirilemedi.')
    old = int(binds[0])
    single = f'--bind 0.0.0.0:{old}'
    if not match:
        new = int(input('Yeni panel TCP portu (1024–65535): '))
        if not (1024 <= old <= 65535 and 1024 <= new <= 65535 and old != new):
            raise ValueError('Portlar 1024–65535 arasında ve farklı olmalıdır.')
        if command('ss', '-H', '-lnt', f'sport = :{new}').stdout.strip():
            raise ValueError(f'TCP {new} kullanımda.')
        print(f'UFW ve sağlayıcı tarafında TCP {new} erişimini kontrol edin. Güvenlik duvarı değiştirilmeyecek.')
        print(f'Panel kısa süre yeniden başlayacak. TCP {old} açık kalacak.')
        if input('Başlatmak için BASLAT yazın: ') != 'BASLAT':
            return
        dual = f'{single} --bind 0.0.0.0:{new}'
        staged = f'# UserrTM staged panel port {old} {new} {int(time.time())}\n' + text.replace(single, dual, 1)
        switch_listeners([old], [old, new], unit, staged.encode())
        print(f'TCP {old} ve {new} açık. Önce yeni porttan giriş yapıp ajanları taşıyın. Ardından 5. seçeneği açın.')
        return

    start, new, since = map(int, match.groups())
    dual = f'{single} --bind 0.0.0.0:{new}'
    if old != start or str(new) != binds[1] or dual not in text:
        raise ValueError('Geçiş sırasında servis ayarları değişmiş.')
    print(f'Geçiş sürüyor. TCP {old} ve {new} açık.')
    print('Ajan VPS’inde panelden alınan update_panel.py ile hedef portu ayarlayın.')
    for role in AGENT_FILES:
        print(f'sudo python3 -I update_panel.py --agent-port {role} {old} {new}')
    print('Geri dönmek için ajanlarda portların sırasını ters çevirin.')
    action = input('Yeni adrese giriş yaptıysanız BITIR, eski porta dönmek için GERI, beklemek için Enter: ')
    if action not in ('BITIR', 'GERI'):
        return
    target = new if action == 'BITIR' else old
    pending = pending_port_agents(target, since)
    if pending:
        raise RuntimeError('İki port da korunuyor. Eşitleme veya kurulum bekleniyor: ' + ', '.join(pending))
    network = None
    if target == new and PANEL_DATA.exists():
        original = PANEL_DATA.read_bytes()
        data = json.loads(original)
        url = urlsplit(data.get('subscription_base_url') or '')
        network = original, original
        if url.port == old:
            print(f'Abonelik adresi {url.hostname} da TCP {old} kullanıyor. Önce yeni bağlantıyı deneyin.')
            answer = input('Aboneliği taşımak için TASI, bağımsız bir adresi korumak için KORU, vazgeçmek için Enter: ')
            if answer not in ('TASI', 'KORU'):
                return
            if answer == 'TASI':
                data['subscription_base_url'] = url._replace(netloc=url.netloc.rsplit(':', 1)[0] + f':{new}').geturl()
                network = original, (json.dumps(data, ensure_ascii=False, indent=2) + '\n').encode()
    final = PORT_MARK.sub('', text, count=1).replace(dual, f'--bind 0.0.0.0:{target}', 1)
    switch_listeners([old, new], [target], unit, final.encode(), since=since, network=network)
    print(f'Panel TCP {target} üzerinden çalışıyor. Eski bağlantıları ve kullanılmayan güvenlik duvarı kuralını kontrol edin.')


def check_crypto():
    """Verify the same system interpreter used by the privileged Telegram worker."""
    try:
        from cryptography.hazmat.primitives import hashes
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        from cryptography.hazmat.primitives.kdf.hkdf import HKDF
        from cryptography.hazmat.primitives.kdf.scrypt import Scrypt
        key = Scrypt(salt=os.urandom(16), length=32, n=2**14, r=8, p=1).derive(os.urandom(16))
        per_file = HKDF(algorithm=hashes.SHA256(), length=32, salt=os.urandom(16), info=b'probe').derive(key)
        cipher = AESGCM(per_file)
        nonce = os.urandom(12)
        body = cipher.encrypt(nonce, b"backup", None)
        if cipher.decrypt(nonce, body, None) != b"backup":
            raise ValueError('Encryption self-test failed.')
    except Exception as exc:
        raise RuntimeError('Install Ubuntu python3-cryptography with AES-GCM and scrypt before upgrading.') from exc


def pip_requirements(path):
    # v1.8.30 compares the whole file. Its first transition requires the new
    # installer. Ignore documentation differences only after the system check.
    return [line for line in path.read_bytes().splitlines() if line.strip() and not line.lstrip().startswith(b'#')]


def validate_youtube_bundle(source, version):
    """Validate the DNS controls expected from each package generation."""
    if version_number(version) < (1, 8, 40):
        return
    required = {
        "app.py": (b"/api/youtube", b"api_youtube_agent"),
        "helper/ocserv-panel-helper": (b"youtube_sync", b"youtube_enroll"),
        "static/app.js": (b"/api/youtube",),
        "templates/index.html": (b"yt-create",),
    }
    if version_number(version) >= (1, 8, 42):
        # The private editor has been retired. Check the real public DNS
        # controls and the read-only migration path for previously paired peers.
        required = {
            "app.py": (b'/api/youtube/sync', b'def api_youtube_agent(', b'/api/dns'),
            "helper/ocserv-panel-helper": (b'legacy_agent_stop', b'youtube_sync', b'save_dns'),
            "static/app.js": (b'adguard-preset', b'save-dns', b'dns-test'),
            "templates/index.html": (b'id="adguard-preset"', b'id="dns-input"', b'id="save-dns"'),
        }
    elif version_number(version) >= (1, 8, 41):
        required['app.py'] += (b'dns_only', b'--adguard-')
        required['helper/ocserv-panel-helper'] += (b'dns_only',)
        required['templates/index.html'] += (b'adguard-home', b'adguard-preset')
        required['static/app.js'] += (b'adguard-preset',)
    for name, markers in required.items():
        data = (source / name).read_bytes()
        if not all(marker in data for marker in markers):
            raise RuntimeError("The DNS panel package is incomplete. No update was installed.")


def upgrade(source, *, report=ignore_progress):
    version = (source / "VERSION").read_text().strip()
    installed_version = version_number((APP / "VERSION").read_text().strip())
    if version_number(version) < installed_version:
        raise RuntimeError("This package is older than the installed panel.")
    if pip_requirements(source / "requirements.txt") != pip_requirements(APP / "requirements.txt"):
        raise RuntimeError("This release changes Python dependencies and requires a server-side upgrade.")
    validate_youtube_bundle(source, version)
    for name in ("app.py", "update_panel.py", "helper/ocserv-panel-helper", "helper/dns-router.py", "helper/panel-traffic", "scripts/tunnel-hub.py"):
        code = (source / name).read_bytes()
        compile(code, name, "exec")
    for name in ("scripts/ocserv-nat", "scripts/any-menu.sh"):
        command("bash", "-n", str(source / name))
    changed = {target: ((source / name).read_bytes(), 0o755 if name.startswith(("helper/", "scripts/")) else 0o644)
               for name, target in FILES.items()}
    changed = {path: value for path, value in changed.items()
               if not path.is_file() or path.read_bytes() != value[0]}
    # 1.8.30 already shipped the current unit definitions. Keep local overrides
    # and intentionally masked services, and install only missing files.
    for path, state in managed_service_changes().items():
        if (installed_version < (1, 8, 30) or path in (CERT_HOOK, cert_sync_path())
                or not (path.exists() or path.is_symlink())):
            changed[path] = state
    original_config = CONFIG.read_bytes()
    # Existing 1.8.30 installations already have the transport migration. A
    # software-only update must not reset administrator-selected VPN settings.
    config = original_config
    if installed_version < (1, 8, 30):
        transport = runpy.run_path(str(source / "helper/panel-traffic"))["recovery_config"]
        configure = runpy.run_path(str(source / "update_panel.py"))["ocserv_configuration"]
        cleaned, _ = remove_legacy_adguard_dns(transport(configure(original_config.decode())))
        config = cleaned.encode()
    if config != original_config:
        changed[CONFIG] = (config, CONFIG.stat().st_mode & 0o777)
    else:
        command("ocserv", "-t", "-c", str(CONFIG))
    staged = {}
    for path, (content, mode) in changed.items():
        owner = (0, 0)
        if path.is_file():
            stat = path.stat()
            owner = stat.st_uid, stat.st_gid
        staged[path] = content, mode, owner
    apply_release(staged, report=report, recovery_source=source / 'update_panel.py')
    return version


def rollback_targets():
    return set(FILES.values()) | {CONFIG, MTU_UNIT, RECOVERY_UNIT, UNIT, CERT_HOOK,
                                  DNS_ROUTER_UNIT, BACKUP_UNIT, BACKUP_TIMER, PANEL_SPEED_ACCESS,
                                  dns_guard_path(), cert_sync_path()}


def data_backup(helper_path):
    """The CLI holds CONFIG_LOCK. Snapshot customer data before replacing any code."""
    helper = runpy.run_path(str(helper_path))
    destination = helper['BACKUP_DIR'] / f'userrtm-panel-pre-update-{time.time_ns()}.zip'
    # Older updaters require a ZIP at their exact requested path. Only opt in
    # when both the caller and the helper understand encrypted safety copies.
    key = helper['local_safety_key']() if 'local_safety_key' in helper else None
    if key is not None:
        destination = destination.with_suffix('.ugbackup')
        path, contents = helper['create_backup'](destination, live=True, telegram_encryption=key)
        if not contents.startswith(helper['TELEGRAM_MAGIC']):
            raise RuntimeError('Expected an encrypted customer safety backup.')
    elif 'live_backup_sources' in helper:
        path, contents = helper['create_backup'](destination, live=True)
    else:
        # A local rollback can supply a helper from before snapshot support.
        with helper['CUSTOMER_LOCK'].open('a') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            path, contents = helper['create_backup'](destination)
    # The service can rename the directory under /var/lib. Reopen the
    # expected name without following links, including with a legacy helper.
    directory = os.open(destination.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        info = os.fstat(directory)
        if path != destination or info.st_uid != os.getuid() or info.st_mode & 0o077:
            raise RuntimeError('Unsafe customer backup directory.')
        fd = os.open(destination.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory)
        with os.fdopen(fd, 'rb') as saved:
            info = os.fstat(fd)
            if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_uid != os.getuid()
                    or info.st_mode & 0o077 or info.st_size != len(contents)
                    or saved.read(len(contents) + 1) != contents):
                raise RuntimeError('The customer safety backup failed read-back verification.')
    finally:
        os.close(directory)
    print(f"Customer backup: {path}", flush=True)


def installed_state(paths):
    previous = {}
    for target in paths:
        if target in (dns_guard_path(), cert_sync_path()):
            check_addon_parent(target)
        if target.is_symlink() or (target.exists() and not target.is_file()):
            raise ValueError(f'Update target is not a regular file: {target}')
        if target.is_file():
            stat = target.stat()
            previous[target] = (target.read_bytes(), stat.st_mode & 0o777, (stat.st_uid, stat.st_gid))
        else:
            previous[target] = None
    return previous


def write_snapshot(previous, backup_path):
    archive = io.BytesIO()
    absent = [str(path) for path, state in previous.items() if state is None]
    headers = {'userrtm.absent': json.dumps(absent), 'userrtm.files': json.dumps(sorted(map(str, previous)))}
    with tarfile.open(fileobj=archive, mode="w:gz", pax_headers=headers) as snapshot:
        for target, state in previous.items():
            if state is None:
                continue
            contents, mode, owner = state
            member = tarfile.TarInfo(str(target).lstrip("/"))
            member.mode, member.uid, member.gid, member.size = mode, *owner, len(contents)
            member.pax_headers['userrtm.sha256'] = hashlib.sha256(contents).hexdigest()
            snapshot.addfile(member, io.BytesIO(contents))
    replace_file(backup_path, archive.getvalue(), 0o600)
    if read_snapshot(backup_path, allow_incomplete=True) != previous:
        raise RuntimeError("The software safety snapshot failed read-back verification.")


def software_backup(paths):
    # Include the entire software release. A collection of changed files alone
    # cannot restore a coherent version after multiple intervening upgrades.
    previous = installed_state(set(FILES.values()) | set(paths))
    backup_path = CONFIG.with_name(f"userrtm-panel-update-backup-{time.time_ns()}.tar.gz")
    write_snapshot(previous, backup_path)
    print(f"Update backup: {backup_path}", flush=True)
    return previous, backup_path


def apply_file(target, state):
    if state is None:
        if target.exists() or target.is_symlink():
            target.unlink()
            sync_directory(target.parent)
    else:
        if not target.parent.exists():
            target.parent.mkdir(parents=True, exist_ok=True)
            sync_directory(target.parent.parent)
        replace_file(target, *state)


def service_active(service):
    try:
        command('systemctl', 'is-active', service, timeout=5)
    except subprocess.CalledProcessError as exc:
        if exc.returncode not in (3, 4) or (exc.stdout or '').strip() in ('activating', 'deactivating'):
            raise RuntimeError(f'Could not confirm service state: {service}') from exc
        return False
    return True


def recovery_marker():
    # The helper excludes this prefix from customer backups and uploaded restores.
    return CONFIG.with_name('userrtm-panel-update-backup-verified.json')


def pending_marker():
    return CONFIG.with_name('userrtm-panel-update-backup-pending.json')


def version_last(paths, *, installing=False):
    # Publish a transaction-aware updater before *any* other release file.
    # Otherwise an on-disk retry after a crash can still run the old updater,
    # snapshot a mixture of two releases and invalidate offline recovery.
    # On rollback keep the newer updater until the other files are restored.
    order = {FILES['update_panel.py']: -1 if installing else 1, FILES['VERSION']: 2}
    return sorted(paths, key=lambda p: order.get(p, 0))


def boot_files():
    unit = UNIT.with_name('userrtm-panel-resume.service')
    link = unit.parent / 'multi-user.target.wants' / unit.name
    tool = pending_marker().with_suffix('.py')
    return unit, link, tool


def arm_boot_recovery(source):
    # This one-shot is pulled in by the next boot, not by a service restart
    # during this update. It orders startup without making the VPN require it.
    if not PANEL_UNIT.is_file():
        return
    unit, link, tool = boot_files()
    body = f"""[Unit]
Description=Restore an interrupted UserrTM panel software transaction
ConditionPathExists={pending_marker()}
Before=ocserv.service ocserv-nat.service ocserv-panel.service userrtm-panel-backup.service

[Service]
Type=oneshot
PrivateNetwork=yes
PrivateTmp=yes
ProtectHome=yes
NoNewPrivileges=yes
ExecStart=/usr/bin/python3 -I {tool} --resume-boot
""".encode()
    for folder in (unit.parent, link.parent, tool.parent):
        if folder.is_symlink() or folder.exists() and (folder.stat().st_uid != os.getuid()
                                                       or folder.stat().st_mode & 0o022):
            raise ValueError('Unsafe update recovery directory.')
    if (unit.is_symlink() or unit.exists() and unit.read_bytes() != body or
            link.is_symlink() and link.readlink() != Path('..') / unit.name or
            link.exists() and not link.is_symlink() or tool.is_symlink()):
        raise ValueError('Unsafe update recovery unit.')
    # A retry started from /opt may have restored a pre-transaction copy
    # at __file__. Take the new recovery code from the validated release.
    script = Path(source or globals().get('__file__') or FILES['update_panel.py']).read_bytes()
    compile(script, str(tool), 'exec')
    if b'def resume_pending(' not in script:
        raise ValueError('The transaction recovery tool is missing.')
    replace_file(tool, script, 0o600)
    replace_file(unit, body, 0o644)
    if tool.read_bytes() != script or unit.read_bytes() != body:
        raise RuntimeError('Could not verify the transaction recovery tool.')
    link.parent.mkdir(exist_ok=True)
    if not link.is_symlink():
        link.symlink_to(Path('..') / unit.name)
    sync_directory(link.parent)
    sync_directory(unit.parent)


def begin_transaction(previous, changes, safety, panel_active, source, *, repair):
    if pending_marker().exists() or pending_marker().is_symlink():
        raise RuntimeError('Recover the interrupted panel transaction first.')
    # A same-version repair or emergency restore may start from broken files.
    # Replay the verified target, never put that broken mix into service again.
    if repair:
        safety = pending_marker().with_suffix('.tar.gz')
        write_snapshot({**previous, **changes}, safety)
    # Distinguish application writes from later administrator changes to the
    # VPN configuration, certificate hook or service definitions.
    other = previous if repair else changes
    configs = {str(p): hashlib.sha256(other[p][0]).hexdigest() if other[p] else None
               for p in changes if p not in FILES.values()}
    record = {'file': safety.name, 'sha256': hashlib.sha256(safety.read_bytes()).hexdigest(),
              'panel_active': panel_active, 'repair': repair, 'configs': configs}
    arm_boot_recovery(source)
    replace_file(pending_marker(), json.dumps(record).encode(), 0o600)
    if json.loads(pending_marker().read_bytes()) != record:
        raise RuntimeError('Could not verify the software transaction marker.')


def finish_transaction():
    pending_marker().unlink()
    sync_directory(pending_marker().parent)
    # Once the marker is durably removed, an interruption in housekeeping is
    # harmless. ConditionPathExists also guards a cached boot unit.
    try:
        unit, link, tool = boot_files()
        if link.is_symlink() and link.readlink() == Path('..') / unit.name:
            link.unlink()
            unit.unlink(missing_ok=True)
        tool.unlink(missing_ok=True)
        pending_marker().with_suffix('.tar.gz').unlink(missing_ok=True)
    except OSError:
        print('Temporary recovery unit cleanup deferred.', file=sys.stderr)


def verify_files(states):
    for target, state in states.items():
        if target.is_symlink() or (target.exists() if state is None else
                                   not target.is_file() or target.read_bytes() != state[0]):
            raise RuntimeError(f'Software verification failed for {target}.')


def resume_pending(*, boot=False):
    """Called under CONFIG_LOCK. Never snapshot the half-written release."""
    marker = pending_marker()
    if not marker.is_symlink() and not marker.exists():
        return False
    try:
        if marker.is_symlink() or not marker.is_file() or marker.stat().st_size > 8192:
            raise ValueError('Invalid interrupted update record.')
        saved = json.loads(marker.read_bytes())
        if (not isinstance(saved, dict) or type(saved.get('repair')) is not bool
                or type(saved.get('panel_active')) is not bool or not isinstance(saved.get('configs'), dict)
                or not isinstance(saved.get('file'), str) or
                not (saved['file'] == marker.with_suffix('.tar.gz').name if saved['repair']
                     else SOFTWARE_ARCHIVE.fullmatch(saved['file']))):
            raise ValueError('Invalid interrupted update record.')
        path = CONFIG.with_name(saved['file'])
        if (path.is_symlink() or not path.is_file() or path.stat().st_size > 32 * 1024**2
                or hashlib.sha256(path.read_bytes()).hexdigest() != saved.get('sha256')):
            raise ValueError('Interrupted update snapshot failed verification.')
        staged = read_snapshot(path)
        if not set(FILES.values()).issubset(staged):
            raise ValueError('Incomplete interrupted update snapshot.')
        version = staged[FILES['VERSION']][0].decode('ascii').strip()
        version_number(version)
        check_tunnel_compatibility(staged)
        check_node_compatibility(staged)
        previous = installed_state(staged)
        changes = {p: x for p, x in staged.items() if previous[p] != x}
        for p in changes:
            if p not in FILES.values():
                digest = hashlib.sha256(previous[p][0]).hexdigest() if previous[p] else None
                if saved['configs'].get(str(p), '') != digest:
                    raise ValueError(f'Configuration changed since the interrupted update: {p}')
        # A second interruption leaves the same record and the same immutable
        # archive for the next boot. Never run service restarts in the boot job.
        with ExitStack() as locks:
            held = hold_telegram(previous, changes, locks)
            for target in version_last(changes):
                apply_file(target, changes[target])
            verify_files(staged)
            if any(p.is_relative_to(UNIT.parent) for p in changes):
                command('systemctl', 'daemon-reload')
            if not boot:
                if CONFIG in changes and service_active('ocserv.service'):
                    reload_ocserv()
                nat = FILES['scripts/ocserv-nat']
                if nat in changes and service_active('ocserv-nat.service'):
                    command('systemctl', 'restart', 'ocserv-nat.service')
                    command(str(nat), '--check')
                if saved['panel_active']:
                    command('systemctl', 'restart', 'ocserv-panel.service')
                    wait_for_panel(version)
            if held and encrypted_helper(staged[FILES['helper/ocserv-panel-helper']]):
                resume_telegram()
        update_status('installed' if saved['repair'] else 'rolled_back', version, stage='complete')
        finish_transaction()
        return True
    except Exception as exc:
        update_status('failed', error=str(exc)[:400], stage='rollback')
        raise


def prepare_recovery(source, archive, active, old_version):
    """Install a standalone, standard-library-only recovery tool outside /opt."""
    tool = FILES['helper/ocserv-panel-helper'].with_name('userrtm-panel-recover')
    script = b'#!/usr/bin/python3 -I\n' + source.read_bytes()
    compile(script, str(tool), 'exec')
    marker = {'file': archive.name, 'sha256': hashlib.sha256(archive.read_bytes()).hexdigest(),
              'version': old_version, 'panel_active': active['ocserv-panel.service']}
    tool.parent.mkdir(parents=True, exist_ok=True)
    replace_file(tool, script, 0o700)
    if tool.read_bytes() != script:
        raise RuntimeError('Could not verify the offline recovery command.')
    replace_file(recovery_marker(), json.dumps(marker).encode(), 0o600)
    if json.loads(recovery_marker().read_bytes()) != marker:
        raise RuntimeError('Could not verify the offline recovery record.')
    print(f'Offline software rollback: sudo {tool} --recover', flush=True)


def recover_last_update():
    marker = recovery_marker()
    if marker.is_symlink() or not marker.is_file() or marker.stat().st_size > 4096:
        raise ValueError('No verified update record found.')
    saved = json.loads(marker.read_bytes())
    if (not isinstance(saved, dict) or not isinstance(saved.get('file'), str)
            or not re.fullmatch(r'userrtm-panel-update-backup-\d{10,20}\.tar\.gz', saved['file'])
            or type(saved.get('panel_active')) is not bool):
        raise ValueError('Invalid update record.')
    path = CONFIG.with_name(saved['file'])
    if (path.is_symlink() or not path.is_file() or path.stat().st_size > 32 * 1024 * 1024
            or hashlib.sha256(path.read_bytes()).hexdigest() != saved.get('sha256')):
        raise ValueError('Recovery snapshot differs from the verified update record.')
    staged = read_snapshot(path)
    if (not set(FILES.values()).issubset(staged)
            or staged[APP / 'VERSION'][0].decode('ascii').strip() != saved.get('version')):
        raise ValueError('Recovery snapshot differs from the verified update record.')
    return apply_release(staged, recovering=True, restart_panel=saved['panel_active'])


def hold_telegram(previous, changes, locks):
    """Quiesce both backup paths before installing a helper without encryption."""
    target = FILES['helper/ocserv-panel-helper']
    settings = STATUS.with_name('telegram-backup.json')
    hold = PRIVATE_RECOVERY / 'telegram-settings.json'
    if not settings.parent.is_dir() or (target not in changes and not hold.exists()):
        return False
    if encrypted_helper(previous.get(target)) and encrypted_helper(changes.get(target)) and not hold.exists():
        return False
    for suffix in ('.send.lock', '.lock'):
        lock = locks.enter_context(settings.with_suffix(suffix).open('a'))
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    if service_active('userrtm-panel-backup.service') or service_active('userrtm-panel-manual-backup-*.service'):
        raise RuntimeError('A Telegram backup is running. Wait for it to finish before changing versions.')
    if PRIVATE_RECOVERY.is_symlink() or settings.is_symlink() or hold.is_symlink():
        raise ValueError('Unsafe Telegram settings path.')
    PRIVATE_RECOVERY.mkdir(mode=0o700, exist_ok=True)
    if PRIVATE_RECOVERY.stat().st_uid != os.getuid() or PRIVATE_RECOVERY.stat().st_mode & 0o077:
        raise ValueError('Recovery directory must be private and root-owned.')
    if settings.is_dir():
        if not hold.is_file() or any(settings.iterdir()):
            raise ValueError('Unexpected Telegram settings directory.')
        return True
    if settings.is_file():
        raw = settings.read_bytes()
        if hold.exists() and migrated_settings(hold.read_bytes()) != migrated_settings(raw):
            raise RuntimeError('Conflicting saved Telegram settings. No credentials were replaced.')
        replace_file(hold, raw, 0o600)
        if hold.read_bytes() != raw:
            raise RuntimeError('Failed to verify protected Telegram settings.')
        settings.unlink()
    elif not hold.exists():
        replace_file(hold, b'', 0o600)
    # The legacy helper treats a non-file as unconfigured. An empty directory
    # also prevents its atomic writer from enabling cleartext delivery again.
    settings.mkdir(mode=0o700)
    return True


def encrypted_helper(state):
    return state is not None and b'def encrypt_telegram_archive(' in state[0]


def migrated_settings(raw):
    if raw:
        try:
            values = json.loads(raw)
        except (ValueError, UnicodeError):
            values = None
        if isinstance(values, dict) and 'token' in values:
            token = values.pop('token')
            values.setdefault('bot_token', token)
            raw = (json.dumps(values) + '\n').encode()
    return raw


def resume_telegram():
    settings = STATUS.with_name('telegram-backup.json')
    hold = PRIVATE_RECOVERY / 'telegram-settings.json'
    raw = migrated_settings(hold.read_bytes())
    if settings.is_dir():
        settings.rmdir()
    try:
        if raw:
            replace_file(settings, raw, 0o600)
            if settings.read_bytes() != raw:
                raise RuntimeError('Telegram settings failed read-back verification.')
        hold.unlink()
    except Exception:
        # Keep the protected copy and block legacy writes even on a full disk.
        if settings.is_file():
            settings.unlink()
        settings.mkdir(mode=0o700, exist_ok=True)
        raise


def tunnel_protection_requirements():
    try:
        metadata = json.loads(STATUS.with_name('users.json').read_bytes())
    except FileNotFoundError:
        # Match the connection hook. A fresh standalone install can lack users.json,
        # but a hub with missing assignments must keep refusing new connections.
        try:
            tunnels = json.loads(STATUS.with_name('tunnel.json').read_bytes())
        except FileNotFoundError:
            return False, False
        gateways = tunnels.get('gateways', {'legacy': tunnels}) if isinstance(tunnels, dict) else None
        if not isinstance(gateways, dict) or not all(isinstance(row, dict) for row in gateways.values()):
            raise ValueError('Cannot verify WireGuard gateways without customer metadata.')
        return any(row.get('hub_address') for row in gateways.values()), False
    if not isinstance(metadata, dict) or not isinstance(metadata.get('users'), dict):
        raise ValueError('Cannot verify customer tunnel assignments.')
    policy = metadata.get('tunnel_policy', {})
    if not isinstance(policy, dict):
        raise ValueError('Cannot verify the tunnel policy.')
    records = [row for row in metadata['users'].values() if isinstance(row, dict)]
    multi = any('tunnels' in row or 'tunnel_all' in row or row.get('tunnel') == '*' for row in records)
    protected = multi or bool(policy.get('managed') or policy.get('default')
                              or any('tunnel' in row for row in records))
    return protected, multi


def check_node_compatibility(staged):
    """Reject software that would silently turn node grants back into shared access."""
    try:
        records = json.loads(STATUS.with_name('users.json').read_bytes())['users']
    except FileNotFoundError:
        records = None
    try:
        nodes = json.loads(STATUS.with_name('nodes.json').read_bytes())['nodes']
    except FileNotFoundError:
        nodes = {}
    missing_accounts = records is None and bool(nodes)
    if records is None:
        records = {}
    if (not isinstance(records, dict) or not isinstance(nodes, dict)
            or not all(isinstance(row, dict) for row in nodes.values())
            or not all(isinstance(row, dict) for row in records.values())):
        raise ValueError('Cannot verify node permissions.')
    restricted = missing_accounts or any('nodes' in row or 'node_all' in row for row in records.values())
    if not restricted and not any(n.get('private') or n.get('maintenance') or n.get('change') for n in nodes.values()):
        return False
    for name in ('helper/ocserv-panel-helper', 'helper/panel-traffic', 'update_panel.py'):
        marker = (f'TUNNEL_POLICY_VERSION = {TUNNEL_POLICY_VERSION}' if name == 'helper/panel-traffic'
                  else f'NODE_ACCESS_VERSION = {NODE_ACCESS_VERSION}').encode('ascii')
        path = FILES[name]
        if path in staged:
            data, mode = staged[path][:2] if staged[path] else (b'', 0)
        else:
            data, mode = (path.read_bytes(), path.stat().st_mode) if path.is_file() else (b'', 0)
        if marker not in data.splitlines() or (name.startswith('helper/') and not mode & 0o111):
            raise RuntimeError('This snapshot cannot enforce the active node policy.')
    return True


def check_tunnel_compatibility(staged):
    """Software rollback keeps users.json, so it must also retain the access checks."""
    protected, multi = tunnel_protection_requirements()
    if not protected:
        return False

    # Older snapshots can contain only a subset of files. Check the effective
    # result, including the updater that would process the next rollback.
    marker = f'TUNNEL_POLICY_VERSION = {TUNNEL_POLICY_VERSION}'.encode('ascii')
    for name in ('helper/ocserv-panel-helper', 'helper/panel-traffic', 'update_panel.py'):
        path = FILES[name]
        if path in staged:
            target = staged[path]
            content, mode = target[:2] if target else (b'', 0)
        else:
            content, mode = (path.read_bytes(), path.stat().st_mode) if path.is_file() else (b'', 0)
        if (multi and name != 'helper/panel-traffic' and b'MULTI_TUNNEL_ACCESS = 1' not in content.splitlines()):
            raise RuntimeError('This software cannot enforce the active tunnel policy for multi-tunnel accounts.')
        if marker not in content.splitlines() or (name.startswith('helper/') and not mode & 0o111):
            raise RuntimeError('This software cannot enforce the active tunnel policy. '
                               'Choose a compatible snapshot to keep customer access restricted.')
    return True


def apply_release(staged, *, report=ignore_progress, recovery_source=None, recovering=False, restart_panel=False):
    """Use one transaction for upgrades and manual rollbacks, including rollback of a failed rollback."""
    if pending_marker().is_symlink() or pending_marker().exists():
        raise RuntimeError('Recover the interrupted panel transaction first.')
    # Old helpers cannot enforce individual device revocations. They must
    # never run while optional certificate login is active on the hub.
    if CONFIG.is_file() and b'/userrtm-devices/device-ca.pem' in CONFIG.read_bytes():
        for name, marker in (('helper/panel-traffic', b'DEVICE_ADMISSION = 1'),
                             ('helper/ocserv-panel-helper', b'def device_admitted(')):
            path = FILES[name]
            if path in staged:
                content = staged[path][0] if staged[path] else b''
                if not any(line.startswith(marker) for line in content.splitlines()):
                    raise RuntimeError('Disable device login on the idle hub before installing legacy software.')
        if CONFIG in staged and b'/userrtm-devices/device-ca.pem' not in staged[CONFIG][0]:
            raise RuntimeError('Disable device login on the idle hub before changing authentication.')
    protected = check_tunnel_compatibility(staged)
    protected = check_node_compatibility(staged) or protected
    if protected and CONFIG in staged and recovery_source is None and not CONFIG.is_file():
        raise RuntimeError('Restore the current VPN configuration before rolling back with an active tunnel policy.')
    if CONFIG in staged and CONFIG.is_file() and recovery_source is None:
        # Legacy software snapshots can drop the admission hook or restore an earlier VPN topology.
        # Removing a loaded vhost via HUP (even on failure recovery) can kill
        # active ocserv workers. Keep the current VPN config in both directions.
        pattern = rb'(?im)^[ \t]*\[vhost:([^\]]+)\]'
        if protected or set(re.findall(pattern, CONFIG.read_bytes())) != set(re.findall(pattern, staged[CONFIG][0])):
            staged = {path: value for path, value in staged.items() if path != CONFIG}
            command('ocserv', '-t', '-c', str(CONFIG))
    if CONFIG in staged:
        with tempfile.NamedTemporaryFile(dir=CONFIG.parent) as candidate:
            candidate.write(staged[CONFIG][0])
            candidate.flush()
            command('ocserv', '-t', '-c', candidate.name)
    try:
        old_version = (APP / 'VERSION').read_text().strip()
    except (FileNotFoundError, UnicodeError):
        if not recovering:
            raise
        old_version = 'unknown'
    version = staged[APP / 'VERSION'][0].decode('ascii').strip() if APP / 'VERSION' in staged else old_version
    version_number(version)
    active = {name: service_active(name) for name in ('ocserv.service', 'ocserv-panel.service', 'ocserv-nat.service')}
    previous, safety = software_backup(staged)
    changes = {target: state for target, state in staged.items() if previous[target] != state}
    repair = recovering or (recovery_source is not None and old_version == version)
    if recovery_source is not None and changes and not repair:
        prepare_recovery(recovery_source, safety, active, old_version)
    if changes:
        begin_transaction(previous, changes, safety, restart_panel or active['ocserv-panel.service'],
                          recovery_source, repair=repair)
    nat = FILES["scripts/ocserv-nat"]
    units_changed = any(path in changes for path in (MTU_UNIT, UNIT, DNS_ROUTER_UNIT, BACKUP_UNIT, BACKUP_TIMER,
                                                     PANEL_SPEED_ACCESS, RECOVERY_UNIT, dns_guard_path()))
    network_attempted = reload_attempted = panel_restart_attempted = False
    written = []
    locks = ExitStack()
    held = False
    helper = FILES['helper/ocserv-panel-helper']
    try:
        held = hold_telegram(previous, changes, locks)
        report("installing")
        for target in version_last(changes, installing=recovery_source is not None):
            # A directory sync can fail after os.replace already succeeded.
            written.append(target)
            apply_file(target, changes[target])
        verify_files({**previous, **changes})
        if units_changed:
            command("systemctl", "daemon-reload")
        # A software upgrade must never re-enable a disabled service or timer.
        if active['ocserv-nat.service'] and (nat in changes or command(str(nat), "--check", check=False).returncode):
            network_attempted = True
            command("systemctl", "restart", "ocserv-nat.service")
            command(str(nat), "--check")
        if CONFIG in changes and active['ocserv.service']:
            reload_attempted = True
            reload_ocserv()
        report("restarting")
        if restart_panel or active['ocserv-panel.service'] and any(path.is_relative_to(APP) for path in changes):
            panel_restart_attempted = True
            command("systemctl", "restart", "ocserv-panel.service")
        report("health")
        if active['ocserv-panel.service'] or restart_panel:
            wait_for_panel(version)
        if held and encrypted_helper(changes.get(helper, previous.get(helper))):
            resume_telegram()
    except (Exception, KeyboardInterrupt) as failure:
        try:
            report("rollback")
        except Exception:
            pass  # Status reporting must not block recovery.
        errors = []

        def recover(operation, *args):
            try:
                operation(*args)
            except Exception as error:
                errors.append(str(error))

        for target in version_last(reversed(written)):
            recover(apply_file, target, previous[target])
        recover(verify_files, previous)
        if units_changed:
            recover(command, "systemctl", "daemon-reload")
        if network_attempted:
            recover(command, "systemctl", "restart", "ocserv-nat.service")
            recover(command, str(nat), "--check")
        if reload_attempted:
            def recover_vpn():
                if service_active('ocserv.service'):
                    reload_ocserv()
                else:
                    command("systemctl", "start", "ocserv.service")
            recover(recover_vpn)
        if panel_restart_attempted:
            recover(command, "systemctl", "restart" if active['ocserv-panel.service'] else "stop", "ocserv-panel.service")
        if active['ocserv-panel.service']:
            recover(wait_for_panel, old_version)
        if held and encrypted_helper(previous.get(helper)) and not errors:
            recover(resume_telegram)
        if changes and not errors:
            recover(finish_transaction)
        if errors:
            raise RuntimeError(f"Recovery needs VPS intervention. Snapshot {safety.name}. "
                               f"Failure: {failure}. Recovery: {errors[0]}") from failure
        raise
    finally:
        locks.close()
    if changes:
        finish_transaction()
    return {'version': version, 'safety_snapshot': safety.name}


RETENTION_CHOICES = (0, 3, 5, 10, 20, 30)
SOFTWARE_ARCHIVE = re.compile(r'userrtm-panel-update-backup-([0-9]{10,20})\.tar\.gz')


def retention_file():
    # This prefix is local-only, excluded from portable backups and restores.
    return CONFIG.with_name('userrtm-panel-update-backup-retention.json')


def snapshot_retention():
    try:
        path = retention_file()
        info = path.lstat()
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_nlink != 1
                or info.st_size > 128 or info.st_mode & 0o077):
            return 0
        data = json.loads(path.read_bytes())
        keep = data.get('keep') if isinstance(data, dict) else None
        return keep if type(keep) is int and keep in RETENTION_CHOICES else 0
    except (OSError, ValueError):
        return 0


def _private_snapshot(path):
    try:
        info = path.lstat()
    except FileNotFoundError:
        return None
    if (stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and info.st_uid == os.getuid()
            and not info.st_mode & 0o077):
        return info
    return None


def software_archives():
    """Only private, regular, single-link software copies in the managed directory."""
    for path in CONFIG.parent.glob('userrtm-panel-update-backup-*.tar.gz'):
        match = SOFTWARE_ARCHIVE.fullmatch(path.name)
        if match:
            info = _private_snapshot(path)
            if info:
                yield int(match[1]), path, info


def snapshot_storage():
    copies = list(software_archives())
    # /var may be a separate filesystem containing the customer data and staging area.
    locations = (CONFIG.parent, Path('/var/lib/ocserv-panel'))
    disks = [shutil.disk_usage(path) for path in locations if path.is_dir()]
    def margin(disk):
        return disk.free - max(512 * 1024**2, disk.total // 10)
    disk = min(disks, key=margin)
    return dict(total_bytes=disk.total, free_bytes=disk.free, used_bytes=disk.used,
                warning=margin(disk) < 0, keep=snapshot_retention(),
                snapshot_count=len(copies), snapshot_bytes=sum(info.st_size for _, _, info in copies))


SNAPSHOT_ERRORS = (OSError, ValueError, tarfile.TarError, zlib.error, EOFError, TypeError, KeyError,
                   OverflowError, RecursionError)


def prune_software_archives():
    """Called under CONFIG_LOCK only after a healthy upgrade. Never prune customer data."""
    keep = snapshot_retention()
    if not keep or os.path.lexists(pending_marker()):
        return
    marker = recovery_marker()
    try:
        info = _private_snapshot(marker)
        if not info or info.st_size > 4096:
            return
        saved = json.loads(marker.read_bytes())
        if not isinstance(saved, dict) or type(saved.get('panel_active')) is not bool:
            return
        archives = sorted(software_archives(), reverse=True)
        current = next((p for _, p, _ in archives if p.name == saved.get('file')), None)
        if (not current or current.stat().st_size > 32 * 1024**2
                or hashlib.sha256(current.read_bytes()).hexdigest() != saved.get('sha256')):
            return
        fallback = read_snapshot(current, require_manifest=True)
        if (not all(fallback.get(item) for item in FILES.values())
                or fallback[APP / 'VERSION'][0].decode('ascii').strip() != saved.get('version')):
            return
        version_number(saved['version'])
    except SNAPSHOT_ERRORS:
        return
    # Corrupt, incomplete or unrecognized old formats do not count as working fallback copies.
    verified = 0
    for _, path, original in archives:
        try:
            staged = fallback if path == current else read_snapshot(path, require_manifest=True)
            # A legacy delta can be useful, but cannot replace a complete fallback.
            if not all(staged.get(item) for item in FILES.values()):
                continue
            version_number(staged[APP / 'VERSION'][0].decode('ascii').strip())
            verified += 1
            if verified > keep and path != current:
                now = path.lstat()
                if os.path.samestat(original, now) and original.st_ctime_ns == now.st_ctime_ns:
                    path.unlink()
        except SNAPSHOT_ERRORS:
            continue


def _snapshot_versions(cache):
    # This optional /run index contains only file identities and display
    # versions. Neither retention nor recovery ever consults it.
    try:
        info = _private_snapshot(cache)
        if info and info.st_size <= 8192:
            versions = json.loads(cache.read_bytes())
            if isinstance(versions, dict):
                return versions
    except (OSError, ValueError, RecursionError):
        pass
    return {}


def list_snapshots():
    """Open only as many private archives as needed for one page."""
    cache = CONFIG_LOCK.with_name('ocserv-panel-snapshot-list.json')
    versions = _snapshot_versions(cache)
    visible, result = {}, []
    for _, path, info in sorted(software_archives(), reverse=True):
        ident = SOFTWARE_ARCHIVE.fullmatch(path.name)[1]
        key = f'{ident}:{info.st_dev}:{info.st_ino}:{info.st_ctime_ns}:{info.st_mtime_ns}:{info.st_size}'
        try:
            version = versions.get(key)
            if not isinstance(version, str) or not VERSION_RE.fullmatch(version):
                # Apply the same member, size and digest checks used on rollback.
                item = read_snapshot(path).get(APP / 'VERSION')
                version = 'unknown'
                if item:
                    if len(item[0]) > 32:
                        continue
                    version = item[0].decode('ascii').strip()
                    version_number(version)
            stamp = time.strftime('%Y-%m-%d %H:%M:%S UTC', time.gmtime(info.st_mtime))
        except SNAPSHOT_ERRORS:
            continue
        if version != 'unknown':
            visible[key] = version
        result.append({'id': ident, 'version': version, 'created_at': info.st_mtime, 'name': stamp})
        if len(result) == 30:
            break
    if visible != versions:
        try:
            if not os.path.lexists(cache) or _private_snapshot(cache):
                replace_file(cache, json.dumps(visible).encode(), 0o600)
        except OSError:
            pass  # A full or read-only runtime filesystem must not hide backups.
    return result


def read_snapshot(path, *, allow_incomplete=False, require_manifest=False):
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 32 * 1024 * 1024:
        raise ValueError('The selected panel snapshot is not available.')
    targets = rollback_targets()
    staged = {}
    with tarfile.open(path, 'r:gz') as archive:
        total = 0
        for member in archive:
            if not member.isfile() or member.name.startswith('/') or '..' in Path(member.name).parts:
                raise ValueError('The snapshot contains an unsafe entry.')
            target = Path('/') / member.name
            total += member.size
            if (target not in targets or not 0 <= member.size <= 16 * 1024 * 1024 or
                    total > 64 * 1024 * 1024 or target in staged):
                raise ValueError('The snapshot contains an unexpected, oversized or duplicate file.')
            with archive.extractfile(member) as source:
                content = source.read()
            digest = member.pax_headers.get('userrtm.sha256')
            if (digest is not None or 'userrtm.files' in archive.pax_headers) and hashlib.sha256(content).hexdigest() != digest:
                raise ValueError('The selected snapshot failed integrity verification.')
            staged[target] = (content, member.mode & 0o777, (member.uid, member.gid))
        if not staged:
            raise ValueError('The selected snapshot has no restorable files.')
        # Older archives contain only changed files and no absence metadata.
        absent = json.loads(archive.pax_headers.get('userrtm.absent', '[]'))
        if not isinstance(absent, list) or not all(isinstance(item, str) for item in absent):
            raise ValueError('Invalid snapshot metadata.')
        for name in absent:
            target = Path(name)
            if target not in targets or target in staged or (not allow_incomplete and target in (
                    CONFIG, APP / 'VERSION', APP / 'app.py', APP / 'update_panel.py')):
                raise ValueError('Invalid snapshot removal target.')
            staged[target] = None
        expected = archive.pax_headers.get('userrtm.files')
        # Legacy snapshots can still be selected manually. Only managed
        # manifests with checked member digests may authorize automatic pruning.
        if require_manifest and expected is None:
            raise ValueError('Legacy snapshot without managed file manifest.')
        if expected is not None and json.loads(expected) != sorted(map(str, staged)):
            raise ValueError('The selected snapshot is incomplete.')
    return staged


def rollback_snapshot(snapshot_id):
    if not re.fullmatch(r'\d{10,20}', snapshot_id):
        raise ValueError('Invalid snapshot identifier.')
    path = CONFIG.with_name(f'userrtm-panel-update-backup-{snapshot_id}.tar.gz')
    if not _private_snapshot(path):
        raise ValueError('The selected panel snapshot is not available.')
    return apply_release(read_snapshot(path))


def link_node_release(source):
    version = (source / "VERSION").read_text().strip()
    version_number(version)
    current = NODE_ROOT / "current"
    if current.is_dir() and version_number((current / "VERSION").read_text().strip()) > version_number(version):
        raise ValueError("This package is older than the installed node.")
    NODE_ROOT.mkdir(mode=0o755, parents=True, exist_ok=True)
    release = Path(tempfile.mkdtemp(prefix=f"release-{version}-", dir=NODE_ROOT))
    marker = release.with_name(f".{release.name}.link")
    linked = False
    try:
        release.chmod(0o755)
        for name, installed in NODE_FILES.items():
            target = release / installed
            contents = (source / name).read_bytes()
            if installed not in ("VERSION", "ocserv-nat"):
                compile(contents, name, "exec")
            mode = 0o644 if installed in ("VERSION", "update_panel.py") else 0o755
            replace_file(target, contents, mode)
        command("bash", "-n", str(release / "ocserv-nat"))
        command("/usr/bin/python3", "-I", str(release / "any-node"), "--help")
        marker.symlink_to(release.name, target_is_directory=True)
        # Activate all node binaries together between account syncs.
        NODE_SYNC_LOCK.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        with NODE_SYNC_LOCK.open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            os.replace(marker, current)
            linked = True
            # The directory entry, not only the individual files, must be durable.
            sync_directory(NODE_ROOT)
    finally:
        marker.unlink(missing_ok=True)
        # An interruption may arrive between rename and setting linked. Never
        # tear down a committed release, even if directory sync itself failed.
        if not linked and not (current.is_symlink() and os.readlink(current) == release.name):
            shutil.rmtree(release)
    return version


def update_node_online():
    with NODE_INSTALL_LOCK.open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        request = json.loads((NODE_STATE / "update-request.json").read_bytes())
        run_id, target = request.get("id"), request.get("version")
        if not isinstance(run_id, str) or not re.fullmatch(r"[a-f0-9]{24}", run_id) or not isinstance(target, str):
            raise ValueError("Invalid managed node update request.")
        target_version = version_number(target)

        def status(phase):
            replace_file(NODE_STATE / "update-status.json", json.dumps({"id": run_id, "phase": phase}).encode(), 0o600)

        status("running")
        try:
            current = (NODE_ROOT / "current" / "VERSION").read_text().strip()
            if version_number(current) < target_version:
                version, revision = update_candidate()
                if version != target:
                    raise ValueError("The published release has changed. Check for an update again in the panel.")
                with tempfile.TemporaryDirectory(prefix="ocserv-node-update-") as directory:
                    path = Path(directory)
                    fetch_release(version, revision, path, files=NODE_FILES)
                    link_node_release(path)
            else:
                # An explicit retry may follow an interruption after rename.
                sync_directory(NODE_ROOT)
            status("installed")
        except (OSError, ValueError, RuntimeError, SyntaxError, subprocess.SubprocessError, tarfile.TarError):
            status("failed")
            raise


def main():
    parser = argparse.ArgumentParser()
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--panel-port", action="store_true")
    source.add_argument("--agent-port", nargs=3, metavar=("ROLE", "OLD", "NEW"))
    source.add_argument("--online", action="store_true")
    source.add_argument("--check-crypto", action="store_true")
    source.add_argument("--recover", action="store_true", help="Restore the last verified pre-update software snapshot")
    source.add_argument("--resume-boot", action="store_true", help=argparse.SUPPRESS)
    source.add_argument("--local", type=Path)
    source.add_argument("--setup", action="store_true")
    source.add_argument("--speed-sysctl", choices=("auto", "fq", "bbr"))
    source.add_argument("--restore-speed-sysctl", nargs=3, metavar=("FILE", "QDISC", "CONGESTION"))
    source.add_argument("--mtu-guard", action="store_true")
    source.add_argument("--check-ocserv", type=Path, metavar="BINARY",
                        help="Validate the VPN configuration with a trusted local ocserv binary, without installing it")
    source.add_argument("--renew-certificate", metavar="PRIMARY_LINEAGE")
    source.add_argument("--node-local", type=Path)
    source.add_argument("--node-online", action="store_true")
    source.add_argument("--list-snapshots", action="store_true")
    source.add_argument("--snapshot-storage", action="store_true")
    source.add_argument("--snapshot-keep", type=int, choices=RETENTION_CHOICES)
    source.add_argument("--rollback", metavar="SNAPSHOT_ID")
    options = parser.parse_args()
    if options.check_crypto:
        check_crypto()
        return
    if os.geteuid() != 0:
        parser.error("Run as root.")
    if options.panel_port or options.agent_port:
        try:
            if options.panel_port:
                change_panel_port()
            else:
                role, old, new = options.agent_port
                move_agent_port(role, int(old), int(new))
        except (OSError, ValueError, RuntimeError, KeyError, TypeError, EOFError,
                subprocess.SubprocessError, http.client.HTTPException) as exc:
            raise SystemExit(f"Port işlemi durdu. {exc}") from None
        return
    if options.node_local or options.node_online:
        if not (NODE_STATE / "node.json").is_file() or (APP / "VERSION").exists():
            parser.error("This VPS is not a managed VPN node.")
        if options.node_local:
            link_node_release(options.node_local.resolve())
        else:
            update_node_online()
        return
    if options.list_snapshots:
        print(json.dumps({'snapshots': list_snapshots()}))
        return
    if options.snapshot_storage or options.snapshot_keep is not None:
        if options.snapshot_keep is not None:
            with CONFIG_LOCK.open('a') as lock:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                replace_file(retention_file(), json.dumps({'keep': options.snapshot_keep}).encode(), 0o600)
        print(json.dumps(snapshot_storage()))
        return
    if options.rollback or options.recover or options.resume_boot:
        with CONFIG_LOCK.open('a') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            if resume_pending(boot=options.resume_boot) or options.resume_boot:
                return
            update_status('running', stage='rollback')
            try:
                result = recover_last_update() if options.recover else rollback_snapshot(options.rollback)
                update_status('rolled_back', result.get('version', ''), stage='complete')
                print(json.dumps(result))
            except Exception as exc:
                update_status('failed', error=str(exc)[:400], stage='rollback')
                raise
        return
    if options.check_ocserv is not None:
        if not options.check_ocserv.is_absolute():
            parser.error("Provide the absolute path to the candidate ocserv binary.")
        print(json.dumps(check_ocserv(str(options.check_ocserv))))
        return
    if options.mtu_guard:
        mtu_guard()
        return
    if options.renew_certificate:
        renew_certificate(options.renew_certificate)
        return
    if options.setup:
        setup_unit()
        return
    if options.speed_sysctl:
        speed_sysctl_apply(options.speed_sysctl)
        return
    if options.restore_speed_sysctl:
        speed_sysctl_restore(*options.restore_speed_sysctl)
        return
    with CONFIG_LOCK.open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        resume_pending()
        version = ""
        run_id = secrets.token_hex(12)

        def report(stage):
            update_status("running", version, stage=stage, run_id=run_id)

        report("checking")
        try:
            current = (APP / "VERSION").read_text().strip()
            if options.online:
                version, revision = update_candidate()
                if version_number(version) < version_number(current):
                    raise ValueError('The published version is older than this installation.')
                report("downloading")
                with tempfile.TemporaryDirectory(prefix="ocserv-update-") as directory:
                    fetch_release(version, revision, Path(directory), report=report)
                    # A pre-journal updater may already have written VERSION
                    # before it was killed. Compare every managed file.
                    # A previous updater may already have copied this release
                    # without knowing about the NAT guard or certificate tool.
                    if version == current and not service_addons() and all(
                            not dest.is_symlink() and dest.is_file() and
                            dest.read_bytes() == (Path(directory) / name).read_bytes()
                            for name, dest in FILES.items()):
                        update_status("current", current, run_id=run_id)
                        return
                    check_crypto()
                    data_backup(Path(directory) / "helper/ocserv-panel-helper")
                    upgrade(Path(directory), report=report)
            else:
                local = options.local.resolve()
                version = (local / "VERSION").read_text().strip()
                report("validating")
                check_crypto()
                data_backup(local / "helper/ocserv-panel-helper")
                version = upgrade(local, report=report)
            update_status("installed", version, run_id=run_id)
            try:
                prune_software_archives()
            except Exception:
                # Housekeeping must never reclassify a successful installation as failed.
                print("Software snapshot cleanup deferred.", file=sys.stderr)
        except (OSError, ValueError, RuntimeError, SyntaxError, subprocess.SubprocessError, tarfile.TarError, KeyboardInterrupt) as exc:
            update_status("failed", version, str(exc)[:400], run_id=run_id)
            raise


if __name__ == "__main__":
    main()

