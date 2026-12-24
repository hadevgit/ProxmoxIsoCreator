#!/bin/bash
# Stockages en réseau (NFS, CIFS, iSCSI, SAN). Une fois par cluster, sur le premier nœud.
. "$(dirname "$0")/commun.sh"
if [ "$ISCSI" = 1 ] && ! simule; then systemctl is-active --quiet iscsid.socket iscsid || x systemctl enable --now iscsid; fi
premier || exit 0
[ "$NB_STOCKAGES" -gt 0 ] || { info "aucun stockage en réseau"; exit 0; }
for i in $(seq "$NB_STOCKAGES"); do
  declare -n s="STOCKAGE_$i"
  id=${s[1]}
  if stockage_existe "$id"; then info "stockage $id déjà présent"; else
    a=("${s[@]}")
    if [ "${s[0]}" = cifs ]; then
      if simule; then a+=(--password '<demandé>'); else
        v="SECRET_${id//[^A-Za-z0-9]/_}"; m=${!v:-}
        [ -n "$m" ] || { [ -t 0 ] || erreur "mot de passe de $id manquant (variable $v)"; read -rsp "Mot de passe de ${s[0]} $id : " m; echo; }
        info "+ pvesm add ${a[*]} --password <masqué>"; pvesm add "${a[@]}" --password "$m"; continue
      fi
    fi
    x pvesm add "${a[@]}"
  fi
done
# LVM partagé au-dessus d'un LUN iSCSI
for l in "${ISCSI_LVM[@]}"; do
  stockage_existe "$l-lvm" && { info "stockage $l-lvm déjà présent"; continue; }
  if simule; then x pvesm add lvm "$l-lvm" --vgname "vg-$l" --base "<LUN de $l>" --shared 1 --content images,rootdir; continue; fi
  sleep 3; mapfile -t luns < <(pvesm list "$l" --content images | awk 'NR>1{print $1}')
  if [ ${#luns[@]} != 1 ]; then avis "$l : ${#luns[@]} LUN visibles, un seul attendu. Créez le LVM depuis l'interface web (Centre de données, Stockage)"; continue; fi
  # Comme pour les disques locaux : un LUN qui contient quelque chose est refusé
  lun=$(pvesm path "${luns[0]}") || erreur "LUN ${luns[0]} illisible"
  [ -b "$lun" ] || erreur "$lun n'est pas un disque"
  code=0; contenu=$(blkid -p "$lun") || code=$?      # 2 = aucune signature trouvée
  [ $code = 2 ] || erreur "le LUN ${luns[0]} n'est pas vide (${contenu:-lecture impossible}). Vérifiez son contenu et videz-le vous-même si vous êtes sûr"
  if [ "${CONFIRME_EFFACEMENT:-}" != "$NOEUD" ]; then
    [ -t 0 ] || erreur "confirmation nécessaire pour écrire sur le LUN ${luns[0]}"
    read -rp "Le LUN ${luns[0]} va recevoir un groupe LVM. Tapez $NOEUD pour confirmer : " rep; [ "$rep" = "$NOEUD" ] || erreur "abandon"
  fi
  x pvesm add lvm "$l-lvm" --vgname "vg-$l" --base "${luns[0]}" --shared 1 --content images,rootdir
done
