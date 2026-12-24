#!/bin/bash
# VLAN des machines virtuelles : une zone SDN par pont, un réseau nommé par VLAN. Choisissables par leur nom dans l'interface web.
. "$(dirname "$0")/commun.sh"
premier || exit 0
[ "${#VLANS_VM[@]}" -gt 0 ] || { info "aucun VLAN de VM"; exit 0; }
existe() { ! simule && pvesh get "$1" --output-format json >/dev/null 2>&1; }
for v in "${VLANS_VM[@]}"; do
  IFS='|' read -r id pont nom <<<"$v"
  zone=vlan${pont#vmbr}
  existe "/cluster/sdn/zones/$zone" || x pvesh create /cluster/sdn/zones --type vlan --zone "$zone" --bridge "$pont"
  existe "/cluster/sdn/vnets/vm$id" || x pvesh create /cluster/sdn/vnets --vnet "vm$id" --zone "$zone" --tag "$id" --alias "$nom"
done
x pvesh set /cluster/sdn
