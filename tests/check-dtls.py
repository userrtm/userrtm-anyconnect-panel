"""Probe UDP forwarding via a verified DTLS channel between two test endpoints."""
import os
import select
import subprocess
import sys
import time
from pathlib import Path


def send(cert_dir, bind, remote):
    cert = str(cert_dir / 'fullchain.pem')
    key = str(cert_dir / 'privkey.pem')
    server = ['openssl', 's_server', '-dtls1_2', '-quiet', '-accept', bind, '-cert', cert, '-key', key]
    client = ['openssl', 's_client', '-dtls1_2', '-quiet', '-connect', remote, '-CAfile', cert,
              '-verify_return_error', '-verify_hostname', 'relay.example.test', '-servername', 'relay.example.test']
    children = []

    def start(args):
        child = subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        children.append(child)
        return child

    def transfer(src, dst, size):
        data = os.urandom(size)
        src.stdin.write(data)
        src.stdin.flush()
        if not select.select([dst.stdout], [], [], 6)[0] or os.read(dst.stdout.fileno(), size) != data:
            raise RuntimeError(f'DTLS transfer failed for {size} bytes')

    try:
        listener = start(server)
        time.sleep(0.35)
        peer = start(client)
        for size in (32, 215, 1200, 64):
            transfer(peer, listener, size)
            transfer(listener, peer, size)
    finally:
        for child in children:
            child.terminate()
            try:
                child.wait(timeout=2)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait()


if __name__ == '__main__':
    for attempt in range(2):
        send(Path(sys.argv[1]), sys.argv[2], sys.argv[3])
    print('DTLS 1.2 handshake and reconnect, verified certificate and bidirectional payloads passed.')
