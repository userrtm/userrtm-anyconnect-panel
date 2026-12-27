"""Synthetic 960 kbps segmented player and optional concurrent uploader.
Only the isolated clip lab network namespaces are supported. No remote targets.
"""
import argparse
import asyncio as aio
from contextlib import suppress
from ipaddress import IPv4Address, IPv4Network
import json
import math
import re
import socket
import statistics
import struct
import subprocess
import time

DEST, PORT = '198.18.9.2', 9100
POOL = IPv4Network('10.20.30.0/24')
COUNT, PREFILL = 12, 2
CHUNK = bytes(range(250))*480  # 120,000 bytes for 1 second
BULK = bytes(16384)
clock = time.monotonic

def local_ip(server):
    def ip(*args):
        return subprocess.check_output(['ip', *args], text=True, timeout=3).strip()
    if not re.fullmatch(r'(?:clips|mixed)-[0-9]+-'+('o' if server else 'c[1-4]'),ip('netns','identify')):
        raise SystemExit('wrong fixture namespace')
    if server:
        return DEST
    route, = json.loads(ip('-j','-4','route','get',DEST))
    src=route['prefsrc']
    if (route.get('dst')!=DEST or route['dev']!='phonevpn' or route.get('gateway')
            or IPv4Address(src) not in POOL):
        raise SystemExit('missing fixture VPN path')
    return src

async def serve(r,w):
    try:
        if IPv4Address(w.get_extra_info('peername')[0]) not in POOL and w.get_extra_info('peername')[0]!='198.18.9.1':
            return
        op=await r.read(1)
        if op==b'U':
            while await r.read(65536):
                pass
        else:
            for _ in range(COUNT):
                if op!=b'D':break
                w.write(CHUNK)
                await w.drain()
                op=await r.read(1)
    except OSError:
        pass
    finally:
        w.close()

async def server():
    listener=await aio.start_server(serve,DEST,PORT)
    async with listener:
        await listener.serve_forever()

async def connect(src):
    return await aio.open_connection(DEST,PORT,local_addr=(src,0),family=socket.AF_INET)

async def upload(w):
    # At most 16.4 Mbit/s offered to a much slower synthetic uplink.
    while True:
        w.write(BULK)
        await w.drain()
        await aio.sleep(.008)

def up_acked(w):
    # Linux tcp_info.tcpi_bytes_acked, in the independently established upload only.
    info=w.get_extra_info('socket').getsockopt(socket.IPPROTO_TCP,socket.TCP_INFO,128)
    return struct.unpack_from('=Q',info,120)[0]

def summarize(samples):
    ordered=sorted(samples)
    return {'p50':round(statistics.median(ordered)), 'p95':round(ordered[math.ceil(.95*len(ordered))-1])}

class Player:
    def __init__(self):
        self.started=None
        self.buffer=0.
        self.last=0.
        self.stalls=[]
    def add(self,now):
        if self.started is not None:
            self.buffer-=now-self.last
            if self.buffer<0:
                self.stalls.append(-self.buffer)
                self.buffer=0.
        self.buffer+=1.
        self.last=now
        if self.started is None and self.buffer>=PREFILL:
            self.started=now
        # Request the next segment when two seconds or less remain.
        return max(0.,self.buffer-PREFILL)

async def player(src,mode):
    p=Player()
    start=clock()
    ttfb,fetch,cold,warm=[],[],[],[]
    writer=None
    try:
        for i in range(COUNT):
            fresh=(i%{'mixed':3,'reuse':COUNT,'fresh':1}[mode]==0)
            if fresh and writer is not None:
                writer.close()
            before=clock()
            if fresh:
                reader,writer=await connect(src)
            writer.write(b'D')
            await writer.drain()
            first=await reader.readexactly(1)
            ttfb.append(1000*(clock()-before))
            (cold if fresh else warm).append(ttfb[-1])
            if first+await reader.readexactly(len(CHUNK)-1)!=CHUNK:
                raise ValueError('bad fixture segment')
            end=clock()
            fetch.append(1000*(end-before))
            wait=p.add(end)
            if i+1<COUNT:
                await aio.sleep(wait)
    finally:
        if writer is not None:writer.close()
    return dict(mode=mode,segments=COUNT,segment_bytes=len(CHUNK),prefill_s=PREFILL,
                elapsed_ms=round((end-start)*1000),startup_ms=round((p.started-start)*1000),
                stall_count=len(p.stalls),stall_ms=round(sum(p.stalls)*1000),
                ttfb_ms=summarize(ttfb),fetch_ms=summarize(fetch),
                fresh_ttfb_ms=summarize(cold),reuse_ttfb_ms=summarize(warm) if warm else None,
                ttfb_series_ms=list(map(round,ttfb)),fetch_series_ms=list(map(round,fetch)))

async def client(src,mix,mode):
    task=None
    if mix:
        _,w=await connect(src)
        w.get_extra_info('socket').setsockopt(socket.SOL_SOCKET,socket.SO_LINGER,struct.pack('ii',1,0))
        w.write(b'U')
        task=aio.create_task(upload(w))
    try:
        await aio.sleep(2) # equal warmup in both cases
        before=up_acked(w) if mix else 0
        start=clock()
        result=await player(src,mode)
        elapsed=clock()-start
        acked=up_acked(w)-before if mix else 0
        if mix and (task.done() or acked<=0):
            raise RuntimeError('missing competing stream')
        result.update(upload=mix,upload_acked_bytes=acked,upload_kbps=round(acked*8/elapsed/1000))
        return result
    finally:
        if task:
            task.cancel()
            w.transport.abort()
            with suppress(aio.CancelledError):
                await task

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    args=parser.add_subparsers(dest='role',required=True)
    args.add_parser('server')
    cli=args.add_parser('client')
    cli.add_argument('upload',type=int,choices=(0,1))
    cli.add_argument('mode',choices=('mixed','reuse','fresh'),nargs='?',default='mixed')
    opt=parser.parse_args()
    src=local_ip(opt.role=='server')
    if opt.role=='server':
        aio.run(server())
    else:
        print(json.dumps(aio.run(aio.wait_for(client(src,opt.upload,opt.mode),90)),sort_keys=True))
