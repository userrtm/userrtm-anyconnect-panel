"""Compile the same per-worker logic used by the opt-in iOS build."""
import ast
import subprocess
import sys

import pytest

from test_build67 import AUTH, BUILD, NEW, PARSER, VERIFY
from test_build72 import MOBILE, PATCH as RECOVERY_PATCH, RECOVERY

PATCH = BUILD.split("<<'ADAPTIVE73'\n", 1)[1].split('\nADAPTIVE73\n', 1)[0]
ADAPTIVE = b'iOS adaptive DTLS size checks active'
VIDEO = b'iOS adaptive video checks v77'


def test_adaptive_isolated(tmp_path):
    parser = ['bash', '-c', PARSER + 'printf "%s" "$prefix"', 'build', '--mobile-adaptive']
    assert subprocess.check_output(parser + ['--verify'], text=True) == '/opt/userrtm-ocserv/1.6.1-mobile-adaptive'
    for mode in ('--oneconnect', '--sleep', '--mobile', '--mobile-recovery', '--mobile-adaptive'):
        assert subprocess.run(parser + [mode], capture_output=True).returncode == 2
    src = tmp_path / 'src'
    src.mkdir()
    worker = src / 'worker-vpn.c'
    worker.write_bytes(b'unknown')
    res = subprocess.run([sys.executable, '-I', '-c', PATCH], cwd=tmp_path, capture_output=True)
    assert res.returncode and b'kurtarma' in res.stderr
    assert worker.read_bytes() == b'unknown'


@pytest.mark.parametrize('missing', [AUTH, NEW, MOBILE, RECOVERY, ADAPTIVE, VIDEO, None])
def test_adaptive_markers(tmp_path, missing):
    sbin = tmp_path / 'sbin'
    sbin.mkdir()
    (sbin/'ocserv-worker').write_bytes(b'\0'.join(
        word for word in (AUTH, NEW, MOBILE, RECOVERY, ADAPTIVE, VIDEO) if word != missing))
    server = sbin/'ocserv'
    server.write_text('#!/bin/sh\necho "OpenConnect VPN Server 1.6.1"\n')
    server.chmod(0o700)
    cmd = PARSER + '\nbundle() { :; }\n' + VERIFY + '\nverify "$PWD"'
    proc = subprocess.run(['bash', '-c', cmd, 'test', '--mobile-adaptive', '--verify'],
                          cwd=tmp_path, capture_output=True)
    assert (proc.returncode == 0) == (missing is None), proc.stderr


def policy(patch):
    part, = [ast.literal_eval(node.value) for node in ast.parse(patch).body
             if isinstance(node, ast.Assign) and getattr(node.targets[0], 'id', '') == 'policy']
    return part


def test_adaptive_worker_state_machine(tmp_path):
    # Exercise production insertions on the complete, unchanged recovery policy.
    code = policy(RECOVERY_PATCH)
    replace = next(node for node in ast.parse(PATCH).body if isinstance(node, ast.Expr)
                   and isinstance(node.value, ast.Call) and node.value.func.id == 'replace')
    scope = {'code': code, 'policy': policy(PATCH)}
    exec(PATCH[PATCH.index('def replace('):PATCH.index('policy = ')], scope)
    exec(ast.get_source_segment(PATCH, replace), scope)
    program = r'''
#include <stdbool.h>
#include <stdint.h>
#include <assert.h>
#include <string.h>
#include <time.h>
enum { UP_ACTIVE, UP_INACTIVE, UP_DISABLED, UP_HANDSHAKE, UP_WAIT_FD };
enum { AC_PKT_DATA, AC_PKT_DPD_OUT = 3, AC_PKT_DPD_RESP = 4,
       GNUTLS_E_LARGE_PACKET = -7 };
struct dtls_st { int udp_state; };
typedef struct { struct dtls_st active; unsigned link_mtu; } worker_st;
#define DTLS_ACTIVE(ws) (&(ws)->active)
#define DATA_MTU(ws,link_mtu) ((link_mtu) - 66)
static int probes, small_dpd, fail;
static uint8_t replies[2][1501];
static int dtls_send(struct dtls_st *dtls, const void *buf, size_t size) {
    const uint8_t *p = buf;
    assert(p[0] == AC_PKT_DPD_OUT);
    if (size == 1) { small_dpd++; return 1; }
    assert(size >= 1201 && size <= 1501);
    for (size_t i = 6; i < size; i++) assert(!p[i]);
    probes++;
    unsigned n = size != 1201;
    memcpy(replies[n], buf, size);
    replies[n][0] = AC_PKT_DPD_RESP;
    return fail && n ? fail : (int)size;
}
static int dtls_fail(worker_st *ws, struct dtls_st *dtls, const char *op, int err) {
    if (err != -1) return 0;
    dtls->udp_state = UP_DISABLED;
    return 1;
}
''' + scope['code'] + r'''
int main(void) {
    worker_st ws = {{UP_ACTIVE},1320};
    ios_reset(0);
    assert(!ios_large_tls(&ws, 1, 1254) && !probes);
    ios_path.enabled = true;
    for (int i = UP_INACTIVE; i <= UP_WAIT_FD; i++) {
        ws.active.udp_state = i;
        assert(!ios_large_tls(&ws, 2, 1254));
    }
    ws.active.udp_state = UP_ACTIVE;
    assert(!ios_large_tls(&ws, 2, 1200) && !probes);
    assert(!ios_large_tls(&ws, 2, 1254) && probes == 2);
    /* Late, truncated and damaged echoes, or data, are not evidence. */
    ios_size_reply(6, replies[0], 1201);
    ios_size_reply(2, replies[1], 1201);
    replies[0][42] = 1;
    ios_size_reply(2, replies[0], 1201);
    replies[0][42] = 0;
    replies[0][0] = AC_PKT_DATA;
    ios_size_reply(2, replies[0], 1201);
    replies[0][0] = AC_PKT_DPD_RESP;
    assert(!ios_sizes.base_ok);
    uint8_t stale[1255];
    memcpy(stale, replies[1], sizeof(stale));
    ios_size_reply(3, replies[0], 1201);
    ios_size_reply(3, replies[0], 1201);
    for (int i = 0; i < 5000; ++i) assert(!ios_large_tls(&ws, 4, 1254));
    assert(probes == 2);
    assert(!ios_large_tls(&ws, 5, 1254) && probes == 4);
    ios_size_reply(6, stale, 1255);
    assert(!ios_sizes.full_ok);
    ios_size_reply(6, replies[0], 1201);
    assert(ios_large_tls(&ws, 8, 1254) && probes == 6);
    assert(!ios_large_tls(&ws, 9, 1200));
    assert(ws.active.udp_state == UP_ACTIVE && ws.link_mtu == 1320);
    ios_size_reply(9, replies[1], 1255);
    assert(ios_large_tls(&ws, 11, 1201));
    ios_size_reply(12, replies[1], 1255);
    assert(!ios_large_tls(&ws, 14, 1254) && !ios_sizes.limited);
    assert(probes == 8);
    /* Healthy and unsupported peers should not trigger continual checks. */
    for (int i = 15; i < 23; ++i)
        assert(!ios_large_tls(&ws, i, 1254) && probes == 8);
    assert(!ios_large_tls(&ws, 23, 1254) && probes == 10);
    assert(!ios_large_tls(&ws, 26, 1254) && probes == 10);
    assert(!ios_large_tls(&ws, 35, 1254) && probes == 12);
    ios_size_reply(36, replies[0], 1201);
    assert(!ios_large_tls(&ws, 38, 1254));
    ios_size_reply(39, replies[0], 1201);
    assert(ios_large_tls(&ws, 41, 1254));
    /* Rehandshake clears state, never reuses a tag. */
    memcpy(stale, replies[1], sizeof(stale));
    ios_reset(42);
    assert(!ios_large_tls(&ws, 42, 1254));
    ios_size_reply(42, stale, 1255);
    assert(!ios_sizes.full_ok);
    ios_size_reply(43, replies[0], 1201);
    assert(!ios_large_tls(&ws, 45, 1254));
    ios_size_reply(46, replies[0], 1201);
    ws.link_mtu = 1360;
    assert(!ios_large_tls(&ws, 48, 1294));
    assert(ios_sizes.full == 1294 && !ios_sizes.misses);
    ws.link_mtu = 1700;
    assert(!ios_large_tls(&ws, 49, 1634) && !ios_sizes.pending);
    ws.link_mtu = 1320;
    fail = GNUTLS_E_LARGE_PACKET;
    assert(!ios_large_tls(&ws, 50, 1254));
    assert(ws.active.udp_state == UP_ACTIVE && !ios_sizes.pending);
    fail = -1;
    assert(!ios_large_tls(&ws, 63, 1254));
    assert(ws.active.udp_state == UP_DISABLED && !ios_sizes.pending);
    /* Preserve sleep recovery without extra probes when DTLS has failed. */
    ws.active.udp_state = UP_ACTIVE;
    fail = 0;
    ios_reset(70);
    int previous = probes;
    ios_downlink(&ws, 1270);
    assert(ios_path.fallback && small_dpd == 1);
    assert(!ios_large_tls(&ws, 1270, 1254) && probes == previous);
    ios_reply(1271, AC_PKT_DPD_RESP);
    assert(!ios_path.fallback);
}
'''
    test = tmp_path / 'policy'
    subprocess.run(['cc', '-std=c11', '-Wall', '-Werror', '-x', 'c', '-', '-o', test],
                   input=program, text=True, check=True)
    subprocess.run([test], check=True)
