#!/usr/bin/python3 -I
"""Temporary, opt-in per-flow pacing for one live iPhone tunnel on the hub.

Run with a panel username. Without --trial this only checks eligibility.
No change to the VPN, its access rules, packet size, or persistent settings.
"""
import argparse
import errno
import fcntl
import json
import os
from pathlib import Path
import re
import runpy
import secrets
import signal
import socket
import stat
import struct
import subprocess
import sys
import time

HELPER = Path('/usr/local/sbin/ocserv-panel-helper')
TRAFFIC = Path('/usr/local/sbin/ocserv-panel-traffic')
UPDATE = Path('/run/ocserv-panel-update.lock')
TC = '/usr/sbin/tc'
SAFE_PATH = '/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin'
# linux/rtnetlink.h, linux/netlink.h, linux/pkt_sched.h
NEWQDISC, DELQDISC, TC_H_ROOT = 36, 37, 0xffffffff
REQUEST, ACK, EXCL, CREATE = 1, 4, 0x200, 0x400
KIND, OPTIONS = 1, 2
LIMIT, FLOW_LIMIT, QUANTUM, INITIAL, PACING, MAX_RATE = 1, 2, 3, 4, 5, 7


class Stop(RuntimeError):
    """Only explicit, non-sensitive messages are shown to the operator."""


def check(ok, message):
    if not ok:
        raise Stop(message)


def attr(kind, data):
    return struct.pack('=HH', len(data) + 4, kind) + data + bytes(-len(data) % 4)


def packet(index, handle, mbps=None):
    """Bind the mutation to a kernel ifindex, never to a reusable vpns name."""
    if not (type(index) is int and 1 < index < 2**31 and
            type(handle) is int and 1 <= handle < 0xff00):
        raise ValueError('invalid identifier')
    flags = REQUEST | ACK
    body = struct.pack('=BxxxiIII', socket.AF_UNSPEC, index, handle << 16, TC_H_ROOT, 0)
    body += attr(KIND, b'fq\0')
    op = DELQDISC
    if mbps is not None:
        if type(mbps) is not int or not 4 <= mbps <= 50:
            raise ValueError('invalid rate')
        op = NEWQDISC
        flags |= EXCL | CREATE
        opts = ((LIMIT, 256), (FLOW_LIMIT, 80), (QUANTUM, 1514), (INITIAL, 1514),
                (PACING, 1), (MAX_RATE, mbps * 125000))
        body += attr(OPTIONS, b''.join(attr(k, struct.pack('=I', v)) for k, v in opts))
    return struct.pack('=IHHII', len(body) + 16, op, flags, 1, 0) + body


def submit(message):
    with socket.socket(socket.AF_NETLINK, socket.SOCK_RAW, socket.NETLINK_ROUTE) as sock:
        sock.settimeout(2)
        sock.sendto(message, (0, 0))
        data, address = sock.recvfrom(65536)
    length, reply, _, seq, _, error = struct.unpack_from('=IHHIIi', data)
    if address[0] != 0 or not 20 <= length <= len(data) or reply != 2 or seq != 1 or error > 0:
        raise OSError('invalid netlink response')
    if error:
        raise OSError(-error, os.strerror(-error))


def add_pacing(index, handle, mbps):
    submit(packet(index, handle, mbps))


def del_pacing(index, handle):
    submit(packet(index, handle))


def queues(device):
    if not re.fullmatch(r'vpns[0-9]{1,10}', device):
        raise ValueError('not a VPN interface')
    out = subprocess.run([TC, '-j', '-s', 'qdisc', 'show', 'dev', device],
                         text=True, capture_output=True, check=True, timeout=2)
    return json.loads(out.stdout)


def root_queue(device):
    row, = queues(device)
    check(row.get('root') is True, 'Özel trafik sırası var. İşlem yapılmadı.')
    return row


def original_queue(device):
    row = root_queue(device)
    check(row.get('handle') == '0:' and row.get('kind') in
          ('noqueue', 'pfifo_fast', 'fq_codel', 'fq', 'pfifo', 'sfq'),
          'Mevcut özel trafik ayarları korunuyor.')
    check(row.get('backlog', 0) == 0 and row.get('qlen', 0) == 0,
          'Trafik sırası dolu. Kısa bir süre sonra tekrar dene.')
    return row['kind']


def update_idle():
    # Probe the same advisory lock as update_panel.py. Never wait for it or
    # keep it while reading data, measuring, or sending netlink requests.
    try:
        fd = os.open(UPDATE, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except FileNotFoundError:
        return
    try:
        fcntl.flock(fd, fcntl.LOCK_SH | fcntl.LOCK_NB)
    except BlockingIOError:
        raise Stop('Panel güncellemesi veya bakım sürüyor. Deneme durdu.') from None
    finally:
        os.close(fd)


def trusted_program(path):
    for parent in (*reversed(path.parents), path):
        st = parent.lstat()
        kind = stat.S_ISREG if parent == path else stat.S_ISDIR
        check(kind(st.st_mode) and st.st_uid == 0 and not st.st_mode & 0o022,
              'Panel dosyalarının sahibi veya izinleri doğrulanamadı.')
    return runpy.run_path(str(path))


def select_target(hub, traffic, user):
    """Require one iPhone worker, an actual WireGuard ingress and exact active profile."""
    check(re.fullmatch(r'[A-Za-z0-9_-]{1,32}', user), 'Hesap adı geçersiz.')
    rows = [r for r in hub['read_tunnel_sessions'](timeout=1)
            if r.get('Username') == user and r.get('State') == 'connected']
    check(len(rows) == 1, 'Bu hesapla ana sunucuda yalnız bir iPhone tünel oturumu açık olmalı.')
    row = rows[0]
    # occtl here uses local minutes. Hook records require a verified Unix time.
    sample = {k: v for k, v in row.items() if k not in ('Connected at', 'Last connected at')}
    start = str(sample.get('raw_connected_at', ''))
    timed = re.fullmatch(r'[1-9][0-9]{0,11}', start)
    if timed:
        check(int(start) <= time.time(), 'Oturum saati doğrulanamadı.')
    else:
        start = row.get('Connected at') or row.get('Last connected at')
    detail = traffic['session_detail'](sample, None if timed else {})
    check(re.match(r'(?i)^iphone(?:\b|[0-9])', detail.get('model', ''))
          and not re.search('android|windows|linux', detail.get('platform', ''), re.I)
          and detail.get('transport') == 'DTLS', 'iPhone ve DTLS oturumu birlikte doğrulanamadı.')
    meta = hub['load_meta']()
    token = meta['users'][user].get('profile_token')
    gates = hub['load_tunnels']()['gateways']
    ingress = hub['gateway_session_ip'](row)
    key = hub['ingress_maps'](gates)[0].get(ingress)
    check(key and key != 'local' and hub['verified_ingress'](gates, key),
          'Doğrulanmış WireGuard tüneli gerekiyor. Node ve doğrudan girişler kapsam dışı.')
    check(hub['tunnel_allows'](meta, 'local', {'username': user, 'ingress_ip': ingress,
                                              'vhost': row.get('vhost', '')}),
          'Tünel erişimi doğrulanamadı.')
    req = dict(username=user, expected_profile=token, gateway=key)
    total, selected = hub['probe_inventory'](req, traffic['dtls_session'])
    check(total == len(selected) == 1, 'Tek açık tünel oturumu gerekiyor.')
    target, = selected
    check(target[0] == row.get('Device') and target[1] == row.get('IPv4')
          and target[4:] == (str(row.get('ID')), start, ingress, 'dtls')
          and re.fullmatch(r'vpns[0-9]{1,10}', target[0]),
          'Oturum değişti. Deneme durdu.')
    return target, key, token


def same_device(device, index):
    try:
        return socket.if_nametoindex(device) == index
    except OSError as exc:
        if exc.errno not in (None, errno.ENODEV, errno.ENXIO):
            raise
        return False


def ephemeral_tun(device, index):
    # ocserv creates a new, non-persistent IFF_TUN per worker. Never change a
    # persistent device that a later login could inherit with the same index.
    flags = int((Path('/sys/class/net') / device / 'tun_flags').read_text().strip(), 0)
    check(flags & 0x0803 == 0x0001 and same_device(device, index),
          'Geçici VPN arayüzü doğrulanamadı.')


def owned(row, handle):
    return row.get('kind') == 'fq' and row.get('handle') == f'{handle:x}:'


# A transient, independent timer also reverts a killed terminal process. It
# receives a prebuilt DELQDISC for precisely this ifindex + handle. No profile,
# username, address, path to this script, or general shell command is passed.
WATCHDOG = """
import socket, sys, struct
from time import sleep
msg = bytes.fromhex(sys.argv[1])
for attempt in range(3):
    try:
        with socket.socket(socket.AF_NETLINK, socket.SOCK_RAW, socket.NETLINK_ROUTE) as sock:
            sock.settimeout(2)
            sock.sendto(msg, (0, 0))
            data, address = sock.recvfrom(65536)
        error = struct.unpack_from('=i', data, 16)[0]
        if address[0] == 0 and error in (0, -2, -19, -22):
            sys.exit(0)
    except (OSError, struct.error):
        pass
    sleep(1)
sys.exit(1)
"""


def arm_cleanup(index, handle, seconds):
    unit = 'userrtm-ios-trial-' + secrets.token_hex(10)
    command = ['/usr/bin/systemd-run', '--quiet', '--collect', '--unit=' + unit,
               '--timer-property=AccuracySec=1s', f'--on-active={seconds + 15}s',
               '--description=Restore temporary iPhone queue', '--',
               '/usr/bin/python3', '-I', '-c', WATCHDOG, packet(index, handle).hex()]
    result = subprocess.run(command, capture_output=True, timeout=6)
    check(result.returncode == 0, 'Otomatik geri alma kurulamadı. Deneme başlamadı.')
    return unit


def disarm(unit):
    try:
        subprocess.run(['/usr/bin/systemctl', 'stop', unit + '.timer'],
                       timeout=5, capture_output=True)
    except (OSError, subprocess.SubprocessError):
        pass  # The one-shot exact-handle deletion remains safe after normal cleanup.


def restore(device, index, handle, previous):
    if not same_device(device, index):
        return
    row = root_queue(device)
    if not owned(row, handle):
        # The operator may have replaced our queue in the meantime.
        check((row['kind'], row.get('handle')) == (previous, '0:'),
              'Sıra başka bir işlemle değişti. Üzerine yazılmadı.')
        return
    # Avoid flushing a burst that is just leaving the trial queue.
    for _ in range(15):
        if not row.get('qlen'):
            break
        time.sleep(0.01)
        row = root_queue(device)
        check(owned(row, handle), 'Sıra değişti. Üzerine yazılmadı.')
    del_pacing(index, handle)
    if same_device(device, index):
        after = root_queue(device)
        check((after['kind'], after.get('handle')) == (previous, '0:'),
              'Deneme sırası kaldırıldı. Önceki sıra doğrulanamadı.')


def guard(identity, current, handle=None, rate=None):
    update_idle()
    check(current() == identity, 'Oturum veya hesap değişti. Deneme durdu.')
    device, _, _, index = identity[0][:4]
    check(same_device(device, index), 'VPN arayüzü değişti.')
    if handle is not None:
        row = root_queue(device)
        check(owned(row, handle) and row['options']['maxrate'] == rate * 125000,
              'Deneme ayarı doğrulanamadı.')
        if row.get('drops', 0) >= 3 or row.get('qlen', 0) >= 64:
            raise Stop('Paket düşmesi veya sıra birikmesi görüldü. Deneme durdu.')


def observe(hub, identity, current, seconds, handle=None, rate=None):
    target = identity[0]
    read = hub['probe_tun_bytes']
    start = time.monotonic()
    initial = read(target)
    check(initial is not None, 'Oturum sayacı okunamadı.')
    previous, last = initial, start
    jitters, rtts, received, sent = [], [], 0, 0
    next_probe = start
    while time.monotonic() - start < seconds:
        remaining = seconds - (time.monotonic() - start)
        time.sleep(max(0, min(5, remaining)))
        guard(identity, current, handle, rate)
        counter = read(target)
        end = time.monotonic()
        check(counter is not None and all(a >= b for a, b in zip(counter, previous)),
              'Sayaç veya oturum değişti.')
        down = (counter[0] - previous[0]) * 8 / max(end - last, 0.001) / 1e6
        previous, last = counter, end
        # These are ICMP samples. Missing replies or sparse user traffic
        # must not be interpreted as measured video loss.
        if end >= next_probe:
            next_probe = end + 14
            try:
                sample = hub['probe_echo'](target)
            except (OSError, ValueError, subprocess.SubprocessError):
                sample = None
            if sample:
                sent += sample['sent']
                received += sample['received']
                if sample['jitter_ms'] is not None:
                    jitters.append(sample['jitter_ms'])
                if sample['latency_ms'] is not None:
                    rtts.append(sample['latency_ms'])
        label = 'Deneme' if handle else 'Önce'
        print(f'{label}  {min(int(end-start),seconds):3d}/{seconds} sn   ↓ {down:.2f} Mbit/sn', flush=True)
    guard(identity, current, handle, rate)

    def average(values):
        return f'{sum(values)/len(values):.1f} ms' if values else 'ölçülemedi'
    replies = f'{received}/{sent}' if sent else 'ölçülemedi'
    print(f'ICMP yanıtı {replies}   Ortalama gecikme {average(rtts)}   '
          f'Ortalama gecikme değişimi {average(jitters)}', flush=True)


def trial(hub, current, identity, seconds, rate):
    device, _, _, index = identity[0][:4]
    print('İlk 15 saniye mevcut ayarlarla ölçülüyor. TikTok açık kalsın.', flush=True)
    observe(hub, identity, current, 15)
    previous = original_queue(device)
    handle = 0x1000 + secrets.randbelow(0xee00)
    armed_at = time.monotonic()
    unit = arm_cleanup(index, handle, seconds)
    pending = False
    try:
        guard(identity, current)
        check(original_queue(device) == previous, 'Başlangıç ayarı değişti.')
        ephemeral_tun(device, index)
        check(time.monotonic() - armed_at < 12, 'Ön kontrol gecikti. Deneme başlamadı.')
        # EXCL prevents overwriting an administrator's explicit queue.
        pending = True
        try:
            add_pacing(index, handle, rate)
        except OSError as exc:
            if exc.errno in (errno.EEXIST, errno.EPERM, errno.ENODEV, errno.ENOENT, errno.EINVAL,
                             errno.EOPNOTSUPP, errno.EACCES):
                pending = False  # Explicit kernel refusal. A lost ACK still needs cleanup.
            raise
        guard(identity, current, handle, rate)
        print(f'Deneme başladı. Yalnız bu iPhone oturumunda akış başına {rate} Mbit/sn. '
              'Ctrl+C ile erken bitirebilirsin.', flush=True)
        observe(hub, identity, current, seconds, handle, rate)
    finally:
        if pending:
            try:
                restore(device, index, handle, previous)
            except Exception as exc:
                raise Stop('Geri dönüş doğrulanamadı. Koruma zamanlayıcısı açık bırakıldı. '
                           'Bu iPhone oturumunu kapatınca geçici sıra da kalkar.') from exc
        disarm(unit)
        if pending:
            print('Deneme ayarı artık etkin değil. VPN bağlantıları kapatılmadı.', flush=True)


def main():
    parser = argparse.ArgumentParser(allow_abbrev=False, description='Tek iPhone tünelinde geçici aktarım denemesi.')
    parser.add_argument('username', help='Paneldeki hesap adı')
    parser.add_argument('--trial', action='store_true', help='Ön kontrol sonrası süreli denemeyi başlat')
    parser.add_argument('--seconds', default=180, type=int, help='Deneme süresi, 30–600 saniye')
    parser.add_argument('--mbps', type=int, default=8, help='Akış başına üst sınır, 4–50 Mbit/sn')
    args = parser.parse_args()
    check(os.geteuid() == 0 and sys.flags.isolated, 'Ana sunucuda sudo /usr/bin/python3 -I kullan.')
    check(30 <= args.seconds <= 600 and 4 <= args.mbps <= 50, 'Süre veya hız aralık dışında.')
    os.environ['PATH'] = SAFE_PATH
    os.environ['LC_ALL'] = 'C'
    check(not Path('/etc/ocserv-node/node.json').exists(), 'Yalnız ana panel sunucusunda çalışır.')
    update_idle()
    hub = trusted_program(HELPER)
    traffic = trusted_program(TRAFFIC)

    def current():
        return select_target(hub, traffic, args.username)

    identity = current()
    device, _, mtu, index = identity[0][:4]
    ephemeral_tun(device, index)
    original_queue(device)
    print(f'Tek iPhone · WireGuard girişi · DTLS · MTU {mtu}. Ön kontrol geçti.', flush=True)
    if not args.trial:
        print('Ayar değiştirilmedi.')
        return
    trial(hub, current, identity, args.seconds, args.mbps)


def interrupted(*_):
    raise KeyboardInterrupt


if __name__ == '__main__':
    signal.signal(signal.SIGHUP, interrupted)
    signal.signal(signal.SIGTERM, interrupted)
    try:
        main()
    except KeyboardInterrupt:
        raise SystemExit('Deneme kesildi.')
    except Stop as exc:
        raise SystemExit(str(exc))
    except (OSError, RuntimeError, subprocess.SubprocessError, KeyError, ValueError,
            TypeError, AttributeError, IndexError, struct.error):
        raise SystemExit('Oturum, panel veya Linux sıra desteği doğrulanamadı. Genel ayarlar korunuyor.')
