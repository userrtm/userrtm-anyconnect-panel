#!/usr/bin/env bash
# Stage a release next to the distro package. This never selects the running daemon.
set -Eeuo pipefail
export PATH=/usr/sbin:/usr/bin:/sbin:/bin LC_ALL=C
unset CDPATH BASH_ENV ENV TAR_OPTIONS
umask 077
version=1.6.1
digest=a4d9952852e6db7b2607af9187d34ce5559a4bf21873826a876a1c71ba6fa2af
base=/opt/userrtm-ocserv
prefix=$base/$version
die() { printf 'HATA • %s\n' "$*" >&2; exit 1; }
usage() {
    cat <<'HELP'
sudo bash scripts/prepare-ocserv-161.sh
sudo bash scripts/prepare-ocserv-161.sh --source /tmp/ocserv-1.6.1.tar.xz
sudo bash scripts/prepare-ocserv-161.sh --verify
bash scripts/prepare-ocserv-161.sh --dependencies

Ubuntu 24.04 ve systemd gerekir. --dependencies paketleri listeler, kurmaz.
Kaynak özeti doğrulanır. Derleme ağ bağlantısı olmayan geçici kullanıcıyla
yapılır. /opt/userrtm-ocserv/1.6.1 hazırlanır. Çalışan VPN değiştirilmez.
HELP
}
case "${1:-}" in
    --help|-h) usage; exit 0 ;;
    --dependencies)
        cat <<'PACKAGES'
ca-certificates curl xz-utils python3 systemd util-linux build-essential meson ninja-build pkg-config
libgnutls28-dev libev-dev libreadline-dev libtasn1-bin libtasn1-6-dev libpam0g-dev
liblz4-dev libseccomp-dev libsystemd-dev libnl-route-3-dev libprotobuf-c-dev libtalloc-dev
protobuf-c-compiler gperf gnutls-bin libhttp-parser-dev nettle-dev libcrypt-dev ipcalc-ng gawk
PACKAGES
        exit 0 ;;
    --verify) [[ $# == 1 ]] || exit 2 ;;
    --source) [[ $# == 2 && -f $2 && ! -L $2 ]] || die 'Kaynak arşivini kontrol edin.' ;;
    '') [[ $# == 0 ]] || exit 2 ;;
    *) usage >&2; exit 2 ;;
esac
[[ $EUID == 0 ]] || die 'sudo ile çalıştırın.'
secure_dir() {
    [[ -d $1 && ! -L $1 && $(stat -c %u "$1") == 0 ]] &&
        (( (8#$(stat -c %a "$1") & 0022) == 0 )) || die "Güvensiz veya eksik dizin $1"
}

# Accept exactly five files from the build. Do not copy upstream configuration,
# service units or install hooks into any system path. Ignore archive metadata.
bundle() {
    python3 -I - "$@" <<'PY'
import hashlib
from pathlib import Path
import stat
import sys
import tarfile

root = Path(sys.argv[1])
files = ('bin/occtl', 'bin/ocpasswd', 'sbin/ocserv', 'sbin/ocserv-worker', 'libexec/ocserv-fw')
manifest = root / 'SHA256SUMS'
limit = 32 * 1024 * 1024

def require(ok, name):
    if not ok:
        raise SystemExit('Geçersiz derleme dosyası • ' + str(name))

if len(sys.argv) == 3:
    root.mkdir(mode=0o700)
    for dirname in ('bin', 'sbin', 'libexec'):
        (root / dirname).mkdir()
        (root / dirname).chmod(0o755)
    with tarfile.open(sys.argv[2], 'r:') as src:
        for member in src:
            name = member.name
            require(name in files and member.isreg() and 0 < member.size <= limit, name)
            with (root / name).open('xb') as out:
                out.write(src.extractfile(member).read())
            (root / name).chmod(0o755)
    root.chmod(0o755)

def check(path, kind, mode):
    info = path.lstat()
    require(kind(info.st_mode) and info.st_uid == 0 and stat.S_IMODE(info.st_mode) == mode, path)
    if kind is stat.S_ISREG:
        require(info.st_nlink == 1 and 0 < info.st_size <= limit, path)

for dirname in ('', 'bin', 'sbin', 'libexec'):
    check(root / dirname, stat.S_ISDIR, 0o755)
lines = []
for name in files:
    path = root / name
    check(path, stat.S_ISREG, 0o755)
    data = path.read_bytes()
    require(data.startswith(b'\x7fELF') or (name == 'libexec/ocserv-fw' and data.startswith(b'#!')), path)
    lines.append(hashlib.sha256(data).hexdigest() + '  ' + name + '\n')
if len(sys.argv) == 3:
    with manifest.open('x') as out:
        out.writelines(lines)
    manifest.chmod(0o644)
check(manifest, stat.S_ISREG, 0o644)
require(manifest.read_bytes() == ''.join(lines).encode(), manifest)
require(set(p.relative_to(root).as_posix() for p in root.rglob('*')) ==
        set(files) | {'bin', 'sbin', 'libexec', 'SHA256SUMS'}, root)
PY
}
verify() {
    local reported
    bundle "$1"
    reported=$("$1/sbin/ocserv" --version 2>&1) || die 'ocserv çalıştırılamadı.'
    grep -Eq '^OpenConnect VPN Server 1\.6\.1([[:space:]]|$)' <<<"$reported" || die 'Beklenmeyen ocserv sürümü.'
}
secure_dir /opt
if [[ ! -e $base && ! -L $base && ${1:-} != --verify ]]; then
    mkdir -m 755 "$base"
fi
secure_dir "$base"
exec 9<"$base"
flock -n 9 || die 'Başka bir derleme devam ediyor.'
if [[ -e $prefix || -L $prefix || ${1:-} == --verify ]]; then
    secure_dir "$prefix"
    verify "$prefix"
    echo "Doğrulandı • $prefix"
    exit 0
fi
for tool in systemd-run meson ninja pkg-config gcc make tar xz python3 sha256sum; do
    command -v "$tool" >/dev/null || die "$tool eksik. --dependencies listesini kontrol edin."
done
[[ -d /run/systemd/system ]] || die 'Çalışan bir systemd gerekli.'
pkg-config --exists libsystemd libseccomp && [[ -f /usr/include/security/pam_appl.h ]] ||
    die 'libsystemd-dev, libseccomp-dev ve libpam0g-dev gereklidir.'
work=$(mktemp -d "$base/.build.XXXXXXXX")
trap 'rm -rf -- "$work"' EXIT
source_file=$work/source.tar.xz
if [[ ${1:-} == --source ]]; then
    cp -- "$2" "$source_file"
else
    fetch() {
        curl -q --proto '=https' --proto-redir '=https' --retry 2 --connect-timeout 15 --max-time 180 \
            -fsSL "$1" -o "$source_file"
    }
    fetch "https://www.infradead.org/ocserv/download/ocserv-$version.tar.xz" ||
        fetch "https://archive.ubuntu.com/ubuntu/pool/universe/o/ocserv/ocserv_${version}.orig.tar.xz"
fi
printf '%s  %s\n' "$digest" "$source_file" | sha256sum --strict -c - || die 'Kaynak özeti uyuşmuyor.'

# Only stdin and stdout cross the sandbox. The compiler has neither root access
# nor a writable path to the live installation. The entire transient unit must
# exit successfully before the fixed list of binaries is accepted.
builder=$(cat <<'BUILD'
set -euo pipefail
[[ $EUID -ne 0 ]]
umask 022
export PATH=/usr/sbin:/usr/bin:/sbin:/bin LC_ALL=C.UTF-8
export HOME=/tmp/build
mkdir "$HOME"
cd "$HOME"
tar -xJf - --strip-components=1
meson setup build --prefix="$1" --sysconfdir=/etc --localstatedir=/var --libexecdir=libexec \
    --buildtype=release --wrap-mode=nodownload >&2
meson compile -C build -j 2 >&2
DESTDIR=/tmp/stage meson install --no-rebuild -C build >&2
cd "/tmp/stage$1"
tar -cf - bin/occtl bin/ocpasswd sbin/ocserv sbin/ocserv-worker libexec/ocserv-fw
BUILD
)
systemd-run --quiet --wait --collect --pipe --service-type=exec --expand-environment=no \
    -p DynamicUser=yes -p PrivateTmp=yes -p PrivateNetwork=yes -p NoNewPrivileges=yes \
    -p ProtectSystem=strict -p ProtectHome=yes -p Nice=15 -p RuntimeMaxSec=900 \
    /bin/bash -c "$builder" build "$prefix" <"$source_file" >"$work/programs.tar"
bundle "$work/tree" "$work/programs.tar"
verify "$work/tree"
mv -T -- "$work/tree" "$prefix"
echo "Hazır • $prefix • Çalışan VPN değiştirilmedi."
