"""Opt-in only: python3 -m pytest -q -s -o python_functions=exercise_* tests/test_ac30_g7_load.py"""
import sqlite3
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from math import ceil
from statistics import median
from threading import Event
from types import SimpleNamespace

from test_session_admission import fleet, gated, hook, installed


def exercise_backup_load(gated):
    """Three independent hook/SQLite writers, encrypted backups and two simulated Nodes."""
    h, local, (east, west), _ = gated
    local.DB = h.META.with_name("traffic.db")
    (h.USER_CONFIG_DIR / "alice").write_text("max-same-clients = 1\n")
    with h.PASSWD.open("a") as out:
        out.write("carol:*:$6$example$accountThree\n")
    metadata = h.load_meta()
    metadata["users"]["carol"] = {"status": "active"}
    h.save_meta(metadata)
    for node in (east, west):
        node.agent.synchronize()
    clients = [(local, "alice"), (east.traffic, "bob"), (west.traffic, "carol")]
    for server, _ in clients:
        server.os = SimpleNamespace(**vars(server.os))  # Keep the actual process environment untouched.

    key = h.new_telegram_key("load-fixture")
    h.telegram_settings = lambda: {"encryption": key}
    snapshot = Event()
    copy_db = h.backup_database_bytes

    def slow_copy(path, **kwargs):
        if path == h.PANEL_DATABASE:
            snapshot.set()
            time.sleep(0.35)  # Hold an actual read transaction, without holding CUSTOMER_LOCK.
        return copy_db(path, **kwargs)

    h.backup_database_bytes = slow_copy

    def backup():
        path, data = h.create_backup(live=True, telegram_encryption=h.telegram_key(h.telegram_settings()))
        assert path.read_bytes() == data
        archive = h.open_backup_upload(data, encrypted=True)
        bundle, manifest = h.validate_backup_archive(archive)
        with bundle:
            h.validate_backup_payload(bundle, manifest)

    def invoke(client, event, worker):
        server, name = client
        server.os.environ = {"REASON": event, "USERNAME": name, "ID": str(worker),
                             "STATS_BYTES_IN": "1024", "STATS_BYTES_OUT": "2048"}
        started = time.monotonic()
        accepted = hook(server, worker, event=event, name=name)
        elapsed = (time.monotonic() - started) * 1000
        if accepted:
            server.save_session()
        return accepted, elapsed

    rounds = 121
    timings, during, rejected, released = [], [], 0, 0
    started = time.monotonic()
    with ThreadPoolExecutor(max_workers=4) as pool:
        for i in range(rounds):
            time.sleep(max(0, started + i - time.monotonic()))
            job = None
            if i % 5 == 0:
                snapshot.clear()
                job = pool.submit(backup)
                if not snapshot.wait(5):
                    job.result()
                    raise AssertionError("Backup never reached the panel snapshot")
            worker = i + 100
            connections = [pool.submit(invoke, client, "connect", worker) for client in clients]
            for connection in connections:
                allowed, latency = connection.result()
                assert allowed, (i, latency)
                timings.append(latency)
                if job and not job.done():
                    during.append(latency)
            # All three slots must remain occupied until the disconnect callbacks.
            for server, name in clients:
                assert not hook(server, worker + 10000, name=name)
                rejected += 1
            disconnections = [pool.submit(invoke, client, "disconnect", worker) for client in clients]
            for disconnect in disconnections:
                assert disconnect.result()[0]
                released += 1
            if job:
                job.result()
                for node in (east, west):
                    node.agent.synchronize()
    elapsed = time.monotonic() - started
    expected = (rounds * 1024, rounds * 2048)
    for server, name in clients:
        with closing(sqlite3.connect(server.DB)) as db:
            assert db.execute("SELECT up, down FROM usage WHERE username=?", (name,)).fetchone() == expected
            assert not db.execute("SELECT * FROM active_devices").fetchall()
    for node, name in ((east, "bob"), (west, "carol")):
        row = h.read_node_usage(node.id)["users"][name]
        assert (row["upload"], row["download"]) == expected
    assert during
    print(f"{elapsed:.2f}s, {len(timings)} accepted, {rejected} over-limit denied, {released} released")
    for title, samples in (("all", timings), ("during backup", during)):
        p95 = sorted(samples)[ceil(len(samples) * 0.95) - 1]
        print(f"{title} n={len(samples)}, ms p50={median(samples):.2f} p95={p95:.2f} max={max(samples):.2f}")
