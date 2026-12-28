"""Use the exact new handler with a synthetic libev and a virtual timer."""
import ast
from pathlib import Path
import subprocess
import sys


BUILD = (Path(__file__).resolve().parents[1] / 'scripts/prepare-ocserv-161.sh').read_text()
PATCH = BUILD.split("<<'RETRY76'\n", 1)[1].split('\nRETRY76\n', 1)[0]


def test_dtls_patch_refuses_modified_source(tmp_path):
    src = tmp_path / 'src'
    src.mkdir()
    path = src / 'worker-vpn.c'
    path.write_text('unknown')
    p = subprocess.run([sys.executable, '-I', '-c', PATCH], cwd=tmp_path, capture_output=True)
    assert p.returncode and b'DTLS' in p.stderr and path.read_text() == 'unknown'


def test_only_new_udp_session_armed_and_no_stale_access(tmp_path):
    handler, = [ast.literal_eval(node.value) for node in ast.parse(PATCH).body
                if isinstance(node, ast.Assign) and getattr(node.targets[0], 'id', None) == 'handler']
    code = r'''
#include <assert.h>
#include <time.h>
typedef struct { double delay; int armed; } ev_timer;
struct dtls_st { int udp_state; unsigned *dtls_session; };
struct worker_st { struct dtls_st *current, *next; };
#define UP_HANDSHAKE 2
#define EV_P_ struct worker_st *loop,
#define DTLS_INACTIVE(ws) ((ws)->next)
#define ev_userdata(loop) (loop)
#define oclog(...) ((void)0)
#define gettime(ts) ((void)0)
#define ev_timer_stop(loop, t) ((t)->armed = 0)
#define ev_timer_set(t, ms, repeat) ((t)->delay = (ms))
#define ev_timer_start(loop, t) ((t)->armed = 1)
static unsigned callbacks;
static ev_timer dtls_retry_watcher;
static unsigned gnutls_dtls_get_timeout(unsigned *ms) { return *ms; }
static void dtls_mainloop(struct worker_st *ws, struct dtls_st *d, struct timespec *now)
{
    assert(d == ws->next && d->udp_state == UP_HANDSHAKE && d->dtls_session);
    ++callbacks;
}
''' + handler + r'''
int main(void)
{
    unsigned ms = 400;
    struct dtls_st live = {UP_HANDSHAKE, &ms}, next = {UP_HANDSHAKE, &ms};
    struct worker_st ws = {&live, &next};
    dtls_schedule_retry(&ws, &live);
    assert(!dtls_retry_watcher.armed);
    dtls_schedule_retry(&ws, &next);
    assert(dtls_retry_watcher.armed && dtls_retry_watcher.delay == .4);
    dtls_retry_cb(&ws, &dtls_retry_watcher, 0);
    assert(callbacks == 1);
    ms = 0;
    dtls_schedule_retry(&ws, &next);
    assert(dtls_retry_watcher.delay == .05);
    ms = 27000;
    dtls_schedule_retry(&ws, &next);
    assert(dtls_retry_watcher.delay == 2.);
    next.dtls_session = 0;
    dtls_retry_cb(&ws, &dtls_retry_watcher, 0);
    next.dtls_session = &ms;
    next.udp_state = 3;
    dtls_retry_cb(&ws, &dtls_retry_watcher, 0);
    dtls_schedule_retry(&ws, &next);
    assert(!dtls_retry_watcher.armed && callbacks == 1);
    return 0;
}
'''
    binary = tmp_path / 'timer'
    subprocess.run(['cc', '-std=c11', '-Werror', '-x', 'c', '-', '-o', str(binary)],
                   input=code, text=True, check=True)
    subprocess.run([str(binary)], check=True)
