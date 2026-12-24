#!/bin/bash
# Inventaire matériel en lecture seule : disques et cartes réseau, au format JSON.
# À lancer sur le futur serveur (Debian/Ubuntu live, SystemRescue ou Proxmox), en root de préférence :
#   bash inventaire.sh > pve01.json
set -euo pipefail
command -v lsblk >/dev/null && command -v udevadm >/dev/null || { echo "lsblk et udevadm sont nécessaires" >&2; exit 1; }

json() { printf '%s' "${1:-}" | tr -d '\000-\037' | sed 's/\\/\\\\/g; s/"/\\"/g'; }
prop() { sed -n "s/^$2=//p" <<<"$1" | head -1; }

printf '{"format":1,"hote":"%s","disques":[' "$(json "$(uname -n)")"
sep=
for d in /sys/block/*; do
  nom=${d##*/}
  case $nom in loop*|ram*|zram*|dm-*|md*|sr*|fd*|zd*|nbd*|rbd*) continue ;; esac
  [ "$(cat "$d/size")" -gt 0 ] || continue
  P=$(udevadm info --query=property --name="/dev/$nom" 2>/dev/null || true)
  serie=$(lsblk -dno SERIAL "/dev/$nom" 2>/dev/null | sed 's/^ *//; s/ *$//' || true)
  tran=$(lsblk -dno TRAN "/dev/$nom" 2>/dev/null | tr -d ' ' || true)
  parts=$(lsblk -no TYPE "/dev/$nom" 2>/dev/null | grep -cv '^disk' || true)
  monte=$(lsblk -no MOUNTPOINT "/dev/$nom" 2>/dev/null | grep -c . || true)
  printf '%s{"nom":"%s","taille":%s,"rotatif":%s,"transport":"%s","modele":"%s","serie":"%s","partitions":%s,"monte":%s,"udev":{' \
    "$sep" "$nom" "$(( $(cat "$d/size") * 512 ))" "$([ "$(cat "$d/queue/rotational")" = 1 ] && echo true || echo false)" \
    "$(json "$tran")" "$(json "$(prop "$P" ID_MODEL)")" "$(json "$serie")" "$parts" "$([ "$monte" -gt 0 ] && echo true || echo false)"
  s2=
  for c in ID_SERIAL ID_SERIAL_SHORT ID_SCSI_SERIAL ID_WWN ID_PATH ID_MODEL; do
    v=$(prop "$P" "$c"); [ -n "$v" ] || continue
    printf '%s"%s":"%s"' "$s2" "$c" "$(json "$v")"; s2=,
  done
  printf '}}'; sep=,
done
printf '],"cartes":['
sep=
for i in /sys/class/net/*; do
  [ -e "$i/device" ] || continue
  nom=${i##*/}
  mac=$(ip -o -d link show dev "$nom" 2>/dev/null | sed -n 's/.*permaddr \([0-9a-f:]*\).*/\1/p')
  [ -n "$mac" ] || mac=$(cat "$i/address")
  deb=$(cat "$i/speed" 2>/dev/null || true); [[ $deb =~ ^[0-9]+$ ]] || deb=0
  lien=$(cat "$i/carrier" 2>/dev/null || true); [ "$lien" = 1 ] && lien=true || lien=false
  P=$(udevadm info --query=property --path="$i" 2>/dev/null || true)
  printf '%s{"nom":"%s","mac":"%s","debit":%s,"lien":%s,"modele":"%s","sans_fil":%s}' "$sep" "$nom" "$mac" "$deb" "$lien" \
    "$(json "$(prop "$P" ID_MODEL_FROM_DATABASE)")" "$([ -e "$i/wireless" ] && echo true || echo false)"
  sep=,
done
printf ']}\n'
