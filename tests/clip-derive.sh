#!/usr/bin/env bash
# Build the archived experiment in a second prefix in the disposable runner.
set -euo pipefail
[[ $EUID == 0 && $# == 1 && $1 == --mobile-recovery ]]
[[ ${GITHUB_ACTIONS:-} == true && ${RUNNER_ENVIRONMENT:-} == github-hosted ]]
python3 -I - <<'END'
from pathlib import Path
src=Path('scripts/prepare-ocserv-161.sh').read_text()
import ast,subprocess
expr = ast.parse(Path('tests/clip-grace.py').read_text())
code, = [ast.literal_eval(node.value) for node in expr.body
         if isinstance(node, ast.Assign) and isinstance(node.targets[0],ast.Name)
         and node.targets[0].id=='edit']
code=code.replace("p.write_bytes(s.encode())","""if hashlib.sha256(s.encode()).hexdigest() != 'b4d7b7ef60f3080b55d1962f2963a9b040111fd0e0def7d6a3e70e65edd3b4e0':
    raise SystemExit('Unexpected trial digest')
p.write_bytes(s.encode())""")
def change(a,b):
    global src
    assert src.count(a)==1,a
    src=src.replace(a,b)
assert src.count('/opt/userrtm-ocserv/1.6.1-mobile-recovery')==4
src=src.replace('/opt/userrtm-ocserv','/opt/oc-retcheck/build')
assert 'base=/opt/oc-retcheck/build' in src
change('secure_dir /opt','secure_dir /opt/oc-retcheck\n[[ ! -e "$base" && ! -L "$base" ]] || exit 1')
change('\nmeson setup build --prefix=',code+'\nmeson setup build --prefix=')
change('meson compile -C build -j 2','meson compile -C build -j 1')
change(' -p Nice=15 -p RuntimeMaxSec=900',' -p Nice=19 -p CPUQuota=50% -p MemoryMax=600M -p TasksMax=50 -p IOWeight=10 -p RuntimeMaxSec=540 -p OOMScoreAdjust=900')

change('systemd-run --quiet --wait','systemd-run --unit=oc-retcheck-compile --quiet --wait')
change('echo "Hazır • $prefix • Çalışan VPN değiştirilmedi."','echo "Yalıtılmış derleme tamamlandı."')
src=src[:src.index('usage() {')] + """[[ $# == 1 && $1 == --mobile-recovery ]] || exit 2
prefix=$base/$version-mobile-recovery
set -- --source /opt/oc-retcheck/source.tar.xz
""" + src[src.index('[[ $EUID == 0 ]]'):]
src=src.replace('secure_dir /opt/oc-retcheck','secure_dir /opt\nsecure_dir /opt/oc-retcheck')
src=src.replace(' --retry 2 --connect-timeout 15 --max-time 180',' --retry 1 --connect-timeout 10 --max-time 70')
src=src.replace(' -p OOMScoreAdjust=900',' -p OOMScoreAdjust=950 -p MemorySwapMax=0')
subprocess.run(['bash','-n'],input=src,text=True,check=True)
subprocess.run(['bash','-s','--','--mobile-recovery'],input=src,text=True,check=True)
END
