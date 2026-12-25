"""Measure echo gaps when a lab client's UDP path is temporarily unavailable."""
import re
import subprocess as sp
import sys
import tempfile
import time

# Only run in the disposable test client's network namespace.
def run(*args):
    return sp.check_output(args, text=True, timeout=4)

assert run('ip', 'netns', 'identify').strip() == 'userrtm-test-client'
assert 'dev soaktun' in run('ip', 'route', 'get', '198.18.1.1')
assert 'dev lab-out' in run('ip', 'route', 'get', '192.0.2.2')
label = sys.argv[1]
assert label in ('apple-ios', 'android')
endpoint = '192.0.2.2'
rules = [
    ('INPUT', '-i', 'lab-out', '-s', endpoint, '-p', 'udp', '--sport', '443', '-j', 'DROP'),
    ('OUTPUT', '-o', 'lab-out', '-d', endpoint, '-p', 'udp', '--dport', '443', '-j', 'DROP'),
]
# Continuously probe inside the VPN. The outer TLS transport remains available.
applied = []
with tempfile.TemporaryFile(mode='w+') as replies, sp.Popen(
        ['ping', '-n', '-D', '-i', '0.25', '-W', '1', '-s', '512',
         '-c', '180', '198.18.1.1'], stdout=replies, text=True) as proc:
    try:
        time.sleep(2)
        for rule in rules:
            run('iptables', '-I', *rule)
            applied.append(rule)
        start = time.time()
        time.sleep(30)
        counts = []
        for rule in rules:
            output = run('iptables', '-nvxL', rule[0], '--line-numbers')
            first = next(line.split() for line in output.splitlines() if line.split()[:1] == ['1'])
            assert first[3] == 'DROP' and endpoint in ' '.join(first), first
            counts.append(int(first[1]))
    finally:
        for rule in reversed(applied):
            run('iptables', '-D', *rule)
    end = time.time()
    proc.wait(timeout=22)
    replies.seek(0)
    data = replies.read()

times = [float(t) for t in re.findall(r'^\[(\d+\.\d+)\] \d+ bytes from 198\.18\.1\.1:', data, re.M)]
pre = [t for t in times if t < start]
during = [t for t in times if start + .5 < t < end - .5]
post = [t for t in times if t >= end]
print('LAB UDP-pause', label, 'dropped_udp_in_out=', counts, 'before=', len(pre),
      'while_blocked=', len(during), 'after=', len(post),
      'max_echo_gap_s=', round(max((b-a for a,b in zip(times,times[1:])), default=0), 2),
      'first_echo_after_restore_s=', round(post[0]-end, 2) if post else 'missing', flush=True)
assert len(pre) >= 4 and sum(counts) > 0 and len(post) >= 4, 'UDP outage recovery check failed'
