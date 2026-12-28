"""Apply a bounded probe retry to the pinned 1.6.1 mobile-recovery SOURCE.

Build time only. This file does not run or update any service.
"""

import hashlib
from pathlib import Path

BASE = '9b454e1dbd5795add8ab69ea2c898646a2143db8a77ab25a239d81f8a6062684'
RESULT = 'e36af5074d2370df756ed9581ba53a80b421ebc38818c8a8668d95eab7a0bb69'

# Use the original worker's timestamps. Preserve its whole-second behaviour
# on direct connections. A TCP socket's two addresses are used only to
# select timing, never to authenticate a peer or authorize an account.
TIMING = r"""static bool ios_relay_endpoints(const worker_st *ws)
{
	struct in_addr addr;
	if (strcmp(ws->our_ip_str, "10.78.0.1") != 0 ||
	    inet_pton(AF_INET, ws->orig_remote_ip_str, &addr) != 1)
		return false;
	uint32_t peer = ntohl(addr.s_addr);
	return peer >= 0x0a4e0002U && peer <= 0x0a4e00feU;
}

static void ios_reset(time_t now)
{
	ios_path.retried = false;
	ios_path.sent_nsec = 0;"""

RETRY = r"""/* A missed first response otherwise leaves only one second for
	 * the second one (normal sends at 3 and 6, failover at 7). Add
	 * one early retry while downstream data is pending. A second
	 * loss must not postpone the regularly scheduled send at 6.
	 * Keep the original seconds-based deadline and normal cadence.
	 * A retry must wait at least one full second, including across
	 * a clock tick. An upload alone cannot prove the downlink. */
	if (now >= ios_path.sent && now - ios_path.sent < 3) {
		if (!ios_path.relay || ios_path.retried || !ios_path.waiting ||
		    ios_path.fallback || dtls->udp_state != UP_ACTIVE ||
		    now == ios_path.sent ||
		    (now - ios_path.sent == 2 && nsec >= 250000000L) ||
		    (now - ios_path.sent == 1 && nsec < ios_path.sent_nsec))
			return;
		ios_path.retried = true;
	} else {
		ios_path.sent_nsec = nsec;
		ios_path.sent = now;
	}"""


def transform(code):
    def edit(old, new, count=1):
        nonlocal code
        if code.count(old) != count:
            raise ValueError('Unexpected recovery source')
        code = code.replace(old, new)

    edit(
        'bool enabled, waiting, fallback;',
        'bool enabled, waiting, fallback, relay, retried;\n\tlong sent_nsec;',
    )
    edit('static void ios_reset(time_t now)\n{', TIMING)
    edit(
        'static void ios_downlink(worker_st *ws, time_t now)',
        'static void ios_downlink(worker_st *ws, time_t now, long nsec)',
    )
    edit('ios_path.confirmed = now;', 'ios_path.confirmed = now;\n\t\tios_path.retried = false;')
    edit(
        'if (now >= ios_path.sent && now - ios_path.sent < 3)\n\t\treturn;\n\n\tios_path.sent = now;', RETRY
    )
    edit('ios_downlink(ws, tnow->tv_sec);', 'ios_downlink(ws, tnow->tv_sec, tnow->tv_nsec);')
    marker = 'oclog(ws, LOG_DEBUG, "iOS DTLS downlink checks active");'
    edit(
        marker,
        marker
        + """
	ios_path.relay = ios_path.enabled && ios_relay_endpoints(ws);
	if (ios_path.relay)
		oclog(ws, LOG_DEBUG, "iOS relay bounded DPD retry active");""",
    )
    return code


def apply(source):
    if source.is_symlink() or not source.is_file():
        raise ValueError('Expected a regular worker source')
    data = source.read_bytes()
    if hashlib.sha256(data).hexdigest() != BASE:
        raise ValueError('Expected the verified mobile-recovery source after RETRY76')
    changed = transform(data.decode()).encode()
    if hashlib.sha256(changed).hexdigest() != RESULT:
        raise ValueError('Unexpected relay source output')
    source.write_bytes(changed)


if __name__ == '__main__':
    apply(Path('src/worker-vpn.c'))
