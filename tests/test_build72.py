"""Exercise the actual iOS worker policy without a system VPN or network."""
import ast
from pathlib import Path
import subprocess
import sys

import pytest

from test_build67 import AUTH, BUILD, NEW, PARSER, VERIFY

PATCH = BUILD.split("<<'DOWNLINK72'\n", 1)[1].split('\nDOWNLINK72\n', 1)[0]
MOBILE = b'mobile CSTP grace and DTLS fallback active'
RECOVERY = b'iOS DTLS downlink checks active'


def test_isolated_recovery_build(tmp_path):
    parser = ['bash', '-c', PARSER + 'printf "%s" "$prefix"', 'build', '--mobile-recovery']
    assert subprocess.check_output(parser + ['--verify'], text=True) == '/opt/userrtm-ocserv/1.6.1-mobile-recovery'
    for mode in ('--oneconnect', '--sleep', '--mobile', '--mobile-recovery'):
        assert subprocess.run(parser + [mode], capture_output=True).returncode == 2
    src = tmp_path / 'src'
    src.mkdir()
    worker = src / 'worker-vpn.c'
    worker.write_bytes(b'unknown')
    res = subprocess.run([sys.executable, '-I', '-c', PATCH], cwd=tmp_path, capture_output=True)
    assert res.returncode and b'mobil oturum' in res.stderr
    assert worker.read_bytes() == b'unknown'


@pytest.mark.parametrize('missing', [AUTH, NEW, MOBILE, RECOVERY, None])
def test_verified_worker(tmp_path, missing):
    sbin = tmp_path/'sbin'
    sbin.mkdir()
    (sbin/'ocserv-worker').write_bytes(b'\0'.join(
        word for word in (AUTH, NEW, MOBILE, RECOVERY) if word != missing))
    server = sbin/'ocserv'
    server.write_text('#!/bin/sh\necho "OpenConnect VPN Server 1.6.1"\n')
    server.chmod(0o700)
    cmd = PARSER + '\nbundle() { :; }\n' + VERIFY + '\nverify "$PWD"'
    proc = subprocess.run(['bash', '-c', cmd, 'test', '--mobile-recovery', '--verify'],
                          cwd=tmp_path, capture_output=True)
    assert (proc.returncode == 0) == (missing is None), proc.stderr


def test_downlink_state_machine(tmp_path):
    policy, = [ast.literal_eval(node.value) for node in ast.parse(PATCH).body
               if isinstance(node, ast.Assign) and getattr(node.targets[0], 'id', '') == 'policy']
    program = r'''
#include <assert.h>
#include <stdbool.h>
#include <stddef.h>
#include <time.h>
enum { UP_ACTIVE, UP_INACTIVE, UP_DISABLED, UP_HANDSHAKE, UP_WAIT_FD };
enum { AC_PKT_DATA, AC_PKT_DPD_OUT = 3, AC_PKT_DPD_RESP = 4, AC_PKT_KEEPALIVE = 7 };
struct dtls_st { int udp_state; };
typedef struct { struct dtls_st active; } worker_st;
#define DTLS_ACTIVE(ws) (&(ws)->active)
static int sends, result = 1;
static int dtls_send(struct dtls_st *dtls, const void *buf, size_t size) {
    assert(size == 1 && *(const unsigned char *)buf == AC_PKT_DPD_OUT);
    ++sends;
    return result;
}
static int dtls_fail(worker_st *ws, struct dtls_st *dtls, const char *op, int err) {
    if (err != -1) return 0;
    dtls->udp_state = UP_DISABLED;
    return 1;
}
''' + policy + r'''
int main(void) {
    worker_st ws = {{UP_ACTIVE}};
    ios_reset(0);
    ios_downlink(&ws, 1000);
    assert(!sends && ws.active.udp_state == UP_ACTIVE);
    ios_path.enabled = true;
    for (int state = UP_DISABLED; state <= UP_WAIT_FD; state++) {
        ws.active.udp_state = state;
        ios_downlink(&ws, 1000);
        assert(!sends && ws.active.udp_state == state);
    }
    ws.active.udp_state = UP_ACTIVE;
    /* Receiving any amount of upstream traffic cannot prolong a broken path. */
    for (int second = 0; second < 16; ++second) {
        for (int i = 0; i < 1000; ++i) {
            ios_reply(second, AC_PKT_DATA);
            ios_reply(second, AC_PKT_KEEPALIVE);
            ios_reply(second, AC_PKT_DPD_OUT);
            ios_downlink(&ws, second);
            assert((ws.active.udp_state == UP_INACTIVE) == (second >= 7));
        }
    }
    assert(sends == 5 && ios_path.fallback);
    ios_reply(20, AC_PKT_DPD_RESP);
    assert(ios_path.fallback);
    ios_downlink(&ws, 21);
    ios_reply(22, AC_PKT_DPD_RESP);
    assert(!ios_path.waiting && !ios_path.fallback);
    ios_reply(23, AC_PKT_DPD_RESP);
    assert(ios_path.confirmed == 22);
    ws.active.udp_state = UP_ACTIVE;
    for (int second = 22; second <= 1222; ++second) {
        ios_downlink(&ws, second);
        assert(ws.active.udp_state == UP_ACTIVE);
        if (ios_path.waiting) ios_reply(second, AC_PKT_DPD_RESP);
    }
    /* First notification after 20 minutes idle must not go into stale UDP. */
    int before = sends;
    ios_downlink(&ws, 2422);
    assert(sends == before+1 && ios_path.fallback && ws.active.udp_state == UP_INACTIVE);
    ios_reset(2423);
    assert(!ios_path.fallback && !ios_path.waiting);
    ios_reply(2424, AC_PKT_DPD_RESP);
    assert(ios_path.confirmed == 2423);
    ws.active.udp_state = UP_ACTIVE;
    result = -2;
    ios_downlink(&ws, 2426);
    assert(ws.active.udp_state == UP_INACTIVE && !ios_path.waiting);
    result = -1;
    ios_downlink(&ws, 2429);
    assert(ws.active.udp_state == UP_DISABLED);
}
'''
    executable = tmp_path/'downlink'
    subprocess.run(['cc', '-std=c11', '-Wall', '-Werror', '-x', 'c', '-', '-o', executable],
                   input=program, text=True, check=True)
    subprocess.run([executable], check=True)
