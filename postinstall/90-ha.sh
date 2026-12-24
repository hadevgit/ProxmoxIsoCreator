#!/bin/bash
# Haute disponibilité et réplication ZFS des VM existantes. À relancer après la création des VM.
. "$(dirname "$0")/commun.sh"
[ -n "$CLUSTER" ] || { info "pas de cluster"; exit 0; }
invite_existe() { simule || compgen -G "/etc/pve/nodes/*/*/$1.conf" >/dev/null; }
if premier; then
  for h in "${HA[@]}"; do
    IFS='|' read -r sid noeuds <<<"$h"
    invite_existe "${sid#*:}" || { avis "$sid n'existe pas encore : relancez cette étape après sa création"; continue; }
    if ! simule && ha-manager config | grep -xF "$sid" >/dev/null; then info "$sid déjà en haute disponibilité"; else x ha-manager add "$sid" --state started; fi
    [ -n "$noeuds" ] || continue
    regle="pib-${sid/:/}"
    if ! simule && ha-manager rules list 2>/dev/null | grep -F "$regle" >/dev/null; then info "règle $regle déjà présente"; else
      x ha-manager rules add node-affinity "$regle" --resources "$sid" --nodes "$noeuds"; fi
  done
fi
# Une réplication se crée depuis le nœud qui héberge la VM
for r in "${REPLICATIONS[@]}"; do
  IFS='|' read -r vm cible horaire num <<<"$r"
  if simule; then premier || continue
  else
    invite_existe "$vm" || { premier && avis "VM $vm absente : relancez cette étape après sa création"; continue; }
    compgen -G "/etc/pve/nodes/$NOEUD/*/$vm.conf" >/dev/null || continue
    [ "$cible" != "$NOEUD" ] || { avis "la VM $vm est déjà sur $cible"; continue; }
    pvesr list | awk 'NR>1{print $1}' | grep -xF "$vm-$num" >/dev/null && { info "réplication $vm-$num déjà présente"; continue; }
  fi
  x pvesr create-local-job "$vm-$num" "$cible" --schedule "$horaire"
done
