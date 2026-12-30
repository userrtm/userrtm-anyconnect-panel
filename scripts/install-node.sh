#!/usr/bin/env bash
set -Eeuo pipefail

SCRIPTS="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
NODE_CONFIG=/etc/ocserv-node/node.json
AGENT=/usr/local/sbin/any-node
node_units=(ocserv.service ocserv.socket)

# Only mask inactive units for the package transaction. Reject an existing
# administrator mask or an active listener before consuming a setup code.
check_idle() {
  local unit=$1 state
  state="$(systemctl show -p LoadState -p ActiveState "$unit")"
  if ! grep -Eq '^LoadState=(loaded|not-found)$' <<<"$state" ||
     ! grep -Eq '^ActiveState=(inactive|failed)$' <<<"$state"; then
    echo "Cannot safely install while $unit is running, masked or unavailable. Check its state first." >&2
    exit 1
  fi
}

# The conversion coordinator sources these functions for an already
# authenticated registration. Sourcing alone never enrolls or starts a VPN.
register_node() {
if [[ ! -x "$AGENT" ]]; then
  for unit in "${node_units[@]}"; do check_idle "$unit"; done
  FRESH_NODE=1
  if [[ -f "$NODE_CONFIG" ]]; then
    # Enrollment committed the key before package installation. Verify the
    # original origin and recheck local ports without exchanging the code twice.
    retry="$(/usr/bin/python3 -I - "$SCRIPTS" "$NODE_CONFIG" "${1:-}" <<'PY'
import json, runpy, subprocess, sys
from pathlib import Path
scripts, config, origin = sys.argv[1:]
agent = runpy.run_path(str(Path(scripts) / 'node-agent.py'))
try:
    saved = json.loads(Path(config).read_bytes())
    if agent['panel_origin'](origin or saved['panel']) != saved['panel']:
        raise ValueError('This VPS is already linked to a different panel.')
    if (not agent['KEY'].fullmatch(saved['key']) or not agent['NAME'].fullmatch(saved['host'])
            or type(saved['port']) is not int or not 1 <= saved['port'] <= 65535 or saved['port'] == 80):
        raise ValueError('Check the existing node registration.')
    check = runpy.run_path(str(Path(scripts) / 'install-preflight.py'))
    check['check_node'](saved['host'], saved['port'])
    if saved.get('staged') and saved.get('reenroll'):
        if not origin:
            raise ValueError('Retry with the panel URL and a new setup code.')
        print('reenroll')
    else:
        print('resume')
except (KeyError, OSError, TypeError, ValueError, subprocess.SubprocessError) as error:
    sys.exit(f'Node installation preflight: {error}')
PY
)"
    if [[ "$retry" == resume ]]; then
      echo "Resuming installation with the previously registered node."
      set --
    fi
  fi
fi

echo "[1/4] Checking node registration, DNS and VPN ports..."
/usr/bin/python3 -I "$SCRIPTS/node-agent.py" enroll --preflight "$@"
}

install_node_packages() {
  export DEBIAN_FRONTEND=noninteractive NEEDRESTART_MODE=l
  apt-get -o Acquire::Retries=3 -o Acquire::ForceIPv4=true update
  packages=(ocserv certbot iptables iproute2 ca-certificates openssl python3-cryptography)
  apt-get --simulate --no-remove install "${packages[@]}"
  # Never persist temporary masks across a reboot. Even a partially completed
  # mask, interrupted apt process or failed unmask must clean up both units.
  masks=()
  disable_after=()
  release_masks() {
    local unit failed=0
    for unit in "${masks[@]}"; do
      if ! systemctl unmask --runtime "$unit"; then
        echo "Could not remove the temporary mask for $unit. Check it before retrying." >&2
        failed=1
      fi
    done
    # A partially configured package can enable a default listener. Preserve
    # existing startup choices and undo only newly introduced enablement.
    for unit in "${disable_after[@]}"; do
      if systemctl is-enabled --quiet "$unit"; then
        systemctl disable "$unit" || failed=1
      fi
    done
    return "$failed"
  }
  trap 'release_masks' EXIT
  trap 'exit 129' HUP
  trap 'exit 130' INT
  trap 'exit 143' TERM
  for unit in "${node_units[@]}"; do
    check_idle "$unit"
    if ! systemctl is-enabled --quiet "$unit"; then disable_after+=("$unit"); fi
    masks+=("$unit")
    systemctl mask --runtime "$unit"
    [[ "$(systemctl show -p LoadState --value "$unit")" == masked ]] || {
      echo "The temporary mask for $unit could not be verified." >&2
      exit 1
    }
  done
  apt-get install -y --no-remove "${packages[@]}"
  release_masks
  trap - EXIT HUP INT TERM
}

install_node_units() {
/usr/bin/python3 -I "$SCRIPTS/../update_panel.py" --node-local "$SCRIPTS/.."
for program in any-node ocserv-nat ocserv-panel-traffic ocserv-node-connectivity; do
  ln -sfnT "/usr/local/lib/userrtm-node/current/$program" "/usr/local/sbin/$program"
done
# Reload only the node's active direct certificate, leaving unrelated lineages
# (including the separate tunnel hook) and stopped services alone.
install -d -m 0755 /etc/letsencrypt/renewal-hooks/deploy
node_hook=/etc/letsencrypt/renewal-hooks/deploy/userrtm-ocserv-node
if [[ ! -e "$node_hook" && ! -L "$node_hook" ]]; then
  cat > "$node_hook" <<'HOOK'
#!/bin/sh
set -eu
[ -n "${RENEWED_LINEAGE:-}" ] || exit 0
[ "$RENEWED_LINEAGE" = "/etc/letsencrypt/live/$(/usr/bin/python3 -I -c 'import json; print(json.load(open("/etc/ocserv-node/node.json"))["host"])')" ] || exit 0
grep -Fqx "server-cert = $RENEWED_LINEAGE/fullchain.pem" /etc/ocserv/ocserv.conf || exit 0
systemctl is-active --quiet ocserv.service || exit 0
ocserv -t -c /etc/ocserv/ocserv.conf
systemctl kill --kill-who=main --signal=HUP ocserv.service
systemctl is-active --quiet ocserv.service
HOOK
  chmod 0755 "$node_hook"
fi
install -d -m 0755 /etc/systemd/system/ocserv.service.d
cat > /etc/systemd/system/ocserv.service.d/userrtm-node.conf <<'UNIT'
[Unit]
Requires=ocserv-nat.service
After=ocserv-nat.service
[Service]
ExecStartPre=/usr/local/sbin/any-node prepare
UNIT
install -d -m 0755 /etc/sysctl.d
echo 'net.ipv4.ip_forward=1' > /etc/sysctl.d/99-ocserv-node.conf
sysctl -q -p /etc/sysctl.d/99-ocserv-node.conf

cat > /etc/systemd/system/ocserv-nat.service <<'UNIT'
[Unit]
Description=Network rules for the managed ocserv node
Wants=network-online.target
After=network-online.target
[Service]
Type=oneshot
RemainAfterExit=yes
ExecStart=/usr/local/sbin/ocserv-nat
UNIT

cat > /etc/systemd/system/userrtm-node-sync.service <<'UNIT'
[Unit]
Description=Synchronize managed VPN accounts with the main panel
Wants=network-online.target
After=network-online.target
[Service]
Type=oneshot
ExecStart=/usr/local/sbin/any-node sync
TimeoutStartSec=40
UMask=0077
UNIT

cat > /etc/systemd/system/userrtm-node-update.service <<'UNIT'
[Unit]
Description=Update the managed VPN node from the official release
Wants=network-online.target
After=network-online.target
[Service]
Type=oneshot
ExecStart=/usr/bin/python3 -I /usr/local/lib/userrtm-node/current/update_panel.py --node-online
TimeoutStartSec=120
UMask=0077
UNIT

cat > /etc/systemd/system/userrtm-node-sync.timer <<'UNIT'
[Unit]
Description=Refresh managed VPN accounts
[Timer]
OnBootSec=5s
OnUnitInactiveSec=15s
AccuracySec=1s
[Install]
WantedBy=timers.target
UNIT

}

if [[ "${BASH_SOURCE[0]}" != "$0" ]]; then return; fi
if [[ $EUID -ne 0 ]] || ! grep -qi ubuntu /etc/os-release; then
  echo "Run this installer as root on Ubuntu."
  exit 1
fi
if [[ -f /opt/ocserv-panel/VERSION || -f /etc/systemd/system/ocserv-panel.service ]]; then
  echo "This VPS already hosts the main panel. Use another VPS for the node."
  exit 1
fi
for tool in /usr/bin/python3 ss flock systemctl sysctl; do
  if ! command -v "$tool" >/dev/null 2>&1; then
    echo "Missing node prerequisite: $tool. Check python3, iproute2, util-linux, systemd and procps before enrollment." >&2
    exit 1
  fi
done
exec 9>/run/userrtm-node-install.lock
flock -n 9 || { echo "A VPN node installation is already running."; exit 1; }

if (( $# > 1 )) || [[ $# == 1 && "$1" != https://* ]]; then
  echo "Usage: --node [HTTPS_PANEL_URL]. Enter the setup code only at the hidden prompt." >&2
  exit 2
fi
if [[ -e /etc/userrtm-tunnel/gateway.json || -e /var/lib/userrtm-roles/active.json ]]; then
  exec /usr/bin/python3 -I "$SCRIPTS/convert-role.py" node "$@"
fi
if [[ ! -f "$NODE_CONFIG" && -f /etc/ocserv/ocserv.conf ]]; then
  echo "An unmanaged ocserv configuration already exists. Use a new VPS for the node."
  exit 1
fi
FRESH_NODE=0

register_node "$@"
echo "[2/4] Installing the VPN node software..."
if [[ ! -x "$AGENT" ]]; then install_node_packages; fi
install_node_units

PORT="$(/usr/bin/python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["port"])' "$NODE_CONFIG")"
if command -v ufw >/dev/null 2>&1 && LC_ALL=C ufw status | grep -q '^Status: active'; then
  ufw allow 80/tcp
  ufw allow "$PORT/tcp"
  ufw allow "$PORT/udp"
fi
systemctl daemon-reload
echo "[3/4] Starting the connection to the panel..."
echo "Applying VPN idle-connection recovery settings..."
if grep -q 'passwd=/run/ocserv-node/ocpasswd' /etc/ocserv/ocserv.conf 2>/dev/null; then
  "$AGENT" repair-transport
fi
"$AGENT" enable-telemetry
systemctl enable --now userrtm-node-sync.timer
systemctl start --no-block userrtm-node-sync.service

echo "[4/4] Point the registered node hostname to this VPS. Open 80/TCP for Let's Encrypt and $PORT/TCP+UDP for VPN at the provider firewall."
echo "For manual TLS setup or retry, use sudo any-node certificate."
if ! grep -q 'passwd=/run/ocserv-node/ocpasswd' /etc/ocserv/ocserv.conf; then
  if [[ "$FRESH_NODE" == 1 ]] && /usr/bin/python3 -I -c 'import json,sys; sys.exit(0 if json.load(open(sys.argv[1])).get("guided") else 1)' "$NODE_CONFIG"; then
    if [[ -t 0 || -s /etc/userrtm-acme-email || -n "${USERRTM_ACME_EMAIL:-}" ]] &&
       /usr/bin/python3 -I "$SCRIPTS/install-preflight.py" node-acme; then
      echo "Requesting the TLS certificate. Enter your contact email if prompted."
      "$AGENT" certificate
      systemctl start --no-block userrtm-node-sync.service
    else
      echo "TLS pending. Check DNS, TCP/80 and the contact email. Retry with sudo any-node certificate."
    fi
  elif [[ -t 0 ]] && read -rp "Request a Let's Encrypt certificate now? [y/N]: " CERT_NOW &&
       [[ "$CERT_NOW" =~ ^[yYeE]$ ]]; then
    "$AGENT" certificate
  fi
fi
echo "Check TLS, VPN and account sync in the panel. For a replacement, verify the new address and confirm the switch there."
