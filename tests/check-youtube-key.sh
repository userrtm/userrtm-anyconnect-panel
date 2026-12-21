#!/usr/bin/env bash
# Only run on a disposable systemd runner. The transient unit owns its network
# namespace and the only key it can see under /etc/wireguard is the fixture.
set -Eeuo pipefail
umask 077
cd "$(dirname "$0")/.."
[[ $EUID -eq 0 && -d /run/systemd/system ]]
alias_path=/etc/wireguard/userrtm-youtube.key
[[ ! -e "$alias_path" && ! -L "$alias_path" ]]
tmp=$(mktemp -d /run/userrtm-yt-key.XXXXXXXX)
trap 'rm -rf -- "$tmp"' EXIT
# ProtectHome and PrivateTmp hide normal checkout and temporary paths.
install -m 0600 scripts/youtube-agent.py "$tmp/agent.py"

unit=$(sed -n '/^\[Service\]$/,/^\[Install\]$/p' scripts/install-youtube.sh)
props=()
for name in NoNewPrivileges ProtectSystem ProtectHome PrivateTmp UMask \
            ReadWritePaths TemporaryFileSystem BindReadOnlyPaths Environment; do
    setting=$(grep "^$name=" <<<"$unit")
    [[ "$setting" != *$'\n'* ]]
    case "$name" in
        TemporaryFileSystem) [[ "$setting" == "$name=/etc/wireguard:ro,mode=0700" ]] ;;
        BindReadOnlyPaths) [[ "$setting" == "$name=/etc/userrtm-youtube/private:$alias_path" ]] ;;
        Environment) [[ "$setting" == "$name=USERRTM_WG_KEY_BIND=1" ]] ;;
    esac
    props+=(--property="${setting/\/etc\/userrtm-youtube/$tmp}")
done

# Key generation and derivation follow the agent's real enrollment path.
/usr/bin/python3 -I - "$tmp" <<'PY'
import runpy, sys
from pathlib import Path
root = Path(sys.argv[1])
agent = runpy.run_path(str(root / 'agent.py'))
(root / 'expected').write_text(agent['local_key'](root / 'private'))
PY

systemd-run --quiet --wait --pipe --collect --property=PrivateNetwork=yes \
    --property=RuntimeMaxSec=45s "${props[@]}" /usr/bin/python3 -I - \
    "$tmp" "$alias_path" "$(readlink /proc/self/ns/net)" <<'PY'
import os, runpy, subprocess, sys
from pathlib import Path

root, alias = map(Path, sys.argv[1:3])
assert os.readlink('/proc/self/ns/net') != sys.argv[3]
assert os.environ['USERRTM_WG_KEY_BIND'] == '1'
key_path = runpy.run_path(str(root / 'agent.py'))['network_key']
key_path.__globals__['WG_KEY'] = root / 'private'
key = key_path()
assert key == alias and not alias.is_symlink() and alias.samefile(root / 'private')
assert os.statvfs(alias).f_flag & os.ST_RDONLY
assert set(alias.parent.iterdir()) == {alias}
assert alias.stat().st_mode & 0o777 == 0o600

# Leave the interface down, without addresses or routes, with a documentation-only peer.
name = 'yt-key-test'
subprocess.run(['ip', 'link', 'add', name, 'type', 'wireguard'], check=True)
try:
    old = subprocess.run(['wg', 'set', name, 'private-key', str(root / 'private')],
                         env={**os.environ, 'LC_ALL':'C'}, capture_output=True)
    if old.returncode:
        assert b'Permission denied' in old.stderr, 'Unexpected failure on original path'
        print('Original path denied by host policy.')
    else:
        print('Original path permitted by host policy.')
    # Recreate the link so a working baseline cannot mask a failed key load.
    subprocess.run(['ip', 'link', 'delete', name], check=True)
    subprocess.run(['ip', 'link', 'add', name, 'type', 'wireguard'], check=True)
    peer = subprocess.check_output(['wg','genkey'])
    public = subprocess.check_output(['wg','pubkey'], input=peer).decode().strip()
    result = subprocess.run(['wg', 'set', name, 'private-key', str(key), 'peer', public,
                             'allowed-ips','0.0.0.0/0','endpoint','192.0.2.1:51986',
                             'persistent-keepalive','15'], capture_output=True)
    assert result.returncode == 0, 'Cannot configure service key and peer'
    actual = subprocess.check_output(['wg', 'show', name, 'public-key'], text=True).strip()
    assert actual == (root / 'expected').read_text()
finally:
    subprocess.run(['ip', 'link', 'delete', name], check=True)
PY
[[ ! -e "$alias_path" && ! -L "$alias_path" ]]
echo 'WireGuard loaded the original key from the read-only systemd mount in an isolated network.'
