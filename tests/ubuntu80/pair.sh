#!/bin/bash
# Non-root host. Only zoned-off disposable VM files, no host devices or NIC.
set -Eeuo pipefail
umask 077
[[ "$#" == 5 && $EUID -ne 0 ]] || { echo "usage: bash pair.sh base.raw kernel.bin init.cpio data.raw new-output-dir" >&2; exit 2; }
for file in "$1" "$2" "$3" "$4"; do
    [[ -s "$file" && -f "$file" && "$file" != *,* ]]
done
base=$(realpath "$1")
kernel=$(realpath "$2")
init=$(realpath "$3")
payload=$(realpath "$4")
[[ "$payload" != *,* ]]
mkdir -m 700 -- "$5"
cd "$5"
for image in source target; do
    qemu-img create -f qcow2 -F raw -b "$base" "$image.qcow2"
done
truncate -s 96M move.raw
mke2fs -q -F -m 0 -t ext4 -O '^orphan_file' move.raw
boot() {
    local disk=$1 mode=$2
    local -a extra=()
    if [[ $mode == source || $mode == destination || $mode == reboot ]]; then
        extra+=(-drive file=move.raw,format=raw,if=virtio)
    fi
    timeout --kill-after=20s 1400 qemu-system-x86_64 \
        -machine pc,accel=tcg -cpu max -smp 2 -m 1300 -nodefaults \
        -nic none -display none -serial stdio -monitor none \
        -drive "file=$disk.qcow2,format=qcow2,if=virtio" \
        -drive "file=$payload,format=raw,if=virtio,readonly=on" "${extra[@]}" \
        -kernel "$kernel" -initrd "$init" \
        -append "console=ttyS0 quiet systemd.show_status=false loglevel=3 panic=-1 raid=noautodetect net.ifnames=0 random.trust_cpu=on userrtm.lab=1 anylab.mode=$mode" \
        > "$mode.log" 2>&1
    grep -ao 'LAB_[A-Z_0-9]*.*' "$mode.log" | tr -d '\r'
    grep -aq "LAB_PASS $mode" "$mode.log"
    if grep -aq 'LAB_FAIL' "$mode.log"; then exit 1; fi
}
boot source old
boot target clean
boot source source
boot target destination
boot target reboot
