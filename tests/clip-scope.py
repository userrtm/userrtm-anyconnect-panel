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
