"""Test the exact generated C decisions, independently of VM wall time."""

import runpy
import subprocess
from pathlib import Path

import pytest
from test_build73 import RECOVERY_PATCH, policy

SCRIPTS = Path(__file__).resolve().parents[1] / 'scripts'
PATCH = runpy.run_path(str(SCRIPTS / 'ios-relay-worker.py'))
BUILD = runpy.run_path(str(SCRIPTS / 'build-ios-relay.py'))


def test_recovery_base_is_pinned(tmp_path):
    BUILD['checked'](SCRIPTS / 'prepare-ocserv-161.sh', BUILD['PREPARE'])
    wrong = tmp_path / 'different.c'
    wrong.write_text('unknown variant')
    with pytest.raises(ValueError):
        PATCH['apply'](wrong)
    with pytest.raises(ValueError):
        BUILD['prepare'](wrong, tmp_path / 'new')
    assert wrong.read_text() == 'unknown variant'
    assert not (tmp_path / 'new').exists()
    link = tmp_path / 'link'
    link.symlink_to(wrong)
    with pytest.raises(ValueError):
        PATCH['apply'](link)


def generate():
    shell = (
        policy(RECOVERY_PATCH)
        + """
/* END */
ios_reset(tnow->tv_sec);
ios_reset(tnow->tv_sec);
ios_downlink(ws, tnow->tv_sec);
ios_reply(tnow->tv_sec, data.data[0]);
oclog(ws, LOG_DEBUG, "iOS DTLS downlink checks active");"""
    )
    code = PATCH['transform'](shell)
    assert 'ios_downlink(ws, tnow->tv_sec, tnow->tv_nsec);' in code
    assert 'ios_path.relay = ios_path.enabled && ios_relay_endpoints(ws);' in code
    return code.partition('/* END */')[0]


def test_scoped_retry_and_true_failure(tmp_path):
    source = (
        r"""
#include <arpa/inet.h>
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <string.h>
#include <time.h>
enum { UP_ACTIVE, UP_INACTIVE, UP_DISABLED, UP_HANDSHAKE, UP_WAIT_FD };
enum { AC_PKT_DATA, AC_PKT_DPD_OUT = 3, AC_PKT_DPD_RESP = 4, AC_PKT_KEEPALIVE = 7 };
struct dtls_st { int udp_state; };
typedef struct {
    struct dtls_st active;
    const char *our_ip_str, *orig_remote_ip_str;
} worker_st;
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
"""
        + generate()
        + r"""
static worker_st ws = {{UP_ACTIVE},"10.78.0.1","10.78.0.2"};

/* Virtual clock in ms. Production takes seconds and nanoseconds. */
#define ios_downlink(w,t) ios_downlink(w,(t)/1000,((t)%1000)*1000000L)
#define ios_reply(t,code) ios_reply((t)/1000,code)
#define ios_reset(t) ios_reset((t)/1000)

static void reset(bool relay) {
    ws.active.udp_state = UP_ACTIVE;
    ios_path.enabled = true;
    ios_path.relay = relay;
    sends = 0;
    result = 1;
    ios_reset(0);
}

int main(void) {
    assert(ios_relay_endpoints(&ws));
    ws.orig_remote_ip_str = "10.78.0.254";
    assert(ios_relay_endpoints(&ws));
    const char *outside[] = {"10.78.0.0", "10.78.0.1", "10.78.0.255", "10.78.1.2",
                             "192.0.2.2", "::1", "10.78.0.5x", ""};
    for (unsigned i=0; i < sizeof(outside)/sizeof(*outside); ++i) {
        ws.orig_remote_ip_str = outside[i];
        assert(!ios_relay_endpoints(&ws));
    }
    ws.orig_remote_ip_str = "10.78.0.2";
    ws.our_ip_str = "198.51.100.1";
    assert(!ios_relay_endpoints(&ws));
    reset(true);
    ios_path.enabled = false;
    ios_downlink(&ws, 30000);
    assert(!sends && ws.active.udp_state == UP_ACTIVE);
    ios_path.enabled = true;
    for (int state = UP_DISABLED; state <= UP_WAIT_FD; ++state) {
        ws.active.udp_state = state;
        ios_downlink(&ws, 30000);
        assert(!sends && ws.active.udp_state == state);
    }

    /* Direct path keeps the original three-second cadence. */
    reset(false);
    for (int n=0; n<=15; n++) {
        ios_downlink(&ws, n*1000);
        assert(sends == n/3);
        assert(ios_path.fallback == (n >= 7));
    }
    /* Replicate all phases of the original clock tick. No extra second
     * of interrupted data when UDP is completely blocked. */
    for (int phase=0; phase<1000; ++phase) {
        reset(true);
        ios_reset(phase);
        ios_downlink(&ws, 3000+phase);
        ios_downlink(&ws, 3999+phase);
        assert(sends == 1);
        ios_downlink(&ws, 4000+phase);
        assert(sends == 2);
        ios_downlink(&ws, 6999);
        assert(!ios_path.fallback);
        ios_downlink(&ws, 7000);
        assert(ios_path.fallback);
    }
    /* One lost first reply, plus a long delayed second. */
    const int delays[] = {140, 175, 781, 1412, 1960, 2440, 2999};
    for (unsigned k=0; k < sizeof(delays)/sizeof(*delays); ++k) {
        reset(true);
        for (int i=0; i<=7100; ++i) {
            if (i == 4000+delays[k]) ios_reply(i, AC_PKT_DPD_RESP);
            for (int burst=0; burst<8; ++burst) {
                ios_downlink(&ws, i);
                assert(!ios_path.fallback && ws.active.udp_state == UP_ACTIVE);
            }
            if (i<7000) assert(sends == (i>=3000)+(i>=4000)+(i>=6000));
        }
    }
    /* Loss of both probes must not delay the original t=6 send. */
    reset(true);
    ios_downlink(&ws, 3000);
    ios_downlink(&ws, 4000);
    ios_downlink(&ws, 6000);
    assert(sends == 3 && ios_path.sent == 6);
    ios_reply(6175, AC_PKT_DPD_RESP);
    ios_downlink(&ws, 7000);
    assert(!ios_path.fallback && sends == 3);
    reset(true);
    ios_downlink(&ws, 3000);
    ios_downlink(&ws, 5999);
    assert(sends == 1);
    ios_downlink(&ws, 6000);
    assert(sends == 2);
    /* Sustained real one-way outage: inbound data cannot fake a response. */
    reset(true);
    for (int i=0; i<=16000; ++i) {
        ios_reply(i, AC_PKT_DATA);
        ios_reply(i, AC_PKT_KEEPALIVE);
        ios_reply(i, AC_PKT_DPD_OUT);
        ios_downlink(&ws, i);
        assert((ws.active.udp_state == UP_INACTIVE) == (i>=7000));
        assert(sends <= 2 + i/3000);
    }
    assert(sends == 6);
    ios_reply(21000, AC_PKT_DPD_RESP);
    assert(ios_path.fallback);
    ios_downlink(&ws, 21000);
    ios_reply(21001, AC_PKT_DPD_RESP);
    assert(!ios_path.fallback && !ios_path.waiting);
    /* The worker sets UP_ACTIVE in the authenticated receive callback. */
    ws.active.udp_state = UP_ACTIVE;
    ios_downlink(&ws, 1221001);
    assert(ios_path.fallback && ws.active.udp_state == UP_INACTIVE);
    ios_reset(1221100);
    ios_reply(1221150, AC_PKT_DPD_RESP);
    assert(!ios_path.retried && !ios_path.waiting && ios_path.confirmed == 1221);
    reset(true);
    ios_downlink(&ws, 3000);
    ios_reply(3175, AC_PKT_DPD_RESP);
    ios_downlink(&ws, 4000);
    assert(sends == 1);
    ios_downlink(&ws, 6000);
    assert(sends == 2);
    ios_downlink(&ws, 7000);
    assert(sends == 3);
    ios_reset(8000);
    ios_downlink(&ws, 7999);
    assert(ios_path.fallback);
    reset(true);
    ios_downlink(&ws, 3000);
    result = -2;
    ios_downlink(&ws, 4000);
    assert(!ios_path.waiting && ws.active.udp_state == UP_INACTIVE);
    result = -1;
    ios_downlink(&ws, 7000);
    assert(ws.active.udp_state == UP_DISABLED);
}
"""
    )
    binary = tmp_path / 'ios_relay'
    subprocess.run(
        ['cc', '-std=c11', '-Wall', '-Werror', '-x', 'c', '-', '-o', binary],
        input=source,
        text=True,
        check=True,
    )
    subprocess.run([binary], check=True)
