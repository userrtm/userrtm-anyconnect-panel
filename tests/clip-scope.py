"""Generate settings for an independent single-account namespace fixture."""
def conf(base,domain,addr,db,cert,key,net,dns):
    resolvers=''.join('dns = '+d+'\n' for d in dns)
    return f'''auth = "plain[passwd={db}]"
listen-host = {addr}
tcp-port = 4444
udp-port = 4444
run-as-user = nobody
run-as-group = nogroup
socket-file = {base}/sock-4444
use-occtl = true
occtl-socket-file = {base}/control-4444
server-cert = {cert}
server-key = {key}
device = ocpr
max-clients = 1
max-same-clients = 1
isolate-workers = true
keepalive = 30
dpd = 90
mobile-dpd = 300
switch-to-tcp-timeout = 25
idle-timeout = 0
mobile-idle-timeout = 0
session-timeout = 900
auth-timeout = 45
cookie-timeout = 45
deny-roaming = true
persistent-cookies = false
try-mtu-discovery = false
mtu = 1320
compression = false
ipv4-network = {net}
{resolvers}tunnel-all-dns = true
route = default
cisco-client-compat = true
'''

def rules(name,dev,addr,net):
    deny='0.0.0.0/8, 10.0.0.0/8, 100.64.0.0/10, 127.0.0.0/8, 169.254.0.0/16, 172.16.0.0/12, 192.0.0.0/24, 192.0.2.0/24, 192.168.0.0/16, 198.18.0.0/15, 198.51.100.0/24, 203.0.113.0/24, 224.0.0.0/4, 240.0.0.0/4'
    return f'''create table inet {name}
add chain inet {name} local_in {{ type filter hook input priority -12; policy accept; }}
add rule inet {name} local_in iifname "ocpr*" counter drop
add rule inet {name} local_in iifname != "{dev}" iifname != "lo" ip daddr {addr} meta l4proto {{ tcp, udp }} th dport 4444 ct state new counter drop
add chain inet {name} traffic {{ type filter hook forward priority -12; policy accept; }}
add rule inet {name} traffic iifname "ocpr*" ip daddr {{ {deny} }} counter drop
add rule inet {name} traffic iifname "ocpr*" oifname "{dev}" ip saddr {net} tcp flags & (syn | rst) == syn tcp option maxseg size > 1214 tcp option maxseg size set 1214
add rule inet {name} traffic iifname "{dev}" oifname "ocpr*" ip daddr {net} tcp flags & (syn | rst) == syn tcp option maxseg size > 1214 tcp option maxseg size set 1214
add rule inet {name} traffic iifname "ocpr*" oifname "{dev}" ip saddr {net} ct state new,established,related counter accept
add rule inet {name} traffic iifname "{dev}" oifname "ocpr*" ip daddr {net} ct state established,related counter accept
add rule inet {name} traffic iifname "ocpr*" counter drop
add rule inet {name} traffic oifname "ocpr*" counter drop
add chain inet {name} egress {{ type nat hook postrouting priority 96; policy accept; }}
add rule inet {name} egress oifname "{dev}" ip saddr {net} counter masquerade
'''

def fw_rules(t):
    return rules(t['tag'],t['dev'],t['addr'],t['net'])
def exceptions(t):
    dev,addr,net=t['dev'],t['addr'],t['net']
    rows=[]
    for proto in ('tcp','udp'):
        rows.append(['INPUT','-i',dev,'-d',addr+'/32','-p',proto,'--dport','4444','-m','conntrack','--ctstate','NEW,ESTABLISHED'])
    rows.append(['FORWARD','-i','ocpr+','-o',dev,'-s',net,'-m','conntrack','--ctstate','NEW,ESTABLISHED,RELATED'])
    rows.append(['FORWARD','-i',dev,'-o','ocpr+','-d',net,'-m','conntrack','--ctstate','ESTABLISHED,RELATED'])
    return [a+['-m','comment','--comment',t['tag'],'-j','ACCEPT'] for a in rows if a[0] in t['chains']]
def firewall_mode():
    chains=[]
    for chain in ('INPUT','FORWARD'):
        policy=run('iptables','-w','2','-S',chain)
        if ('-P '+chain+' DROP') in policy or 'ufw-' in policy:chains.append(chain)
    return chains
def add_fw(t):
    run('nft','-f','-',data=fw_rules(t))
    for row in exceptions(t):
        run('iptables','-w','2','-I',row[0],'1',*row[1:])
def table_exists(tag):
    data=json.loads(run('nft','-j','list','tables'))
    return any(x.get('table',{}).get('name')==tag and x['table'].get('family')=='inet' for x in data['nftables'])
def clean_fw(t):
    good=True
    for row in reversed(exceptions(t)):
        def exists():
            rc=sp.run(['iptables','-w','2','-C',*row],timeout=4,capture_output=True,env=ENV).returncode
            need(rc in (0,1),'Kural doğrulanamadı.')
            return rc==0
        try:
            if exists():run('iptables','-w','2','-D',*row)
            if exists():good=False
        except Exception:good=False
    try:
        if table_exists(t['tag']):run('nft','delete','table','inet',t['tag'])
        if table_exists(t['tag']):good=False
    except Exception:good=False
    return good

if __name__=='__main__':
    import sys,os,subprocess as sp,socket,time
    from pathlib import Path
    assert os.geteuid()==0
    assert os.stat('/proc/self/ns/net').st_ino!=os.stat('/proc/1/ns/net').st_ino
    p=Path('/run/test-lifecycle')
    assert Path(__file__)==p/'lab.py'
    tag='oclab4444'
    t=dict(dev='backend',addr='198.18.9.1',net='10.20.30.128/25',tag=tag,chains=['INPUT','FORWARD'])
    ENV=dict(PATH='/usr/sbin:/usr/bin:/sbin:/bin',LC_ALL='C')
    def need(test,msg):
        if not test:raise RuntimeError(msg)
    def run(*cmd,data=None,secs=4):
        return sp.check_output(cmd,input=data,text=True,timeout=secs).strip()
    import json
    if sys.argv[1]=='run':
        assert not run('ss','-H','-a','-n','-t','-u','sport = :4444')
        add_fw(t)
        assert table_exists(tag)
        for row in exceptions(t):run('iptables','-w','2','-C',*row)
        assert clean_fw(t)
        add_fw(t)
        (p/'ready').touch()
        time.sleep(20)
        raise RuntimeError('No timeout')
    assert sys.argv[1]=='teardown' and os.environ.get('SERVICE_RESULT')=='timeout'
    assert clean_fw(t)
    (p/'clean').touch()
