#!/bin/bash
# Dépôts de paquets, puis mises à jour.
. "$(dirname "$0")/commun.sh"
S=/etc/apt/sources.list.d
desactiver() {
  [ -e "$1" ] || return 0
  grep -qi '^Enabled: *no' "$1" || { info "désactive $1"; simule || sed -i -e '/^Enabled:/Id' -e 's/^Types:/Enabled: no\nTypes:/' "$1"; }
}
if [ "$DEPOT" = no-subscription ]; then
  # ceph.sources est réécrit par « pveceph install » si Ceph est demandé
  desactiver $S/pve-enterprise.sources
  if [ -e $S/ceph.sources ] && grep -q enterprise.proxmox.com $S/ceph.sources; then desactiver $S/ceph.sources; fi
  F=$S/proxmox.sources
  T="Types: deb
URIs: http://download.proxmox.com/debian/pve
Suites: $SUITE
Components: pve-no-subscription
Signed-By: /usr/share/keyrings/proxmox-archive-keyring.gpg"
  info "écrit $F"; simule || printf '%s\n' "$T" > "$F"
fi
# Error-Mode=any : sans cela, apt ignore un dépôt injoignable
x apt-get -q -o APT::Update::Error-Mode=any -o Acquire::Retries=3 update
if [ "$MISES_A_JOUR" = 1 ]; then
  x apt-get -q -y -o Dpkg::Options::=--force-confold dist-upgrade
  if ! simule; then
    recent=$(find /boot -name 'vmlinuz-*-pve' -printf '%f\n' | sort -V | tail -1)
    [ "$recent" = "vmlinuz-$(uname -r)" ] || avis "nouveau noyau ${recent#vmlinuz-} installé : redémarrez ce nœud quand vous le pourrez"
  fi
fi
