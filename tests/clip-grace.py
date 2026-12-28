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

change('time_t confirmed, sent;', 'time_t confirmed, sent, recent_data, grace_end;')
change('ios_path.confirmed = ios_path.sent = now;',
       'ios_path.confirmed = ios_path.sent = now;\n\tios_path.recent_data = ios_path.grace_end = 0;')
change('ios_path.confirmed = now;',
       'ios_path.confirmed = now;\n\t\tios_path.grace_end = 0;')
a='if (ios_path.enabled && dtls == DTLS_ACTIVE(ws)) {'
change(a, a+'''
                if (data.size > 1 && data.data[0] == AC_PKT_DATA)
                    ios_path.recent_data = tnow->tv_sec;''')
change(' * After an idle interval send the first payload on CSTP while checking UDP. */',
       ' * Lab only: distinguish an idle return from unanswered probes. */')
change('''if (now < ios_path.confirmed || now - ios_path.confirmed >= 7) {
\t\tios_path.fallback = true;
\t\tdtls->udp_state = UP_INACTIVE;
\t}''', '''if (now < ios_path.confirmed || now - ios_path.confirmed >= 7) {
        /* Only after a quiet interval and a fresh authenticated data record.
         * Do not give credit for an unanswered probe. Never use data to reset
         * a fallback or renew the grace. Keep the existing probe below. */
        if (ios_path.grace_end == 0 && !ios_path.waiting &&
            !ios_path.fallback && dtls->udp_state == UP_ACTIVE &&
            now >= ios_path.confirmed && now >= ios_path.sent &&
            now - ios_path.sent >= 7 && ios_path.confirmed >= ios_path.sent &&
            now >= ios_path.recent_data && now - ios_path.recent_data <= 1)
            ios_path.grace_end = now + 2;
        if (now < ios_path.confirmed || now < ios_path.sent ||
            now >= ios_path.grace_end || ios_path.fallback ||
            dtls->udp_state != UP_ACTIVE) {
            ios_path.fallback = true;
            dtls->udp_state = UP_INACTIVE;
        }
    }''')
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
