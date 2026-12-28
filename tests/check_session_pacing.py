#!/usr/bin/python3 -I
"""Root-only, offline Linux A/B/A test of the actual session pacing helpers.

Run in a disposable VM with iproute2, tun and sch_fq. All network operations
take place in an anonymous namespace with no uplink. Two file descriptors
stand in for two VPN workers reading their respective TUN downlinks. A
third TUN simulates the incoming Internet link for the forwarding test.
"""
import ctypes
import fcntl
import importlib.util
import os
from pathlib import Path
import select
import socket
import statistics
import struct
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager


COUNT, SIZE, MBPS = 40, 1000, 8
HANDLE, FOREIGN = 0x7A21, 0x7B42


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


def isolate():
    require(os.geteuid() == 0, 'Use root in a disposable Linux guest')
    libc = ctypes.CDLL(None, use_errno=True)
    if libc.unshare(0x40000000) != 0:  # CLONE_NEWNET, including on Python 3.10
        err = ctypes.get_errno()
        raise OSError(err, os.strerror(err))
    require([name for _, name in socket.if_nameindex()] == ['lo'], 'Unexpected network device')
    # This sysctl belongs to the new private namespace, which exits with us.
    Path('/proc/sys/net/ipv4/ip_forward').write_text('1\n')


def load_pacing():
    here = Path(__file__).resolve().parent
    script = here.parent / 'scripts' / 'ios-tunnel-pacing.py'
    if not script.is_file():
        script = here / script.name  # Flat test bundle inside the guest
    spec = importlib.util.spec_from_file_location('ios_pacing', script)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


@contextmanager
def session(number):
    name = f'vpns{number}'
    local, peer = f'198.18.{number}.1', f'198.18.{number}.2'
    with open('/dev/net/tun', 'r+b', buffering=0) as tun, socket.socket(
            socket.AF_INET, socket.SOCK_DGRAM) as sender:
        # TUNSETIFF, IFF_TUN | IFF_NO_PI | IFF_TUN_EXCL. Never persist the device.
        request = struct.pack('16sH22x', name.encode(), 0x0001 | 0x1000 | 0x8000)
        fcntl.ioctl(tun.fileno(), 0x400454CA, request)
        subprocess.run(['ip', 'link', 'set', 'dev', name, 'mtu', '1254', 'up'], check=True)
        subprocess.run(['ip', '-4', 'addr', 'add', local, 'peer', peer + '/32', 'dev', name], check=True)
        sender.setsockopt(socket.SOL_SOCKET, socket.SO_BINDTODEVICE, name.encode() + b'\0')
        sender.bind((local, 41000))
        sender.connect((peer, 41001))
        yield name, socket.if_nametoindex(name), tun.fileno(), sender


def udp_header(source, destination):
    """IPv4 header with DF and a UDP header (optional UDPv4 checksum omitted)."""
    ip = struct.pack('!BBHHHBBH4s4s', 0x45, 0, SIZE + 28, 0, 0x4000, 64,
                     socket.IPPROTO_UDP, 0, source, destination)
    total = sum(struct.unpack('!10H', ip))
    while total > 65535:
        total = (total & 65535) + (total >> 16)
    ip = ip[:10] + struct.pack('!H', 65535 - total) + ip[12:]
    return ip + struct.pack('!HHHH', 41000, 41001, SIZE + 8, 0)


def burst(pool, sessions, trial, ingress):
    """Interleave two single-flow bursts. Read both TUNs while sending."""
    data = [struct.pack('!HH', trial, seq) + bytes(SIZE - 4) for seq in range(COUNT)]
    stamps = {fd: [] for _, _, fd, _ in sessions}
    destinations = {fd: socket.inet_aton(sock.getpeername()[0]) for _, _, fd, sock in sessions}
    if ingress:
        source = socket.inet_aton(ingress[3].getpeername()[0])
        headers = {fd: udp_header(source, dst) for fd, dst in destinations.items()}

    def transmit():
        time.sleep(0.01)  # Let the reader enter select, including on one-vCPU guests.
        for packet in data:
            for _, _, fd, sock in sessions:
                if ingress:
                    wrote = os.write(ingress[2], headers[fd] + packet)
                    require(wrote == SIZE + 28, 'Short TUN injection')
                else:
                    require(sock.send(packet) == SIZE, 'Short UDP send')

    sent = pool.submit(transmit)
    deadline = time.monotonic() + 3
    while any(len(samples) < COUNT for samples in stamps.values()):
        ready, _, _ = select.select(list(stamps), [], [], max(0, deadline - time.monotonic()))
        if not ready:
            sent.result(timeout=1)
            raise RuntimeError(f'Missing TUN packets: {[len(v) for v in stamps.values()]}')
        for fd in ready:
            raw = os.read(fd, 2048)
            now = time.monotonic_ns()
            if raw[0] >> 4 != 4 or raw[9] != socket.IPPROTO_UDP:
                continue  # e.g. IPv6 neighbour discovery
            if ingress:
                require(raw[8] == 63 and raw[12:16] == source, 'Expected one forwarded IPv4 hop')
            offset = (raw[0] & 15) * 4
            require(raw[16:20] == destinations[fd] and struct.unpack_from('!HH', raw, offset)
                    == (41000, 41001), 'UDP delivered to the wrong worker')
            seq = len(stamps[fd])
            require(seq < COUNT and raw[offset + 8:] == data[seq], 'Reordered or damaged UDP payload')
            stamps[fd].append(now)
    sent.result(timeout=1)
    return [(v[-1] - v[0]) / 1e6 for v in stamps.values()]


def phase(pool, sessions, ingress, start, label):
    trials = [burst(pool, sessions, n, ingress) for n in range(start, start + 3)]
    target, control = map(statistics.median, zip(*trials))
    print(f'{label}: median TUN receive span, selected {target:.2f} ms, '
          f'control {control:.2f} ms ({COUNT} x {SIZE} B UDP per flow)', flush=True)
    return target, control


def snapshot(api, name):
    return [(q['kind'], q['handle']) for q in api.queues(name) if q.get('root')]


def rejected(api, index, reason):
    try:
        api.add_pacing(index, HANDLE, MBPS)
    except (OSError, ValueError, RuntimeError):
        return
    raise RuntimeError(f'Pacing unexpectedly accepted {reason}')


def watchdog(api, index):
    # Execute the timer payload in the same private namespace. The guest has
    # no systemd, so this checks the cleanup action, not timer scheduling.
    subprocess.run([sys.executable, '-I', '-c', api.WATCHDOG, api.packet(index, HANDLE).hex()],
                   check=True, timeout=15)


def exercise(api):
    with session(1) as first, session(2) as second, session(3) as upstream, \
            ThreadPoolExecutor(max_workers=1) as pool:
        name, index = first[:2]
        control, other = second[:2]
        original, untouched = snapshot(api, name), snapshot(api, control)
        require(original and untouched, 'Missing initial root queues')
        for ingress in (None, upstream):
            print('Forwarded UDP' if ingress else 'Locally generated UDP', flush=True)
            sessions = first, second
            before, _ = phase(pool, sessions, ingress, 0, 'Before')
            previous = api.original_queue(name)
            api.add_pacing(index, HANDLE, MBPS)
            try:
                require(snapshot(api, name) == [('fq', f'{HANDLE:x}:')], 'Wrong paced queue')
                require(api.root_queue(name)['options']['maxrate'] == MBPS * 125000, 'Wrong rate')
                require(snapshot(api, control) == untouched, 'Control queue changed')
                during, concurrent = phase(pool, sessions, ingress, 3, 'Paced')
            finally:
                api.restore(name, index, HANDLE, previous)
            require(snapshot(api, name) == original, 'Original queue not restored')
            after, _ = phase(pool, sessions, ingress, 6, 'Restored')
            # Check the measured span, not exact individual timer ticks under emulation.
            nominal = (COUNT - 1) * (SIZE + 28) * 8 / (MBPS * 1000)
            require(during > 0.4 * nominal and during > max(before, after, concurrent) + 0.2 * nominal,
                    'No clear separation between paced and untreated bursts')
        subprocess.run(['tc', 'qdisc', 'add', 'dev', control, 'root', 'handle',
                        f'{FOREIGN:x}:', 'fq'], check=True)
        rejected(api, other, 'a foreign explicit qdisc')
        watchdog(api, other)
        require(snapshot(api, control) == [('fq', f'{FOREIGN:x}:')], 'Foreign queue changed')
        api.add_pacing(index, HANDLE, MBPS)
        watchdog(api, index)
        require(snapshot(api, name) == original, 'Watchdog failed to restore original queue')
    require([name for _, name in socket.if_nameindex()] == ['lo'], 'TUN devices not removed')
    with session(1) as replacement:
        require(replacement[1] != index, 'Expected a fresh interface index')
        rejected(api, index, 'a stale interface index')
        api.add_pacing(replacement[1], HANDLE, MBPS)
        watchdog(api, index)
        require(snapshot(api, name) == [('fq', f'{HANDLE:x}:')], 'Reused name targeted by stale cleanup')
        api.del_pacing(replacement[1], HANDLE)
    print('All UDP payloads verified. Isolation, restoration, watchdog and stale target checks passed.')


if __name__ == '__main__':
    sys.dont_write_bytecode = True
    isolate()
    exercise(load_pacing())
