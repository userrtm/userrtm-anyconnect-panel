"""Offline v1.8.80 QEMU migration tests. Only synthetic accounts on throwaway disks."""

import base64
import hashlib
import json
import os
import runpy
import secrets
import sqlite3
import subprocess as sp
import sys
import time
from pathlib import Path as P

if (
    not __debug__
    or __file__ != "/lab/data/migration.py"
    or "userrtm.lab=1" not in P("/proc/cmdline").read_text().split()
    or not P("/dev/vdc").is_block_device()
    or not P("/lab/ready").is_file()
    or not P("/run/move").is_mount()
    or sp.check_output(["systemd-detect-virt", "--vm"], text=True).strip() not in ("kvm", "qemu")
):
    raise SystemExit("Run only in the disposable offline test VM")
helper = "/usr/local/sbin/ocserv-panel-helper"
api = runpy.run_path(helper)
root = P("/etc/ocserv-panel")
wg = P("/etc/wireguard/userrtm-hub.conf")
data = P("/run/move")


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def mark(name, *info):
    print("LAB_" + name, *info, flush=True)


def action(op, reject=None, **kwargs):
    p = sp.run([helper], input=json.dumps(dict(op=op, **kwargs)), text=True, stdout=sp.PIPE, timeout=135)
    response = json.loads(p.stdout)
    if reject:
        assert not response["ok"] and p.returncode and response["error"] == reject, op
        return
    if not response["ok"]:
        print("LAB_HELPER_REJECTED", op, str(response.get("error"))[:96], flush=True)
        raise RuntimeError(op)
    return response["data"]


def seed_extra():
    gateway = "edge.example.test"
    node = action("add_node", name="Test", host="node.example.test")["id"]
    peerkey = sp.check_output(["wg", "pubkey"], input=sp.check_output(["wg", "genkey"])).decode().strip()
    reg = action("tunnel_enroll", domain=gateway, automatic=True, public_ip="8.8.8.8")
    action("tunnel_sync", key=reg["key"], wireguard_key=peerkey, forwarding_ready=True)
    state = api["load_tunnels"]()
    entry = state["gateways"][gateway]
    entry["applied"] = entry["desired"]
    entry["progress"]["completed_at"] = int(time.time())
    api["save_tunnels"](state)
    meta = api["load_meta"]()
    base = meta["users"]["fixture"]
    base["profile_token"] = secrets.token_urlsafe(32)
    setup = api["setup_cipher"]()
    base.update(
        api["setup_credentials"]("fixture", setup.encrypt(P("/lab/test-login").read_bytes().strip()).decode())
    )
    meta["tunnel_policy"] = {"managed": [gateway], "default": ""}
    with sqlite3.connect(root / "traffic.db") as db:
        db.execute("CREATE TABLE IF NOT EXISTS usage (username TEXT PRIMARY KEY, up INTEGER, down INTEGER)")
        for i, (name, grant) in enumerate(
            [("gatewayacct", {"tunnel": gateway}), ("nodeacct", {"nodes": [node]})], 2
        ):
            pw = secrets.token_hex(14)
            api["set_password"](name, pw)
            api["set_connection_limit"](name, i)
            credentials = api["setup_credentials"](name, setup.encrypt(pw.encode()).decode())
            meta["users"][name] = dict(
                status="active",
                expires_at=int(time.time()) + i * 86400,
                created_at=int(time.time()),
                max_same_clients=i,
                profile_token=secrets.token_urlsafe(32),
                **credentials,
                **grant,
            )
            db.execute("INSERT OR REPLACE INTO usage VALUES (?,?,?)", (name, 340000 * i, 9876543 * i))
        db.execute("INSERT OR REPLACE INTO usage VALUES (?,?,?)", ("fixture", 12345678, 44332211))
        db.commit()
    api["save_meta"](meta)
    mark("SEED_OK", "three accounts, 1 gateway, 1 node")


def semantic():
    meta = api["load_meta"]()
    gw = api["load_tunnels"]()["gateways"]
    nodes = api["load_nodes"]()["nodes"]
    assert len(gw) == 1 and len(nodes) == 1 and len(meta["users"]) == 3
    assert api["tunnel_membership"](meta, gw, strict=True)[0] == {"edge.example.test": {"gatewayacct"}}
    node = list(nodes)[0]
    assert api["tunnel_allows"](meta, node, {"username": "nodeacct"})
    assert not api["tunnel_allows"](meta, node, {"username": "gatewayacct"})
    assert not api["tunnel_allows"](meta, "local", {"username": "nodeacct", "ingress_ip": "127.0.0.1"})
    users = {}
    for user, row in meta["users"].items():
        assert api["has_setup_password"](row, api["users_list"]()[user])
        token = row["profile_token"]
        assert api["active_customer"](token, "profile_token", meta)[0] == user
        assert api["active_customer"](row["setup_token"], "setup_token", meta)[0] == user
        assert row["expires_at"] > time.time()
        clear = api["setup_cipher"]().decrypt(row["setup_password"].encode())
        users[user] = {
            "password": digest(clear),
            "metadata": {
                k: row.get(k)
                for k in (
                    "profile_token",
                    "setup_token",
                    "status",
                    "expires_at",
                    "max_same_clients",
                    "tunnel",
                    "nodes",
                )
            },
            "limit": (P("/etc/ocserv/config-per-user") / user).read_text(),
        }
        if user == "fixture" and not P("/lab/test-login").exists():
            P("/lab/test-login").write_bytes(clear + b"\n")
    with sqlite3.connect(root / "traffic.db") as db:
        usage = list(db.execute("SELECT username,up,down FROM usage ORDER BY username"))
        assert len(usage) == 3 and db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    with sqlite3.connect("/var/lib/ocserv-panel/panel.db") as db:
        assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        admins = list(db.execute("SELECT username,password_hash FROM admins ORDER BY username"))
        assert admins
    files = [
        root / "secret_key",
        root / "tunnel-hub.json",
        wg,
        P("/etc/ocserv/ocpasswd"),
        P("/etc/ocserv/ocserv.conf"),
        P("/var/lib/ocserv-panel/network.json"),
    ]
    assert wg.stat().st_mode & 0o777 == 0o600 and wg.stat().st_uid == 0
    public = api["read_tunnel_hub"]()["public_key"]
    assert (
        sp.check_output(
            ["wg", "pubkey"], input=wg.read_text().split("PrivateKey = ")[1].splitlines()[0] + "\n", text=True
        ).strip()
        == public
    )
    mapped = dict(
        users=users,
        usage=usage,
        admins=admins,
        files=[digest(f.read_bytes()) for f in files],
        gateway=gw["edge.example.test"]["hub_key"],
        node=nodes[node]["token_digest"],
    )
    return {k: digest(json.dumps(v, sort_keys=True).encode()) for k, v in mapped.items()}


def local_checks():
    # Keep the actual upgrade rollback copy, exercise policy on synthetic
    # copies, and make sure no customer ZIP is ever rotated by this policy.
    updater = "/opt/ocserv-panel/update_panel.py"
    u = runpy.run_path(updater)
    stats = u["snapshot_storage"]()
    assert stats["free_bytes"] > 0 and stats["snapshot_count"] >= 1 and stats["keep"] == 0
    assert stats["warning"] == (stats["free_bytes"] < max(512 * 1024**2, stats["total_bytes"] // 10))
    marker = json.loads(u["recovery_marker"]().read_bytes())
    original = u["CONFIG"].with_name(marker["file"])
    (safety,) = api["BACKUP_DIR"].glob("userrtm-panel-pre-update-*.zip")
    before = digest(safety.read_bytes())
    for i in range(5):
        path = original.with_name(f"userrtm-panel-update-backup-{time.time_ns() + i}.tar.gz")
        path.write_bytes(original.read_bytes())
        path.chmod(0o600)
    u["prune_software_archives"]()
    assert u["snapshot_storage"]()["snapshot_count"] >= 6
    sp.run(["/usr/bin/python3", "-I", updater, "--snapshot-keep", "3"], stdout=sp.DEVNULL, check=True)
    u["prune_software_archives"]()
    assert original.exists() and digest(original.read_bytes()) == marker["sha256"]
    assert 3 <= u["snapshot_storage"]()["snapshot_count"] <= 4
    assert safety.is_file() and digest(safety.read_bytes()) == before
    mark("RETENTION_OK", "storage, opt-in pruning, protected customer zip and critical rollback")
    # No external communication. Feed local confirmation events for two
    # isolated test destinations, verify their histories never overlap.
    a = {"token": secrets.token_urlsafe(34), "chat_id": "-218781", "scoped_history": True}
    b = dict(a, chat_id="-218782")
    now = int(time.time())

    def last(options):
        return api["telegram_history"](api["telegram_job"](options))["last_success_at"]

    api["write_telegram_job"]({"phase": "sent", "updated_at": now - 3, "kind": "manual"}, a)
    assert last(a) == now - 3 and last(b) is None
    api["write_telegram_job"]({"phase": "failed", "updated_at": now - 2, "kind": "manual"}, b)
    assert last(a) == now - 3 and last(b) is None
    api["write_telegram_job"]({"phase": "sent", "updated_at": now - 1, "kind": "manual"}, b)
    assert last(a) == now - 3 and last(b) == now - 1
    mark("DELIVERY_HISTORY_OK", "local-only, two independent simulated destinations")


def export():
    local_checks()
    seed_extra()
    fields = semantic()
    phrase = secrets.token_urlsafe(25)
    record = action("migration_export", passphrase=phrase)
    encrypted = base64.b64decode(record["archive_b64"])
    assert (
        encrypted.startswith(api["MIGRATION_MAGIC"])
        and b"fixture" not in encrypted
        and b"PrivateKey" not in encrypted
    )
    data.joinpath("move.ugbackup").write_bytes(encrypted)
    data.joinpath("expected.json").write_text(json.dumps(fields))
    data.joinpath("lab-secret").write_text(phrase)
    mark("ENCRYPTED_EXPORT", len(encrypted))
    preview = action("migration_preview", archive_b64=record["archive_b64"], passphrase=phrase)
    assert (
        not preview["ready"] and "not_empty" in preview["blockers"] and "hub_conflict" in preview["blockers"]
    )
    mark("NOT_EMPTY_REJECTED")


def import_data():
    assert not api["users_list"]() and not wg.exists()
    regular = [root / "tls/fullchain.pem", root / "tls/privkey.pem", root / "api-token"]

    def sha(paths):
        return [digest(f.read_bytes()) for f in paths]

    kept = sha(regular)
    checks = regular + [root / "secret_key", P("/etc/ocserv/ocserv.conf"), P("/etc/ocserv/ocpasswd")]
    initial = sha(checks)
    b = data.joinpath("move.ugbackup").read_bytes()
    phrase = data.joinpath("lab-secret").read_text()
    args = dict(archive_b64=base64.b64encode(b).decode(), passphrase=phrase)
    corrupt = base64.b64encode(b[:-1] + bytes([b[-1] ^ 1])).decode()
    action("migration_preview", archive_b64=corrupt, passphrase=phrase, reject="migration_invalid")
    action(
        "migration_preview",
        archive_b64=args["archive_b64"],
        passphrase=phrase + "x",
        reject="migration_invalid",
    )
    assert initial == sha(checks) and not wg.exists()
    mark("WRONG_PASSWORD_CORRUPT_REJECTED")
    pre = action("migration_preview", **args)
    assert pre["ready"] and pre["hub"] and len(pre["token"]) == 64, pre.get("blockers", [])
    assert [pre[i] for i in ("users", "nodes", "tunnels", "usage_rows", "limits")] == [3, 1, 1, 3, 3]
    assert initial == sha(checks) and not wg.exists()
    mark("MIGRATION_PREVIEW_OK", "3 accounts, 1 node, 1 gateway, 3 limits, 3 usage rows")
    action("migration_restore", **args, confirm=True, token="0" * 64, reject="migration_stale")
    assert initial == sha(checks) and not wg.exists()
    mark("STALE_PREVIEW_REJECTED")
    # Force a post-write HTTPS verification error exactly once inside this
    # disposable process. The real rollback path still restores real services.
    body = api["migration_open"](b, phrase)
    apply = api["apply_backup_archive"]
    previous = apply.__globals__["verify_restored_panel"]

    def simulated():
        if wg.exists():
            raise RuntimeError("Offline fault injection")
        return previous()

    apply.__globals__["verify_restored_panel"] = simulated
    try:
        try:
            apply(body, migration=True)
        except RuntimeError as err:
            assert "previous files and service states restored" in str(err)
        else:
            raise AssertionError("Expected injected rollback")
    finally:
        apply.__globals__["verify_restored_panel"] = previous
    assert initial == sha(checks) and not wg.exists() and not api["users_list"]()
    previous()
    assert not sp.call(["systemctl", "is-active", "--quiet", "ocserv"])
    mark("REAL_RESTORE_ROLLBACK_OK")
    ticket = action("migration_restore", **args, confirm=True, token=pre["token"])
    assert ticket["started"]
    status = P("/etc/ocserv-panel/restore-status.json")
    for _ in range(150):
        if status.is_file():
            report = json.loads(status.read_bytes())
            if report.get("id") == ticket["restore_id"] and report.get("phase") in ("restored", "failed"):
                assert report["phase"] == "restored", report.get("error_code")
                break
        time.sleep(1)
    else:
        raise TimeoutError("no status from worker")
    assert kept == sha(regular) and not P("/sys/class/net/userrtm-hub").exists()
    actual = semantic()
    desired = json.loads(data.joinpath("expected.json").read_text())
    assert actual == desired, [key for key, v in desired.items() if v != actual.get(key)]
    P("/lab/public").write_text(api["read_tunnel_hub"]()["public_key"] + "\n")
    mark(
        "MIGRATION_RESTORE_OK",
        "3 customer grants, account links, secrets, credentials, expiry, traffic, limits, encrypted node, gateway, hub identity and original host HTTPS",
    )


if __name__ == "__main__":
    os.umask(0o077)
    {"export": export, "import": import_data}[sys.argv[1]]()
