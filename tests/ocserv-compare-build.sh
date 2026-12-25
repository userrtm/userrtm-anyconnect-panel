#!/usr/bin/env bash
# Build the published upstream archives on disposable GitHub-hosted VMs only.
set -euo pipefail
[[ "$RUNNER_ENVIRONMENT" == github-hosted && "$GITHUB_ACTIONS" == true ]]
version=$1
case "$version" in
  1.3.0) digest=5c562c3ea1032065ef43d6075e5722f94ce6a7a780d6a2b4c6d54c1ce3921965 ;;
  1.5.0) digest=42ced08958b9576ab134fcb7bdc7f8df5e13214fd147855f99021fedcf0eedbe ;;
  1.6.1) digest=a4d9952852e6db7b2607af9187d34ce5559a4bf21873826a876a1c71ba6fa2af ;;
  *) exit 2 ;;
esac
prefix=/opt/ocserv-lab-$version
mkdir -p "$RUNNER_TEMP/source"
cd "$RUNNER_TEMP/source"
curl -qfsSL --proto '=https' --proto-redir '=https' --retry 2 --max-time 60 \
  "https://www.infradead.org/ocserv/download/ocserv-$version.tar.xz" -o release.tar.xz ||
curl -qfsSL --proto '=https' --proto-redir '=https' --retry 2 --max-time 60 \
  "https://archive.ubuntu.com/ubuntu/pool/universe/o/ocserv/ocserv_${version}.orig.tar.xz" -o release.tar.xz
echo "$digest  release.tar.xz" | sha256sum --check
tar -xJf release.tar.xz --strip-components=1
sudo install -d -m 755 -o "$(id -un)" -g "$(id -gn)" "$prefix"
if [[ -f meson.build ]]; then
    meson setup build --prefix="$prefix" --buildtype=release --wrap-mode=nodownload
    meson compile -C build -j 3
    meson install -C build
else
    ./configure --prefix="$prefix"
    make -j3
    make install
fi
