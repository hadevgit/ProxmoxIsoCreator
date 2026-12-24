#!/bin/bash
# Contrôles en lecture seule avant toute modification.
. "$(dirname "$0")/commun.sh"
simule && { info "simulation : contrôles matériels ignorés"; exit 0; }
v=$(pveversion | sed -n 's#^pve-manager/\([0-9]*\)\..*#\1#p')
info "$(pveversion)"
[ "$v" = "$PVE_MAJEURE" ] || erreur "Proxmox VE $PVE_MAJEURE attendu, version $v installée"
[ "$(timedatectl show -p NTPSynchronized --value 2>/dev/null)" = yes ] || avis "horloge pas encore synchronisée (important pour Ceph et le cluster)"
for h in "${AUTRES_IP[@]}"; do ping -c1 -W2 "$h" >/dev/null || erreur "nœud $h injoignable"; done
[ -z "$PASSERELLE" ] || ping -c1 -W2 "$PASSERELLE" >/dev/null || avis "la passerelle $PASSERELLE ne répond pas au ping"
for d in "${DISQUES_DONNEES[@]}" "${DISQUES_OSD[@]}" ${OSD_DB:+"$OSD_DB"}; do p=$(disque "$d") || erreur "disque $d"; info "disque $d = $p ($(lsblk -dno SIZE "$p" | tr -d ' '))"; done
[ ! -e /var/run/reboot-required ] || avis "un redémarrage est en attente"
info "contrôles réussis"
