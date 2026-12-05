"""Update the installed panel from an official GitHub release, preserving VPS settings."""
import argparse
import fcntl
import http.client
import io
import json
import os
import re
import runpy
import secrets
import shutil
import ssl
import subprocess
import tarfile
import tempfile
import time
from pathlib import Path
from urllib.request import Request, urlopen

REPO = "userrtm/userrtm-anyconnect-panel"
APP = Path("/opt/ocserv-panel")
CONFIG = Path("/etc/ocserv/ocserv.conf")
STATUS = Path("/etc/ocserv-panel/update-status.json")
HOOK = "/usr/local/sbin/ocserv-panel-traffic"
UNIT = Path("/etc/systemd/system/ocserv-panel-update.service")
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
    "helper/ocserv-panel-helper": Path("/usr/local/sbin/ocserv-panel-helper"),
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


def api_json(path):
    request = Request(f"https://api.github.com/repos/{REPO}/{path}", headers={
        "Accept": "application/vnd.github+json", "User-Agent": "UserrTM-panel-updater",
    })
    with urlopen(request, timeout=6) as response:
        return json.loads(response.read(1024 * 1024))


def update_candidate():
    revision = api_json("commits/main").get("sha", "")
    if not re.fullmatch(r"[0-9a-f]{40}", revision):
        raise ValueError("GitHub did not identify the update commit.")
    url = f"https://raw.githubusercontent.com/{REPO}/{revision}/VERSION"
    with urlopen(url, timeout=6) as response:
        version = response.read(32).decode("ascii").strip()
    version_number(version)
    return version, revision


def latest_release():
    return update_candidate()[0]


def read_status():
    try:
        status = json.loads(STATUS.read_text())
        if not isinstance(status, dict):
            return {"phase": "idle"}
        if status.get("phase") == "running" and time.time() - status.get("updated_at", 0) > 300:
            status["phase"] = "interrupted"
        return status
    except (OSError, ValueError, TypeError):
        return {"phase": "idle"}


def replace_file(destination, contents, mode, owner=(0, 0)):
    with tempfile.NamedTemporaryFile(dir=destination.parent, delete=False) as temporary:
        path = Path(temporary.name)
        try:
            temporary.write(contents)
            temporary.flush()
            os.fsync(temporary.fileno())
            os.fchmod(temporary.fileno(), mode)
            os.fchown(temporary.fileno(), *owner)
            os.replace(path, destination)
        finally:
            path.unlink(missing_ok=True)


def update_status(phase, version="", error="", *, stage="", run_id=""):
    replace_file(STATUS, json.dumps({"phase": phase, "version": version, "error": error,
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


def configure_adguard_proxy():
    domain_file = Path("/etc/ocserv-panel/vpn-domain")
    try:
        domain = domain_file.read_text(encoding="utf-8").strip()
    except OSError as exc:
        raise RuntimeError("The VPN domain is unavailable for the AdGuard Home panel.") from exc
    if not re.fullmatch(r"[A-Za-z0-9.-]{1,253}", domain):
        raise RuntimeError("The saved VPN domain is invalid.")
    enabled = Path("/etc/nginx/sites-enabled/userrtm-adguard")
    listener = command("ss", "-H", "-lnt", "sport = :9443", check=False)
    if listener.stdout.strip() and not enabled.exists():
        raise RuntimeError("Port 9443 is already in use. Free it before opening the AdGuard Home panel.")
    command("apt-get", "install", "-y", "nginx", timeout=150)
    command("systemctl", "stop", "nginx.service", check=False)
    Path("/etc/nginx/sites-enabled/default").unlink(missing_ok=True)
    site = Path("/etc/nginx/sites-available/userrtm-adguard")
    config = f"""server {{
    listen 9443 ssl;
    server_name {domain};
    ssl_certificate /etc/letsencrypt/live/{domain}/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/{domain}/privkey.pem;
    location / {{
        proxy_pass http://127.0.0.1:8081;
        proxy_http_version 1.1;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto https;
        proxy_set_header Upgrade $http_upgrade;
        proxy_set_header Connection "upgrade";
        proxy_buffering off;
        proxy_read_timeout 3600s;
    }}
}}
"""
    replace_file(site, config.encode(), 0o644)
    enabled.unlink(missing_ok=True)
    enabled.symlink_to(site)
    command("nginx", "-t")
    command("systemctl", "enable", "--now", "nginx.service")
    if shutil.which("ufw"):
        status = command("ufw", "status", check=False)
        if "Status: active" in status.stdout:
            command("ufw", "allow", "9443/tcp")
    hook = Path("/etc/letsencrypt/renewal-hooks/deploy/restart-ocserv-services")
    if hook.is_file():
        hook_text = hook.read_text(encoding="utf-8")
        old_restart = "systemctl restart ocserv.service ocserv-panel.service"
        new_restart = "systemctl restart ocserv.service ocserv-panel.service nginx.service"
        if old_restart in hook_text and new_restart not in hook_text:
            replace_file(hook, hook_text.replace(old_restart, new_restart).encode(), 0o755)


def install_adguard_access():
    configure_adguard_proxy()
    result = subprocess.run(
        ["/usr/local/sbin/ocserv-panel-helper"], input=json.dumps({"op": "adguard_install", "auto_dns": True}),
        text=True, capture_output=True, timeout=30,
    )
    try:
        response = json.loads(result.stdout)
    except (ValueError, TypeError) as exc:
        raise RuntimeError("The AdGuard Home setup request returned an invalid response.") from exc
    if result.returncode or not response.get("ok"):
        raise RuntimeError(response.get("error", "Could not start AdGuard Home setup."))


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
               r'systemctl restart ocserv.service ocserv-panel.service\n')
    match = re.fullmatch(pattern, content)
    if match:
        return (f'#!/bin/sh\nexec /usr/bin/python3 -I /opt/ocserv-panel/update_panel.py '
                f'--renew-certificate {match[1]}\n').encode()
    return None


def managed_service_changes():
    changes = {MTU_UNIT: (MTU_UNIT_TEXT.encode(), 0o644), UNIT: (UNIT_TEXT.encode(), 0o644),
               RECOVERY_UNIT: (RECOVERY_UNIT_TEXT.encode(), 0o644)}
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
            reload_ocserv()
        if lineage.name == primary:
            command('/usr/local/sbin/ocserv-panel-sync-cert', str(lineage))
            command('systemctl', 'restart', 'ocserv-panel.service')


def mtu_guard():
    original = CONFIG.read_bytes()
    candidate = enforce_mtu(original.decode()).encode()
    if candidate == original:
        return
    stat = CONFIG.stat()
    owner = (stat.st_uid, stat.st_gid)
    with tempfile.NamedTemporaryFile(dir=CONFIG.parent) as staged:
        staged.write(candidate)
        staged.flush()
        command('ocserv', '-t', '-c', staged.name)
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
    return enforce_mtu(global_config + vhosts)


def wait_for_panel(version):
    unit = Path("/etc/systemd/system/ocserv-panel.service").read_text()
    bind = re.search(r"--bind\s+0\.0\.0\.0:(\d+)\b", unit)
    if not bind:
        raise RuntimeError("Could not determine the existing panel port.")
    deadline = time.monotonic() + 25
    while time.monotonic() < deadline:
        # The loopback health check uses the existing domain certificate.
        connection = http.client.HTTPSConnection("127.0.0.1", int(bind[1]), timeout=2,
                                                 context=ssl._create_unverified_context())
        try:
            connection.request("GET", "/_local_health")
            response = connection.getresponse()
            if response.status == 200 and json.loads(response.read()).get("version") == version:
                return
        except (OSError, ValueError, http.client.HTTPException):
            pass
        finally:
            connection.close()
        time.sleep(1)
    raise RuntimeError("The panel did not start with the new version.")


def upgrade(source, *, report=ignore_progress):
    version = (source / "VERSION").read_text().strip()
    version_number(version)
    if version_number(version) < version_number((APP / "VERSION").read_text().strip()):
        raise RuntimeError("This package is older than the installed panel.")
    if (source / "requirements.txt").read_bytes() != (APP / "requirements.txt").read_bytes():
        raise RuntimeError("This release changes Python dependencies and requires a server-side upgrade.")
    for name in ("app.py", "update_panel.py", "helper/ocserv-panel-helper", "helper/panel-traffic", "scripts/tunnel-hub.py"):
        code = (source / name).read_bytes()
        compile(code, name, "exec")
    for name in ("scripts/ocserv-nat", "scripts/any-menu.sh"):
        command("bash", "-n", str(source / name))
    changed = {target: ((source / name).read_bytes(), 0o755 if name.startswith(("helper/", "scripts/")) else 0o644)
               for name, target in FILES.items()}
    changed = {path: value for path, value in changed.items()
               if not path.is_file() or path.read_bytes() != value[0]}
    services = managed_service_changes()
    changed.update(services)
    original_config = CONFIG.read_bytes()
    transport = runpy.run_path(str(source / "helper/panel-traffic"))["recovery_config"]
    configure = runpy.run_path(str(source / "update_panel.py"))["ocserv_configuration"]
    config = transport(configure(original_config.decode())).encode()
    if config != original_config:
        changed[CONFIG] = (config, CONFIG.stat().st_mode & 0o777)
        with tempfile.NamedTemporaryFile(dir=CONFIG.parent) as staged:
            staged.write(config)
            staged.flush()
            command("ocserv", "-t", "-c", staged.name)
    else:
        command("ocserv", "-t", "-c", str(CONFIG))
    backup = {}
    for target in changed:
        if target.exists():
            stat = target.stat()
            backup[target] = (target.read_bytes(), stat.st_mode & 0o777, (stat.st_uid, stat.st_gid))
    archive = io.BytesIO()
    with tarfile.open(fileobj=archive, mode="w:gz") as snapshot:
        for target, (contents, mode, owner) in backup.items():
            member = tarfile.TarInfo(str(target).lstrip("/"))
            member.mode, member.uid, member.gid, member.size = mode, *owner, len(contents)
            snapshot.addfile(member, io.BytesIO(contents))
    backup_path = CONFIG.with_name(f"userrtm-panel-update-backup-{time.time_ns()}.tar.gz")
    replace_file(backup_path, archive.getvalue(), 0o600)
    print(f"Update backup: {backup_path}", flush=True)
    network_attempted = False
    reload_attempted = False
    panel_restart_attempted = False
    units_changed = any(path in services for path in (MTU_UNIT, UNIT, RECOVERY_UNIT))
    nat = FILES["scripts/ocserv-nat"]
    try:
        report("installing")
        for target, (contents, mode) in changed.items():
            owner = backup[target][2] if target in backup else (0, 0)
            target.parent.mkdir(parents=True, exist_ok=True)
            replace_file(target, contents, mode, owner)
        if units_changed:
            command("systemctl", "daemon-reload")
        if nat in changed or command(str(nat), "--check", check=False).returncode:
            network_attempted = True
            command("systemctl", "restart", "ocserv-nat.service")
        if CONFIG in changed and command("systemctl", "is-active", "--quiet", "ocserv.service", check=False).returncode == 0:
            reload_attempted = True
            reload_ocserv()
        report("restarting")
        if any(path.is_relative_to(APP) for path in changed):
            panel_restart_attempted = True
            command("systemctl", "restart", "ocserv-panel.service")
        report("health")
        wait_for_panel(version)
        if version_number(version) >= (1, 7, 25):
            report("adguard")
            release_updater = runpy.run_path(str(source / "update_panel.py"))
            release_updater["install_adguard_access"]()
    except (Exception, KeyboardInterrupt):
        try:
            report("rollback")
        except OSError:
            pass
        try:
            if network_attempted:
                command(str(nat), "--remove", check=False, timeout=30)
            for target in changed:
                if target in backup:
                    replace_file(target, *backup[target])
                else:
                    target.unlink(missing_ok=True)
            if units_changed:
                command("systemctl", "daemon-reload")
            if network_attempted:
                command("systemctl", "restart", "ocserv-nat.service")
            if reload_attempted:
                if command("systemctl", "is-active", "--quiet", "ocserv.service", check=False).returncode == 0:
                    reload_ocserv()
                else:
                    command("systemctl", "start", "ocserv.service")
            if panel_restart_attempted:
                command("systemctl", "restart", "ocserv-panel.service")
        except (OSError, subprocess.SubprocessError) as rollback:
            raise RuntimeError("Update failed and service rollback needs a VPS check.") from rollback
        raise
    return version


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
    finally:
        marker.unlink(missing_ok=True)
        if not linked:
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
            status("installed")
        except (OSError, ValueError, RuntimeError, SyntaxError, subprocess.SubprocessError, tarfile.TarError):
            status("failed")
            raise


def main():
    parser = argparse.ArgumentParser()
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--online", action="store_true")
    source.add_argument("--local", type=Path)
    source.add_argument("--setup", action="store_true")
    source.add_argument("--mtu-guard", action="store_true")
    source.add_argument("--renew-certificate", metavar="PRIMARY_LINEAGE")
    source.add_argument("--node-local", type=Path)
    source.add_argument("--node-online", action="store_true")
    options = parser.parse_args()
    if os.geteuid() != 0:
        parser.error("Run as root.")
    if options.node_local or options.node_online:
        if not (NODE_STATE / "node.json").is_file() or (APP / "VERSION").exists():
            parser.error("This VPS is not a managed VPN node.")
        if options.node_local:
            link_node_release(options.node_local.resolve())
        else:
            update_node_online()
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
    with CONFIG_LOCK.open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        version = ""
        run_id = secrets.token_hex(12)

        def report(stage):
            update_status("running", version, stage=stage, run_id=run_id)

        report("checking")
        try:
            current = (APP / "VERSION").read_text().strip()
            if options.online:
                version, revision = update_candidate()
                if version_number(version) <= version_number(current):
                    update_status("current", current, run_id=run_id)
                    return
                report("downloading")
                with tempfile.TemporaryDirectory(prefix="ocserv-update-") as directory:
                    fetch_release(version, revision, Path(directory), report=report)
                    upgrade(Path(directory), report=report)
            else:
                local = options.local.resolve()
                version = (local / "VERSION").read_text().strip()
                report("validating")
                version = upgrade(local, report=report)
            update_status("installed", version, run_id=run_id)
        except (OSError, ValueError, RuntimeError, SyntaxError, subprocess.SubprocessError, tarfile.TarError, KeyboardInterrupt) as exc:
            update_status("failed", version, str(exc)[:400], run_id=run_id)
            raise


if __name__ == "__main__":
    main()
