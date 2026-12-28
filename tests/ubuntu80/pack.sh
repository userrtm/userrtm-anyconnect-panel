#!/bin/bash
# Non-root host. Build an ext4 test payload containing only the runtime paths.
set -Eeuo pipefail
umask 077
here=$(cd "$(dirname "$0")" && pwd)
[[ "$#" == 4 && $EUID -ne 0 ]] || { echo "usage: bash pack.sh old-dir new-dir jammy-engine.tar.gz data.raw" >&2; exit 2; }
[[ ! -e "$4" && ! -L "$4" && -f "$3" ]]
[[ $(cat "$1/VERSION") == 1.8.79 && $(cat "$2/VERSION") == 1.8.80 ]]
[[ $(sha256sum <"$3" | cut -d' ' -f1) == d6c931fd8ce1b4f2fad8fd786f2c746f5202b0cb1d5be7bac8f136149d0a1a0f ]]
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
base=$tmp/data
mkdir "$base"
bundle() (
    umask 022
    local src=$1 name=$2 engine=$3
    mkdir -p "$base/$name/offline"
    tar -C "$src" --exclude='__pycache__' --exclude='*.pyc' -cf - \
        VERSION app.py helper install.sh requirements.txt scripts static templates update_panel.py |
        tar -C "$base/$name" -xf -
    [[ -z $(find "$base/$name" -type l -print -quit) ]]
    cp "$engine" "$base/$name/offline/ocserv-1.6.1-ubuntu22-amd64-lab.tar.gz"
    tar -czf "$base/$name.tar.gz" --owner=0 --group=0 -C "$base" "$name"
)
bundle "$1" old "$3"
bundle "$2" new "$3"
cp "$here"/{run.sh,trials.sh,migration.py} "$base/"
tar -cf "$tmp/data.tar" --owner=0 --group=0 -C "$base" .
truncate -s 112M "$tmp/image"
mke2fs -q -F -m 0 -t ext4 -O '^orphan_file' -d "$tmp/data.tar" "$tmp/image"
( set -o noclobber; cat "$tmp/image" > "$4" )
