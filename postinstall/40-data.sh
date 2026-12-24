#!/bin/bash
# Stockage local des VM sur les disques de données (ZFS, LVM-thin ou dossier).
. "$(dirname "$0")/common.sh"
[ "$DONNEES_TYPE" != aucun ] && [ "${#DISQUES_DONNEES[@]}" -gt 0 ] || { info "pas de disque de données"; exit 0; }
if ! simule; then
  case $DONNEES_TYPE in
    zfs) zpool list -H -o name | grep -xF -- "$DONNEES_NOM" >/dev/null && { info "pool $DONNEES_NOM déjà présent"; exit 0; } ;;
    lvmthin) vgs --noheadings -o vg_name | tr -d ' ' | grep -xF -- "$DONNEES_NOM" >/dev/null && { info "groupe $DONNEES_NOM déjà présent"; exit 0; } ;;
    *) [ -e "/mnt/pve/$DONNEES_NOM" ] && { info "dossier $DONNEES_NOM déjà présent"; exit 0; } ;;
  esac
fi
L=(); for d in "${DISQUES_DONNEES[@]}"; do p=$(disque "$d") || erreur "disque $d"; disque_vierge "$p"; L+=("$p"); done
confirmer_effacement "le stockage $DONNEES_NOM" "${L[@]}"
# Le vrai nom, pas « localhost » : Proxmox l'inscrit tel quel dans la liste des nœuds du stockage
D=/nodes/$NOEUD/disks
case $DONNEES_TYPE in
  zfs) x pvesh create $D/zfs --name "$DONNEES_NOM" --raidlevel "$DONNEES_RAID" --devices "${L[*]}" --ashift 12 --add_storage 1 ;;
  lvmthin) x pvesh create $D/lvmthin --name "$DONNEES_NOM" --device "${L[0]}" --add_storage 1 ;;
  ext4|xfs) x pvesh create $D/directory --name "$DONNEES_NOM" --filesystem "$DONNEES_TYPE" --device "${L[0]}" --add_storage 1 ;;
esac
