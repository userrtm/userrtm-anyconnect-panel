#!/bin/bash
[[ "${BASH_SOURCE[0]}" == /lab/data/trials.sh && $0 == /lab/data/run.sh && -f /lab/ready && -b /dev/vda && -b /dev/vdc ]] || exit 1
grep -qw 'userrtm.lab=1' /proc/cmdline || exit 1
test -b /dev/vdc
umask 077
mkdir /run/move
mount -t ext4 -o nosuid,nodev,noexec /dev/vdc /run/move
umask 022
case "$mode" in
  source)
    check "$old"
    connect
    before=$(systemctl show -p MainPID --value ocserv)
    echo "LAB_UPGRADE_BEGIN $old $new"
    install_panel new >> /lab/install.log 2>&1
    grep 'Existing panel updated.' /lab/install.log
    check "$new"
    [[ "$before" == "$(systemctl show -p MainPID --value ocserv)" ]]
    kill -0 "$vpn"
    ip link show labtun >/dev/null
    ! grep -qi 'reconnect' /run/lab-client.log || false
    test -s /var/lib/ocserv-panel/backups/userrtm-panel-pre-update-*.zip
    echo 'LAB_UPDATE_OK ocserv-pid-stable openconnect-up backup-present'
    disconnect
    python3 -I /lab/data/migration.py export
    ;;
  destination)
    test ! -s /etc/ocserv/ocpasswd
    test ! -e /etc/wireguard/userrtm-hub.conf
    python3 -I /lab/data/migration.py import
    test -s /etc/wireguard/userrtm-hub.conf
    systemctl enable --now wg-quick@userrtm-hub
    sha256sum /etc/ocserv/{ocserv.conf,ocpasswd,config-per-user/fixture} /etc/ocserv-panel/{tls/*.pem,users.json,secret_key,api-token,tunnel-hub.json} \
        /var/lib/ocserv-panel/network.json /etc/wireguard/userrtm-hub.conf > /lab/checksums
    check "$new"
    connect
    disconnect
    echo "LAB_NEW_VPS_LOGIN_OK"
    ;;
  reboot)
    check "$new"
    connect
    disconnect
    echo "LAB_REBOOT_POST_RESTORE_OK"
    ;;
  *) echo "Unsupported lab mode" >&2; false ;;
esac
sync
umount /run/move
