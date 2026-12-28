"""Authenticated reply formats, size fallback, network change and selective lab checks."""
import ast
import subprocess

import pytest

from test_build73 import PATCH, RECOVERY_PATCH, policy
import video77 as lab


def test_adaptive_short_replies_and_handoff(tmp_path):
    rebind, = [ast.literal_eval(node.value) for node in ast.parse(PATCH).body
               if isinstance(node, ast.Assign) and getattr(node.targets[0], 'id', '') == 'rebind']
    first = next(node for node in ast.parse(PATCH).body if isinstance(node, ast.Expr)
                 and isinstance(node.value, ast.Call) and node.value.func.id == 'replace')
    scope = {'code': policy(RECOVERY_PATCH), 'policy': policy(PATCH)}
    exec(PATCH[PATCH.index('def replace('):PATCH.index('policy = ')], scope)
    exec(ast.get_source_segment(PATCH, first), scope)
    program = r'''
#include <stdbool.h>
#include <stdint.h>
#include <assert.h>
#include <string.h>
#include <time.h>
enum { UP_ACTIVE, UP_INACTIVE, UP_DISABLED, UP_HANDSHAKE, UP_WAIT_FD, UP_SETUP };
enum { AC_PKT_DATA, AC_PKT_DPD_OUT = 3, AC_PKT_DPD_RESP = 4, GNUTLS_E_LARGE_PACKET = -7 };
struct dtls_st { int udp_state; };
typedef struct { struct dtls_st active; unsigned link_mtu; } worker_st;
#define DTLS_ACTIVE(ws) (&(ws)->active)
#define DATA_MTU(ws,link_mtu) ((link_mtu) - 66)
static int sizes[3], count;
static int dtls_send(struct dtls_st *dtls, const void *buf, size_t size) {
    assert(count < 3 && *(const uint8_t *)buf == AC_PKT_DPD_OUT);
    sizes[count++] = size;
    return (int)size;
}
static int dtls_fail(worker_st *ws, struct dtls_st *dtls, const char *op, int err) {
    assert(false);
    return 0;
}
''' + scope['code'] + rebind + r'''
static worker_st ws = {{UP_ACTIVE},1320};

/* Simulate the type-only replies sent by a real OpenConnect peer. */
static bool tick(int now, int limit, int cap)
{
    count = 0;
    ios_downlink(&ws, now);
    bool diverted = ios_large_tls(&ws, now, 1254);
    int sent = 0;
    for (int i = 0; i < count; ++i) {
        if (sizes[i] > 1 && (sizes[i] > limit + 1 || ++sent > cap))
            continue;
        const uint8_t reply = AC_PKT_DPD_RESP;
        ios_size_reply(now, &reply, 1);
        ios_reply(now, reply);
        ws.active.udp_state = ios_path.fallback ? UP_INACTIVE : UP_ACTIVE;
    }
    return diverted;
}

int main(void)
{
    ios_path.enabled = true;
    ios_reset(0);
    /* A type-only peer on a size-constrained path. */
    assert(!tick(0, 1230, 2));
    assert(count == 2 && sizes[0] == 1201 && sizes[1] == 1255);
    assert(!tick(2, 1230, 2));
    assert(count == 2 && sizes[0] == 1201 && sizes[1] == 1201);
    assert(!tick(3, 1230, 2));
    assert(count == 1 && sizes[0] == 1 && ios_sizes.short_replies == 2);
    assert(!tick(4, 1230, 2));
    assert(count == 2 && sizes[0] == 1255 && sizes[1] == 1201);
    assert(tick(6, 1230, 2));
    assert(ios_sizes.limited && ios_sizes.short_replies == 1);
    /* Two independent successful intermediate rounds unlock the midpoint. */
    assert(tick(8, 1230, 2) && ios_sizes.target == 1227);
    assert(tick(10, 1230, 2) && ios_sizes.mid_passes == 1);
    assert(ios_divert(1227));
    assert(tick(12, 1230, 2));
    assert(tick(14, 1230, 2) && !ios_divert(1227) && ios_divert(1228));
    assert(tick(16, 1200, 2));
    assert(tick(18, 1254, 2) && ios_divert(1227));
    assert(tick(20, 1254, 2));
    assert(!tick(22, 1254, 2));
    assert(!ios_divert(1254) && ws.active.udp_state == UP_ACTIVE && ws.link_mtu == 1320);

    /* A single loss, no padded replies, or one reply per pair in both
     * the mixed and control rounds is never a size-specific failure. */
    for (int cap = 0; cap <= 2; ++cap) {
        ios_reset(30);
        for (int now = 30; now < 90; ++now) {
            assert(!tick(now, now == 30 ? 1200 : 1254, cap));
            assert(!ios_path.fallback && !ios_sizes.limited);
        }
    }

    /* A fresh candidate never disables a working path. Reset stale proof
     * only on authenticated UDP socket replacement, then probe on demand. */
    ios_reset(100);
    for (int now = 100; now <= 106; ++now)
        tick(now, 1200, 2);
    assert(ios_sizes.limited);
    struct dtls_st candidate = {UP_SETUP};
    ios_rebind(&candidate);
    assert(candidate.udp_state == UP_SETUP && ios_sizes.limited);
    ios_rebind(&ws.active);
    assert(!ios_sizes.limited && !ios_sizes.pending && ios_path.fallback);
    assert(!ios_path.waiting && ws.active.udp_state == UP_INACTIVE);
    ios_reply(107, AC_PKT_DPD_RESP);
    assert(ios_path.fallback);
    count = 0;
    ios_downlink(&ws,107);
    assert(count == 1 && sizes[0] == 1 && ios_path.waiting);
    ios_reply(107, AC_PKT_DATA);
    assert(ios_path.fallback);
    ios_reply(107, AC_PKT_DPD_RESP);
    assert(!ios_path.fallback);
    ws.active.udp_state = UP_ACTIVE;
    assert(!tick(108, 1254, 2));
    ios_path.enabled = false;
    ios_rebind(&ws.active);
    assert(ws.active.udp_state == UP_ACTIVE && !ios_path.fallback);
}
'''
    test = tmp_path / 'video'
    subprocess.run(['cc', '-std=c11', '-Wall', '-Werror', '-x', 'c', '-', '-o', test],
                   input=program, text=True, check=True)
    subprocess.run([test], check=True)


@pytest.mark.parametrize('masked', [True, False])
def test_video_requires_both_sizes_and_correct_transport(masked):
    seqs = set(range(lab.SAMPLES))
    received = {str(size): sorted(seqs) for size in (lab.SMALL, lab.LARGE)}
    size = lab.SAMPLES * lab.LARGE
    counts = {'small': {'packets': lab.SAMPLES}, 'reconnect': {'packets': 0},
              'large': {'bytes': 0 if masked else size}, 'lost': {'packets': int(masked)},
              'tcp_data': {'bytes': size if masked else 0}}
    lab.check_window(masked, seqs, received, counts)
    for k in received:
        with pytest.raises(AssertionError):
            lab.check_window(masked, seqs, {**received, k: received[k][1:]}, counts)
    for key in ('small', 'reconnect', 'large', 'lost', 'tcp_data' if masked else 'large'):
        field, value = next(iter(counts[key].items()))
        with pytest.raises(AssertionError):
            lab.check_window(masked, seqs, received, {**counts, key: {field: value - 1 if value else 1}})


def test_selective_loss_and_rebinding_only_in_private_lab(monkeypatch):
    monkeypatch.setenv('LAB_ADAPTIVE', '1')
    monkeypatch.setattr(lab.subprocess, 'check_output', lambda cmd, **kw: 'outside')
    with pytest.raises(RuntimeError, match='adaptive lab'):
        lab.exercise('five-87', {i: {} for i in range(1, 6)})
    assert 'iifname "mobile" udp sport 443 ip length > 1284 jump loss' in lab.FILTER
    assert 'udp sport set MAPPED' in lab.REBIND and 'udp dport set ORIGINAL' in lab.REBIND
