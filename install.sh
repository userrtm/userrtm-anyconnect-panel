#!/usr/bin/env bash
set -Eeuo pipefail

REPO="userrtm/userrtm-anyconnect-panel"
BRANCH="${USERRTM_INSTALL_REF:-main}"
[[ "$BRANCH" =~ ^[A-Za-z0-9._-]+$ ]] || { echo "Invalid update branch."; exit 1; }

if [[ $EUID -ne 0 ]]; then
  echo "Run as root, then execute: bash <(curl -fsSL https://raw.githubusercontent.com/${REPO}/${BRANCH}/install.sh)"
  exit 1
fi

command -v curl >/dev/null 2>&1 || { echo "curl is required."; exit 1; }
command -v tar >/dev/null 2>&1 || { echo "tar is required."; exit 1; }

TMP_DIR="$(mktemp -d -t ocserv-panel.XXXXXX)"
cleanup() { rm -rf "$TMP_DIR"; }
trap cleanup EXIT

if [[ "$BRANCH" =~ ^[0-9a-f]{40}$ ]]; then
  ARCHIVE_URL="https://codeload.github.com/${REPO}/tar.gz/${BRANCH}"
elif [[ "$BRANCH" =~ ^v[0-9]+\.[0-9]+\.[0-9]+$ ]]; then
  ARCHIVE_URL="https://codeload.github.com/${REPO}/tar.gz/refs/tags/${BRANCH}"
else
  ARCHIVE_URL="https://github.com/${REPO}/archive/refs/heads/${BRANCH}.tar.gz"
fi
echo "Downloading UserrTM AnyConnect panel installer..."
curl -fL --retry 3 --connect-timeout 20 "$ARCHIVE_URL" | tar -xz -C "$TMP_DIR" --strip-components=1

if [[ ! -f "$TMP_DIR/scripts/install-core.sh" ]]; then
  echo "Installer files are missing from the downloaded repository."
  exit 1
fi
if [[ "$BRANCH" =~ ^v[0-9]+\.[0-9]+\.[0-9]+$ ]] && [[ "v$(cat "$TMP_DIR/VERSION")" != "$BRANCH" ]]; then
  echo "The downloaded package does not match the requested release." >&2
  exit 1
fi
if [[ "${1:-}" == --adguard-source || "${1:-}" == --adguard-exit || "${1:-}" == --youtube-source || "${1:-}" == --youtube-exit ]]; then
  for component in install-youtube.sh youtube-agent.py yt_network.py yt_exit.py tiran-dns.py; do
    [[ -s "$TMP_DIR/scripts/$component" ]] || { echo "Missing AdGuard component: $component" >&2; exit 1; }
  done
  bash -n "$TMP_DIR/scripts/install-youtube.sh"
  /usr/bin/python3 -I -m py_compile "$TMP_DIR"/scripts/{youtube-agent,yt_network,yt_exit,tiran-dns}.py
fi
bash "$TMP_DIR/scripts/install-core.sh" "$@"
