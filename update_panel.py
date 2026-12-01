"""Update the installed panel from an official GitHub release, preserving VPS settings."""
import argparse
import fcntl
import http.client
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


def fetch_release(version, revision, destination, *, report=ignore_progress):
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
    expected = set(FILES) | {"requirements.txt"}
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


def setup_unit():
    if not UNIT.exists() or UNIT.read_text() != UNIT_TEXT:
        replace_file(UNIT, UNIT_TEXT.encode(), 0o644)
    command("systemctl", "daemon-reload")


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
    return global_config + vhosts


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
    for name in ("app.py", "update_panel.py", "helper/ocserv-panel-helper", "helper/panel-traffic"):
        code = (source / name).read_bytes()
        compile(code, name, "exec")
    for name in ("scripts/ocserv-nat", "scripts/any-menu.sh"):
        command("bash", "-n", str(source / name))
    changed = {target: ((source / name).read_bytes(), 0o755 if name.startswith(("helper/", "scripts/")) else 0o644)
               for name, target in FILES.items()}
    original_config = CONFIG.read_bytes()
    transport = runpy.run_path(str(source / "helper/panel-traffic"))["recovery_config"]
    config = transport(ocserv_configuration(original_config.decode())).encode()
    if config != original_config:
        changed[CONFIG] = (config, CONFIG.stat().st_mode & 0o777)
    backup = {}
    for target in changed:
        if target.exists():
            stat = target.stat()
            backup[target] = (target.read_bytes(), stat.st_mode & 0o777, (stat.st_uid, stat.st_gid))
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


def main():
    parser = argparse.ArgumentParser()
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--online", action="store_true")
    source.add_argument("--local", type=Path)
    source.add_argument("--setup", action="store_true")
    options = parser.parse_args()
    if os.geteuid() != 0:
        parser.error("Run as root.")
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
