"""Generate a runner-only build of the idle-return candidate, never a deployment.
Keep the verified archive and existing source checks. Apply the experiment ONLY
after they have completed in the disposable builder, before compilation.
"""
from pathlib import Path
import os,sys,subprocess

edit = r"""
python3 -I - <<'GAPCHECK'
from pathlib import Path
import hashlib
p = Path('src/worker-vpn.c')
b = p.read_bytes()
if hashlib.sha256(b).hexdigest() not in (
        '75ef2ed76a410aab18cb8b22d01bee4f7f67e1fe73efe1c15c6cd9569ceed5b2',
        '57369fd950bf37f8894e471f66d65e3df2bbb60f5426b526e097b729a9e369d1'):
    raise SystemExit('Not a tested baseline')
s = b.decode()
def change(old, new):
    global s
    if s.count(old)!=1:
        raise SystemExit('Unexpected source shape')
    s=s.replace(old,new)

change('time_t confirmed, sent;', 'time_t confirmed, sent, recent_data;')
change('static void ios_reset(time_t now)',
       'static void ios_unpause(void);\n\nstatic void ios_reset(time_t now)')
change('ios_path.confirmed = ios_path.sent = now;',
       'ios_path.confirmed = ios_path.sent = now;\n\tios_path.recent_data = 0;\n\tios_unpause();')
change('ios_path.confirmed = now;',
       'ios_path.confirmed = now;\n\t\tios_unpause();')
a='if (ios_path.enabled && dtls == DTLS_ACTIVE(ws)) {'
change(a, a+'''
                if (data.size > 1 && data.data[0] == AC_PKT_DATA)
                    ios_path.recent_data = tnow->tv_sec;''')
a='static void tun_watcher_cb(EV_P_ ev_io *w, int revents)\n{'
change(a, '''/* Lab only. Use existing DPD and fallback policy. Keep data in the
 * TUN briefly while a single fresh probe traverses a recently idle path.
 * Never block the event loop, stop the receive watchers, change confirmation
 * timestamps or extend the deadline on more inbound traffic. */
static ev_io *ios_paused_reader;
static ev_timer ios_resume_timer;

static void ios_unpause(void)
{
    ev_io *reader = ios_paused_reader;
    if (reader == NULL)
        return;
    ios_paused_reader = NULL;
    ev_timer_stop(worker_loop, &ios_resume_timer);
    ev_io_start(worker_loop, reader);
}

static void ios_timeout_cb(EV_P_ ev_timer *timer, int events)
{
    (void)timer;
    (void)events;
    ios_unpause();
}

static bool ios_wait_for_return(worker_st *ws, ev_io *reader, time_t now)
{
    if (!ios_path.enabled || ios_path.fallback || ios_path.waiting ||
        ios_paused_reader != NULL || !ev_is_active(reader) ||
        DTLS_ACTIVE(ws)->udp_state != UP_ACTIVE ||
        now < ios_path.confirmed || now - ios_path.confirmed < 7 ||
        ios_path.confirmed < ios_path.sent ||
        now < ios_path.recent_data || now - ios_path.recent_data > 1)
        return false;
    /* This marks the path inactive BEFORE waiting. Expiry preserves TCP.
     * Only the original authenticated DTLS reply or handshake restores UDP. */
    ios_downlink(ws, now);
    if (!ios_path.waiting || !ios_path.fallback)
        return false;
    ios_paused_reader = reader;
    ev_io_stop(worker_loop, reader);
    ev_timer_init(&ios_resume_timer, ios_timeout_cb, 0.300, 0.0);
    ev_timer_start(worker_loop, &ios_resume_timer);
    return true;
}

''' + a)
a='ret = tun_mainloop(ws, &tnow);'
change(a, '''if (!(revents & EV_ERROR) && ios_wait_for_return(ws, w, tnow.tv_sec))
            return;
        ''' + a)
p.write_bytes(s.encode())
print('GAP_TRIAL digest',hashlib.sha256(p.read_bytes()).hexdigest(),file=__import__('sys').stderr)
GAPCHECK
"""
base=Path('scripts/prepare-ocserv-161.sh').read_text()
anchor='\nmeson setup build --prefix='
assert base.count(anchor)==1
script=base.replace(anchor,edit+anchor)
subprocess.run(['bash','-n'],input=script,text=True,check=True)
if sys.argv[1:] == ['--check']:
    compile(edit.split("<<'GAPCHECK'\n",1)[1].split('\nGAPCHECK',1)[0],'<trial>','exec')
    sys.exit(0)
assert os.getenv('RUNNER_ENVIRONMENT')=='github-hosted' and os.getenv('GITHUB_ACTIONS')=='true'
assert os.geteuid()==0 and len(sys.argv)==2 and sys.argv[1] in ('mobile-recovery','mobile-adaptive')
assert not Path('/opt/userrtm-ocserv').exists()
subprocess.run(['bash','-s','--','--'+sys.argv[1]],input=script,text=True,check=True)
