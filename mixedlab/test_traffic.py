import asyncio as aio
from unittest import TestCase,main
from unittest.mock import patch, AsyncMock, MagicMock
from types import SimpleNamespace
import traffic as t

class Check(TestCase):
    def test_isolation(self):
        for ns,path in [('clips-77-c1','[{"dst":"198.18.9.2","dev":"phonevpn","prefsrc":"10.20.30.129"}]'),
                        ('mixed-4-c4','[{"dst":"198.18.9.2","dev":"phonevpn","prefsrc":"10.20.30.11"}]')]:
            with patch.object(t.subprocess,'check_output',side_effect=[ns,path]):
                self.assertIn(t.IPv4Address(t.local_ip(False)),t.POOL)
            for name,bad in [('',path),('user',path),(ns,path.replace('phonevpn','mobile')),
                             (ns,path.replace('10.20','10.21')),(ns,path.replace('.9.2','.9.5'))]:
                with patch.object(t.subprocess,'check_output',side_effect=[name,bad]),self.assertRaises(SystemExit):
                    t.local_ip(False)
    def test_stall(self):
        p=t.Player()
        for when in [0,1,1.5,2.1,6.1,7.8]:
            p.add(when)
        self.assertEqual(p.started,1.)
        self.assertEqual(len(p.stalls),2)
        self.assertAlmostEqual(sum(p.stalls),1.8)
        self.assertEqual(t.summarize([1,4,9,10]),{'p50':6,'p95':10})
    def test_origin(self):
        for op in [b'D',b'U']:
            reader=SimpleNamespace(read=AsyncMock(side_effect=[op,op,b'']))
            writer=MagicMock()
            writer.drain=AsyncMock()
            writer.get_extra_info.return_value=('10.20.30.7',40000)
            aio.run(t.serve(reader,writer))
            self.assertEqual(writer.write.call_count,2 if op==b'D' else 0)
            writer.close.assert_called_once()
    def test_pacing(self):
        for mode,expected in [('fresh',12),('reuse',1),('mixed',4)]:
            now=0.
            async def delay(s):
                nonlocal now
                now+=s
            async def pay(n):
                await delay(.1)
                return t.CHUNK[:1] if n==1 else t.CHUNK[1:]
            r=SimpleNamespace(readexactly=pay)
            w=SimpleNamespace(write=MagicMock(),close=MagicMock(),drain=AsyncMock())
            with patch.object(t,'clock',lambda:now),patch.object(aio,'sleep',delay),patch.object(t,'connect',return_value=(r,w)) as call:
                result=aio.run(t.player('synthetic',mode))
            self.assertEqual(call.await_count,expected)
            self.assertEqual(result['stall_count'],0)
            self.assertEqual(result['startup_ms'],400)
            self.assertEqual(result['elapsed_ms'],9600)
            self.assertEqual(result['ttfb_ms'],{'p50':100,'p95':100})
            self.assertEqual(result['fetch_ms'],{'p50':200,'p95':200})
if __name__=='__main__':main()
