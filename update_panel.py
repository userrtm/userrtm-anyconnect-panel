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


MTU_UNIT = Path('/etc/systemd/system/ocserv.service.d/90-userrtm-mtu.conf')
MTU_UNIT_TEXT = "[Service]\nExecStartPre=/usr/bin/python3 -I /opt/ocserv-panel/update_panel.py --mtu-guard\n"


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
    MTU_UNIT.parent.mkdir(parents=True, exist_ok=True)
    if not MTU_UNIT.exists() or MTU_UNIT.read_text() != MTU_UNIT_TEXT:
        replace_file(MTU_UNIT, MTU_UNIT_TEXT.encode(), 0o644)
    if not UNIT.exists() or UNIT.read_text() != UNIT_TEXT:
        replace_file(UNIT, UNIT_TEXT.encode(), 0o644)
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
    section = re.search(r"(?m)^[ \t]*\[", text)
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
    original_config = CONFIG.read_bytes()
    transport = runpy.run_path(str(source / "helper/panel-traffic"))["recovery_config"]
    configure = runpy.run_path(str(source / "update_panel.py"))["ocserv_configuration"]
    config = transport(configure(original_config.decode())).encode()
    if config != original_config:
        changed[CONFIG] = (config, CONFIG.stat().st_mode & 0o777)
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
    replace_file(CONFIG.with_name("userrtm-panel-update-backup.tar.gz"), archive.getvalue(), 0o600)
    network_attempted = False
    try:
        report("installing")
        for target, (contents, mode) in changed.items():
            owner = backup[target][2] if target in backup else (0, 0)
            replace_file(target, contents, mode, owner)
        command("ocserv", "-t", "-c", str(CONFIG))
        network_attempted = True
        command("systemctl", "restart", "ocserv-nat.service")
        if CONFIG in changed:
            command("systemctl", "restart", "ocserv.service")
        report("restarting")
        command("systemctl", "restart", "ocserv-panel.service")
        report("health")
        wait_for_panel(version)
    except Exception:
        try:
            report("rollback")
        except OSError:
            pass
        try:
            if network_attempted:
                command(str(FILES["scripts/ocserv-nat"]), "--remove", check=False, timeout=30)
            for target in changed:
                if target in backup:
                    replace_file(target, *backup[target])
                else:
                    target.unlink(missing_ok=True)
            command("systemctl", "restart", "ocserv-nat.service")
            if CONFIG in changed:
                command("systemctl", "restart", "ocserv.service")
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
    if options.setup:
        setup_unit()
        return
    with open("/run/ocserv-panel-update.lock", "a") as lock:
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
            setup_unit()
            update_status("installed", version, run_id=run_id)
        except (OSError, ValueError, RuntimeError, subprocess.SubprocessError, tarfile.TarError) as exc:
            update_status("failed", version, str(exc)[:400], run_id=run_id)
            raise


if __name__ == "__main__":
    main()
