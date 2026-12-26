"""Compile the same transport helpers injected into ocserv, without opening sockets."""
import ast
from pathlib import Path
import subprocess
import sys


BUILD = (Path(__file__).resolve().parents[1] / 'scripts/prepare-ocserv-161.sh').read_text()
PATCH = BUILD.split("<<'MOBILE68'\n", 1)[1].split('\nMOBILE68\n', 1)[0]


def test_transport_policy(tmp_path):
    policy, = [ast.literal_eval(node.value) for node in ast.parse(PATCH).body
               if isinstance(node, ast.Assign) and getattr(node.targets[0], 'id', '') == 'policy']
    program = r'''
#include <stdbool.h>
#include <time.h>
#include <assert.h>
#include <strings.h>
#define DPD_TRIES 2
#define DPD_MAX_TRIES 3
''' + policy + r'''
int main(void) {
    assert(mobile_client(true, "apple-ios", "AnyConnect"));
    assert(mobile_client(false, "", "Clavister OneConnect VPN"));
    assert(mobile_client(false, "", "Clavister OneConnect/3.6.5"));
    assert(!mobile_client(false, "", "Clavister OneConnect VPNx"));
    assert(!mobile_client(false, "android", "Clavister OneConnect VPN"));
    assert(!mobile_client(false, "", "AnyConnect"));
    assert(!mobile_client(false, "", ""));
    assert(!control_probe_due(180, 0, 90));
    assert(control_probe_due(181, 0, 90));
    assert(control_deadline(90)==270 && control_deadline(300)==900);
    assert(downlink_timeout(25)==25);
    mobile_link = true;
    assert(downlink_timeout(25)==4);
    assert(downlink_timeout(0)==0 && downlink_timeout(15)==15);
    assert(!control_probe_due(9999, 0, 0));
    assert(!control_probe_due(60, 0, 120));
    assert(control_deadline(120)==360);
    for (int dpd=90; dpd<=300; dpd+=210) {
        assert(control_deadline(dpd)==3600);
        for (int phase=0; phase<30; ++phase) {
            mobile_last_probe=0;
            int first=0, stop=0;
            for (int t=phase; t<3700; t+=30) {
                if (!control_probe_due(t, 0, dpd)) continue;
                if (!first) first=t;
                assert(t-mobile_last_probe>=60);
                mobile_last_probe=t;
                if (t>control_deadline(dpd)) { stop=t; break; }
            }
            assert(first>=60 && first<90);
            assert(stop>3600 && stop<=3660);
            assert(!control_probe_due(stop+60, stop+59, dpd));
        }
    }
}
'''
    test = tmp_path / 'policy'
    subprocess.run(['cc', '-std=c11', '-Wall', '-Werror', '-x', 'c', '-', '-o', test],
                   input=program, text=True, check=True)
    subprocess.run([test], check=True)


def test_refuse_non_sleep_source(tmp_path):
    (tmp_path/'src').mkdir()
    file = tmp_path/'src/worker-vpn.c'
    file.write_bytes(b'wrong version')
    result = subprocess.run([sys.executable, '-I', '-c', PATCH], cwd=tmp_path, capture_output=True)
    assert result.returncode and b'#808' in result.stderr
    assert file.read_bytes() == b'wrong version'


def test_mobile_is_separate():
    parser = BUILD.split('[[ $EUID == 0 ]]', 1)[0]
    cmd = ['bash', '-c', parser + 'printf "%s" "$prefix"', 'build', '--mobile']
    assert subprocess.check_output(cmd+['--verify'], text=True) == '/opt/userrtm-ocserv/1.6.1-mobile'
    for mode in ('--oneconnect', '--sleep', '--mobile'):
        assert subprocess.run(cmd+[mode], capture_output=True).returncode == 2
