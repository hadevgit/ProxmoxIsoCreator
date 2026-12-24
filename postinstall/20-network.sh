#!/bin/bash
# DNS, second pont (vmbr1), VLAN et adresses des nœuds. Retour arrière automatique si la passerelle ne répond plus.
. "$(dirname "$0")/common.sh"
trap '' HUP            # une coupure SSH ne doit pas interrompre le retour arrière
I=/etc/network/interfaces
N=/nodes/$NOEUD/network

carte() {     # adresse MAC -> nom de la carte (la MAC d'usine, même si la carte est dans un agrégat)
  simule && { echo "nic_${1//:/}"; return; }
  local i m
  for i in /sys/class/net/*; do
    [ -e "$i/device" ] || continue
    m=$(ip -o -d link show dev "${i##*/}" | sed -n 's/.*permaddr \([0-9a-f:]*\).*/\1/p')
    [ "${m:-$(cat "$i/address")}" = "$1" ] && { echo "${i##*/}"; return; }
  done
  echo "aucune carte avec l'adresse MAC $1" >&2; return 1
}
interface() {   # crée ou met à jour une interface dans la configuration en attente de Proxmox
  local nom=$1; shift
  if ! simule && pvesh get "$N/$nom" --output-format json >/dev/null 2>&1; then x pvesh set "$N/$nom" "$@"; else x pvesh create "$N" --iface "$nom" "$@"; fi
}

if [ "${#DNS[@]}" -gt 0 ]; then
  a=(); i=1; for d in "${DNS[@]}"; do a+=("--dns$i" "$d"); i=$((i + 1)); done
  x pvesh set /nodes/$NOEUD/dns --search "$DOMAINE" "${a[@]}"
fi
if [ "${#CARTES2[@]}" = 0 ] && [ "${#VLANS_HOTE[@]}" = 0 ] && [ "$VLAN_AWARE" = 0 ]; then info "aucun réseau supplémentaire"; exit 0; fi
if ! simule; then
  [ ! -e $I.new ] || erreur "des changements réseau sont déjà en attente (interface web, Réseau) : appliquez-les ou annulez-les d'abord"
  cp -p $I "$ICI/interfaces.avant"
  # Un arrêt avant l'application ne laisse pas de changements à moitié préparés
  EN_ATTENTE=1; trap '[ "$EN_ATTENTE" = 0 ] || rm -f $I.new' EXIT
fi

# vmbr0 accepte les VLAN ; ses réglages actuels sont repris à l'identique
if [ "$VLAN_AWARE" = 1 ]; then
  if simule; then x pvesh set "$N/vmbr0" --type bridge --bridge_vlan_aware 1 --autostart 1 "(réglages actuels conservés)"; else
    J=$(pvesh get "$N/vmbr0" --output-format json)
    if [ "$(champ bridge_vlan_aware <<<"$J")" = 1 ]; then info "vmbr0 accepte déjà les VLAN"; else
      a=(--type bridge --bridge_vlan_aware 1 --autostart 1)
      for c in cidr gateway cidr6 gateway6 bridge_ports mtu comments; do v=$(champ $c <<<"$J"); [ -z "$v" ] || a+=("--$c" "$v"); done
      x pvesh set "$N/vmbr0" "${a[@]}"
    fi
  fi
fi

if [ "${#CARTES2[@]}" -gt 0 ]; then
  mtu=(); [ "$MTU2" = 1500 ] || mtu=(--mtu "$MTU2")
  noms=(); for m in "${CARTES2[@]}"; do c=$(carte "$m") || erreur "second réseau"; noms+=("$c"); [ ${#mtu[@]} = 0 ] || interface "$c" --type eth "${mtu[@]}"; done
  port=${noms[0]}
  if [ "$AGREGATION2" != aucune ]; then
    port=bond1; a=(--type bond --slaves "${noms[*]}" --bond_mode "$AGREGATION2" --autostart 1 "${mtu[@]}")
    case $AGREGATION2 in 802.3ad|balance-xor) a+=(--bond_xmit_hash_policy "$HACHAGE") ;; active-backup) a+=(--bond-primary "${noms[0]}") ;; esac
    interface bond1 "${a[@]}"
  fi
  a=(--type bridge --bridge_ports "$port" --bridge_vlan_aware 1 --autostart 1 "${mtu[@]}")
  [ -z "$CIDR_VMBR1" ] || a+=(--cidr "$CIDR_VMBR1")
  interface vmbr1 "${a[@]}"
fi
for v in "${VLANS_HOTE[@]}"; do
  IFS='|' read -r id pont cidr nom <<<"$v"
  mtu=(); [ "$pont" = vmbr1 ] && [ "$MTU2" != 1500 ] && mtu=(--mtu "$MTU2")
  interface "$pont.$id" --type vlan --cidr "$cidr" --comments "$nom" --autostart 1 "${mtu[@]}"
done

simule && { x pvesh set $N; exit 0; }
[ -e $I.new ] || { EN_ATTENTE=0; info "réseau déjà conforme"; exit 0; }
diff -u $I $I.new || true

appliquer() {
  local gw avant=0 ok=0 tache etat fin cause
  gw=$(ip route show default | awk '{print $3; exit}')
  if [ -n "$gw" ] && ping -c1 -W2 "$gw" >/dev/null 2>&1; then avant=1; fi
  tache=$(pvesh set $N 2>&1 | grep -o 'UPID:[^ ]*' | tail -1) || true
  for _ in $(seq 60); do       # la tâche Proxmox tourne en arrière-plan : on attend sa fin
    etat=$(pvesh get "/nodes/$NOEUD/tasks/$tache/status" --output-format json 2>/dev/null) || true
    [ "$(champ status <<<"${etat:-{\}}")" = stopped ] && break
    sleep 1
  done
  fin=$(champ exitstatus <<<"${etat:-{\}}"); cause="l'application par Proxmox a échoué (${fin:-pas de réponse}, ${tache:-pas de tâche})"
  [ "$fin" = OK ] && ok=1
  if [ $ok = 1 ] && [ $avant = 1 ]; then
    ok=0; cause="la passerelle $gw ne répond plus"; for _ in $(seq 20); do ping -c1 -W2 "$gw" >/dev/null 2>&1 && { ok=1; break; }; sleep 1; done
  fi
  [ $ok = 1 ] && return 0
  cp -p "$ICI/interfaces.avant" $I; rm -f $I.new; ifreload -a || true
  echo "$cause : ancienne configuration réseau rétablie"
  return 1
}
# Sortie dans un fichier et signaux ignorés : le retour arrière a lieu même si la liaison SSH est coupée
EN_ATTENTE=0
info "+ pvesh set $N (application, retour arrière automatique en cas d'échec)"
trap '' PIPE
if appliquer >"$ICI/reseau.log" 2>&1; then info "réseau appliqué (copie de l'ancienne configuration : $ICI/interfaces.avant)"; else erreur "$(tail -1 "$ICI/reseau.log")"; fi
