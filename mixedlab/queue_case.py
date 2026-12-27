"""Run only on synthetic tunnels inside a disposable test namespace."""
import secrets,sys,os,signal,json,re,socket,time,subprocess
from select import select

def check(ok,why):
    if not ok:raise SystemExit(why)

IP='/usr/sbin/ip'
TC='/usr/sbin/tc'
RATE=960
PREF=27381
LIMIT=110
def same(v):
    dev,ip,idx=v
    check(re.fullmatch('vpns(443|4444)p[0-9]+',dev) and socket.if_nametoindex(dev)==idx,
          'test device changed')
    check(re.fullmatch(r'10\.20\.30\.[0-9]{1,3}',ip) and json.loads(call(IP,'-j','route','get',ip))[0]['dev']==dev,
          'test route changed')
def pick(h):
    same(h[1])
    return h
def call(*args,seconds=3):
    out=subprocess.run(args,timeout=seconds,capture_output=True,text=True,env={'PATH':'/usr/local/sbin:/usr/sbin:/usr/bin:/sbin:/bin','LC_ALL':'C'})
    check(out.returncode==0,'Sistem komutu başarısız oldu.')
    return out.stdout.strip()
def ifindex(name):
    try:return socket.if_nametoindex(name)
    except OSError:return 0
def readable(*args):
    v=json.loads(call(TC,'-j',*args))
    check(type(v)==list,'Kuyruk bilgisi alınamadı.')
    return v
def filters(dev,side):
    return readable('filter','show','dev',dev,side)
def trusteddev(target):
    dev,ip,idx=target[1]
    same((dev,ip,idx))
    check(re.fullmatch('vpns(443|4444)p[0-9]+',dev),'Hedef tünel değil.')
    return dev,ip,idx
def guard(h,t):
    check(pick(h)==t,'Oturum değişti.')
    return trusteddev(t)
def readydev(h,t):
    dev,ip,idx=guard(h,t)
    check(not any(q.get('kind') in ('clsact','ingress') for q in readable('qdisc','show','dev',dev)),'Mevcut trafik kuralı korunuyor.')
    return dev,ip,idx

class Session:
    def __init__(self,h,t):
        self.h=h
        self.t=t
        self.dev,self.ip,self.idx=trusteddev(t)
        self.name='ifblab'+str(lane)
        self.handle=1+secrets.randbelow(2147483645)
        self.fi=0
        self.added=False
        self.attempted=False
    def owned(self):
        return self.fi>0 and ifindex(self.name)==self.fi
    def matched(self,rows):
        def match(f):
            v=f.get('options',{})
            if not isinstance(v,dict):return False
            try:m=int(str(v.get('handle','-1')),0)
            except ValueError:return False
            return str(f.get('pref'))==str(PREF) and f.get('kind')=='flower' and m==self.handle and json.dumps(self.name) in json.dumps(v)
        return any(match(f) for f in rows)
    def setup(self):
        dev,ip,idx=readydev(self.h,self.t)
        name=self.name
        check(not ifindex(name),'Özel kuyruk adı kullanımda.')
        call(IP,'link','add',name,'type','ifb')
        self.fi=ifindex(name)
        check(self.owned(),'Yardımcı arayüz doğrulanamadı.')
        call(IP,'link','set',name,'up')
        call(TC,'qdisc','add','dev',name,'root','handle','1:','htb','default','1')
        call(TC,'class','add','dev',name,'parent','1:','classid','1:1','htb','rate',str(RATE)+'kbit','quantum','1500','burst','3kb','cburst','3kb')
        call(TC,'qdisc','add','dev',name,'parent','1:1','handle','10:','fq_codel','target','5ms','interval','100ms','limit','96')
        arm(self)
        readydev(self.h,self.t)
        check(self.owned(),'Kuyruk değişti.')
        call(TC,'qdisc','add','dev',dev,'clsact')
        self.added=True
        check(not filters(dev,'ingress') and not filters(dev,'egress'),'Başka kural var.')
        guard(self.h,self.t)
        check(self.owned(),'Kuyruk değişti.')
        self.attempted=True
        call(TC,'filter','add','dev',dev,'ingress','protocol','ip','pref',str(PREF),'handle',hex(self.handle),'flower',
             'src_ip',ip+'/32','ip_proto','tcp','dst_port','443','action','mirred','egress','redirect','dev',name)
        check(self.matched(filters(dev,'ingress')),'Kural kimliği doğrulanamadı.')
        guard(self.h,self.t)
        check(self.owned(),'Kuyruk doğrulanamadı.')
    def detach(self):
        dev=self.dev
        def current():return ifindex(dev)==self.idx
        if self.added and current():
            rows=filters(dev,'ingress')
            chosen=[f for f in rows if str(f.get('pref'))==str(PREF)]
            if self.attempted and chosen:
                check(self.owned() and current(),'Kural kimliği değişti, otomatik silme durdu.')
                call(TC,'filter','del','dev',dev,'ingress','protocol','ip','pref',str(PREF),'handle',hex(self.handle),'flower')
                if current():check(not self.matched(filters(dev,'ingress')),'Kural hâlâ bağlı.')
            if current() and not filters(dev,'ingress') and not filters(dev,'egress') and current():
                call(TC,'qdisc','del','dev',dev,'clsact')
            self.added=False
        if self.owned():call(IP,'link','del',self.name)
    def close(self):
        for i in range(3):
            try:
                self.detach()
                return
            except (SystemExit,Exception):
                if i==2:raise
                time.sleep(.25)
def extra_scope():return ['-p','NetworkNamespacePath=/run/netns/'+ns]
def notify_ready():
    endpoint=os.environ['NOTIFY_SOCKET']
    with socket.socket(socket.AF_UNIX,socket.SOCK_DGRAM) as sock:
        sock.sendto(b'READY=1',('\0'+endpoint[1:]) if endpoint.startswith('@') else endpoint)

def arm(g):
    # Separate systemd unit survives loss of the pacing service. Only opaque IDs.
    src=sys.orig_argv[sys.orig_argv.index('-c')+1]
    command=['/usr/bin/systemd-run','--collect','--quiet','--service-type=notify',
             '--unit=ioq-watch-'+g.name,'-p','TimeoutStartSec=12s',
             '-p','RuntimeMaxSec=3790s',*extra_scope(),
             '/usr/bin/python3','-I','-B','-u','-c',src,'watch',
             str(os.getpid()),g.dev,str(g.idx),g.name,str(g.fi),str(g.handle)]
    call(*command,seconds=16)
def watchdog(args):
    pid,dev,idx,name,fi,handle=args
    check(re.fullmatch(r'vpns(443|4444)p[0-9]+',dev) and re.fullmatch('ifblab[1-4]',name),'Watch scope')
    g=Session.__new__(Session)
    g.dev,g.idx,g.name,g.fi,g.handle=dev,int(idx),name,int(fi),int(handle)
    g.added=True
    g.attempted=True
    check(0<g.handle<2147483647 and g.owned() and ifindex(dev)==g.idx,'Watch identity')
    fd=os.pidfd_open(int(pid))
    try:
        notify_ready()
        select([fd],[],[],LIMIT+85)
    finally:
        os.close(fd)
    if g.owned():g.close()

def service(h,t):
    ctl=os.getenv('NOTIFY_SOCKET','')
    check(ctl.startswith(('/','@')),'Servis bağlamı gerekli.')
    stop=[]
    def finish(*_):stop.append(1)
    for sig in (signal.SIGTERM,signal.SIGINT,signal.SIGHUP):signal.signal(sig,finish)
    pidfd=os.pidfd_open(int(t[2]))
    try:
        g=Session(h,t)
        try:
            g.setup()
            check(not stop,'Başlatma iptal edildi.')
            notify_ready()
            end=time.monotonic()+LIMIT
            nxt=0.
            while not stop and time.monotonic()<end:
                if select([pidfd],[],[],.5)[0] or ifindex(g.dev)!=g.idx or not g.owned():break
                if time.monotonic()>=nxt:
                    guard(h,t)
                    nxt=time.monotonic()+10
        finally:g.close()
    finally:os.close(pidfd)
if __name__=='__main__':
    if sys.argv[1]=='watch':
        check(not call(IP,'route','show','default'),'unexpected default route')
        watchdog(sys.argv[2:])
        raise SystemExit(0)
    ns,dev,ip,slot,pid=sys.argv[1:]
    check(re.fullmatch('clips-[0-9]+-h',ns) and slot in ('1','2','3','4'),'wrong fixture')
    check(os.stat('/run/netns/'+ns).st_ino==os.stat('/proc/self/ns/net').st_ino,'wrong namespace')
    check(not call(IP,'route','show','default'),'unexpected default route')
    lane=int(slot)
    t=(None,(dev,ip,socket.if_nametoindex(dev)),int(pid))
    service(t,t)
