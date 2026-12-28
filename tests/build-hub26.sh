#!/usr/bin/env bash
# Build the release worker against Resolute's libraries and test these exact
# bytes in an offline systemd VM. The runner's ocserv is never installed.
set -Eeuo pipefail
umask 022
[[ $EUID -ne 0 && ${RUNNER_ENVIRONMENT:-} == github-hosted && ${GITHUB_ACTIONS:-} == true ]]
[[ ${GITHUB_SHA:-} =~ ^[0-9a-f]{40}$ && $(git rev-parse HEAD) == "$GITHUB_SHA" ]]
[[ $(dpkg --print-architecture) == amd64 && -d $RUNNER_TEMP && -f $GITHUB_OUTPUT ]]
worker="$RUNNER_TEMP/ios-relay-ubuntu26-amd64-$GITHUB_SHA"
[[ ! -e $worker && ! -L $worker ]]
lab=$(mktemp -d "$RUNNER_TEMP/hub26.XXXXXXXX")
trap 'sudo rm -rf -- "$lab"' EXIT
root="$lab/root"
source="$lab/ocserv-1.6.1.tar.xz"
fetch() { curl --proto '=https' --proto-redir '=https' --retry 2 -fsSL "$1" -o "$source"; }
fetch "https://www.infradead.org/ocserv/download/ocserv-1.6.1.tar.xz" ||
    fetch "https://archive.ubuntu.com/ubuntu/pool/universe/o/ocserv/ocserv_1.6.1.orig.tar.xz" ||
    fetch "https://distfiles.alpinelinux.org/distfiles/edge/ocserv-1.6.1.tar.xz"
echo "a4d9952852e6db7b2607af9187d34ce5559a4bf21873826a876a1c71ba6fa2af  $source" | sha256sum -c -

sudo apt-get -q update
sudo DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
    mmdebstrap qemu-system-x86 initramfs-tools ubuntu-keyring
# Meson uses the pinned local protobuf, llhttp and talloc sources from ocserv.
packages=(
    systemd-sysv dbus wireguard-tools iproute2 iputils-ping nftables kmod mount util-linux
    openssl ca-certificates python3 python3-cryptography xz-utils build-essential meson
    ninja-build pkg-config gperf libgnutls28-dev nettle-dev libev-dev libreadline-dev
    libpam0g-dev liblz4-dev libsystemd-dev libseccomp-dev libnl-route-3-dev libcrypt-dev
)
sudo mmdebstrap --variant=minbase --components=main,universe \
    --include="$(IFS=,; echo "${packages[*]}")" \
    --keyring=/usr/share/keyrings/ubuntu-archive-keyring.gpg --aptopt='Acquire::Retries "3"' \
    resolute "$root" https://archive.ubuntu.com/ubuntu/
sudo mkdir -p "$root/lab"
git -c tar.umask=0022 archive HEAD | sudo tar -x -C "$root/lab"
sudo test -s "$root/lab/tests/hub-guest26.sh"
sudo test -s "$root/lab/tests/check-relay82.py"
sudo install -m 644 "$source" "$root/ocserv-1.6.1.tar.xz"
sudo install -d -m 700 -o 65534 -g 65534 "$root/build"

# Keep the compiler unprivileged and offline. Provide a private procfs and
# only the standard character devices it needs, with no runner credentials.
sudo unshare --mount --pid --fork --net --propagation private /bin/bash -seu -- "$root" <<'ISOLATED'
root=$1
mount -t proc -o nosuid,nodev,noexec proc "$root/proc"
mount -t tmpfs -o nosuid,noexec,mode=755 tmpfs "$root/dev"
for name in null zero random urandom; do
    touch "$root/dev/$name"
    mount --bind "/dev/$name" "$root/dev/$name"
done
ln -s /proc/self/fd "$root/dev/fd"
chroot --userspec=65534:65534 --groups=65534 "$root" /usr/bin/env -i \
    HOME=/build PATH=/usr/sbin:/usr/bin:/sbin:/bin LC_ALL=C.UTF-8 /bin/bash -seuo pipefail <<'BUILD'
cd /build
python3 -I -c 'import platform,sys; print(platform.freedesktop_os_release()["PRETTY_NAME"], sys.version)
assert platform.freedesktop_os_release()["VERSION_ID"] == "26.04" and sys.version_info >= (3,14)'
python3 -I /lab/scripts/build-ios-relay.py --baseline /ocserv-1.6.1.tar.xz baseline
python3 -I /lab/scripts/build-ios-relay.py --hub-worker /ocserv-1.6.1.tar.xz relay
DESTDIR=/build/stage meson install --no-rebuild -C baseline/build
deps=$(ldd relay/build/src/ocserv-worker)
echo "$deps"
if grep -Eq 'not found|libtalloc|libprotobuf-c' <<<"$deps"; then exit 1; fi
BUILD

# Install only the recovery manifest's five regular files into the guest.
chroot "$root" /bin/bash -seu <<'STAGE'
umask 022
prefix=/opt/userrtm-ocserv/1.6.1-mobile-recovery
files=(bin/occtl bin/ocpasswd sbin/ocserv sbin/ocserv-worker libexec/ocserv-fw)
for file in "${files[@]}"; do
    install -D -m 755 "/build/stage$prefix/$file" "$prefix/$file"
done
(cd "$prefix" && sha256sum "${files[@]}" >SHA256SUMS)
install -m 755 /build/relay/build/src/ocserv-worker /root/relay-worker82
cmp /build/relay/build/src/ocserv-worker /root/relay-worker82
rm -rf /build /ocserv-1.6.1.tar.xz
STAGE
ISOLATED

sudo tee "$root/etc/systemd/system/hub26.service" >/dev/null <<'UNIT'
[Unit]
Description=Isolated Ubuntu 26.04 hub worker validation
After=dbus.service network.target
ConditionKernelCommandLine=userrtm.hub26=1
[Service]
Type=oneshot
WorkingDirectory=/lab
ExecStart=/bin/bash /lab/tests/hub-guest26.sh
ExecStopPost=/usr/bin/systemctl --no-block poweroff
StandardOutput=journal+console
StandardError=journal+console
TimeoutStartSec=270
[Install]
WantedBy=multi-user.target
UNIT
sudo systemctl --root="$root" enable hub26.service
kernel=$(uname -r)
sudo mkdir -p "$root/usr/lib/modules"
sudo cp -a "/lib/modules/$kernel" "$root/usr/lib/modules/"
sudo mkinitramfs -o "$lab/initrd" "$kernel"
sudo cp "/boot/vmlinuz-$kernel" "$lab/kernel"
sudo chmod 644 "$lab/kernel" "$lab/initrd"
truncate -s 6G "$lab/guest.img"
sudo mkfs.ext4 -q -F -d "$root" "$lab/guest.img"
accel=(-accel tcg -cpu max)
if [[ -w /dev/kvm ]]; then accel=(-accel kvm -cpu host); fi
timeout 420 qemu-system-x86_64 "${accel[@]}" -m 2048 -smp 2 -display none -nic none \
    -serial stdio -monitor none -no-reboot -drive "file=$lab/guest.img,if=virtio,format=raw" \
    -kernel "$lab/kernel" -initrd "$lab/initrd" \
    -append "root=/dev/vda rw console=ttyS0 quiet noresume fsck.mode=skip systemd.show_status=false userrtm.hub26=1" |
    tee "$lab/boot.log"
grep -Fq 'USERRTM_HUB26_OK' "$lab/boot.log"

# Export only after the boot test, from the pristine tree used for the disk.
sudo cat "$root/root/relay-worker82" >"$worker"
chmod 755 "$worker"
sudo cmp "$root/root/relay-worker82" "$worker"
echo "worker_sha=$(sha256sum "$worker" | cut -d' ' -f1)" >>"$GITHUB_OUTPUT"
