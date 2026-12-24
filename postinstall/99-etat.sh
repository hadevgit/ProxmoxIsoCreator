#!/bin/bash
# État du nœud, en lecture seule.
. "$(dirname "$0")/commun.sh"
simule && exit 0
t() { echo; echo "--- $1"; shift; "$@" 2>&1 || true; }
t "Version" pveversion
t "Adresses" ip -br addr
t "Disques" lsblk -o NAME,SIZE,TYPE,FSTYPE,MOUNTPOINT
t "Stockages" pvesm status
if en_cluster; then t "Cluster" pvecm status; fi
if [ -e /etc/pve/ceph.conf ]; then t "Ceph" ceph -s; fi
if command -v zpool >/dev/null; then t "ZFS" zpool status -x; fi
t "Services en échec" systemctl --failed --no-legend
