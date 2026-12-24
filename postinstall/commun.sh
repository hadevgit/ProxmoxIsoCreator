# shellcheck shell=bash
# Fonctions communes aux modules de post-installation. Chargé par chaque module, jamais lancé seul.
# Variables : SIMULATION=1 affiche les commandes sans rien modifier ; CONFIRME_EFFACEMENT=<nom du nœud> autorise l'effacement.
set -Eeuo pipefail
export LC_ALL=C.UTF-8 DEBIAN_FRONTEND=noninteractive
ICI=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
CONF=${PIB_CONF:-$ICI/noeud.conf}
SIMULATION=${SIMULATION:-0}
[ -r "$CONF" ] || { echo "Configuration absente : $CONF" >&2; exit 1; }
# shellcheck source=/dev/null
. "$CONF"

info()   { echo "[$NOEUD] $*"; }
avis()   { echo "[$NOEUD] ATTENTION : $*" >&2; }
erreur() { echo "[$NOEUD] ERREUR : $*" >&2; exit 1; }
trap 'echo "[$NOEUD] ERREUR : ligne $LINENO : $BASH_COMMAND" >&2' ERR
simule() { [ "$SIMULATION" = 1 ]; }
# Exécute une commande qui modifie le système, ou l'affiche seulement en simulation
x() { printf '[%s] + ' "$NOEUD"; printf '%q ' "$@"; echo; simule || "$@"; }
premier() { [ "$NOEUD" = "$PREMIER" ]; }
en_cluster() { [ -e /etc/pve/corosync.conf ]; }
# Lit un champ d'un objet JSON sur l'entrée standard (Perl et son module JSON sont toujours présents sur Proxmox VE)
champ() { perl -MJSON -0777 -ne 'my $v=decode_json($_)->{$ARGV0}; print $v if defined $v; BEGIN{$ARGV0=shift @ARGV}' "$1"; }
stockage_existe() { simule && return 1; pvesm status 2>/dev/null | awk 'NR>1{print $1}' | grep -xF -- "$1" >/dev/null || grep -E "^[a-z]+: $1\$" /etc/pve/storage.cfg >/dev/null 2>&1; }

verifier_noeud() {
  simule && return 0
  [ "$(id -u)" = 0 ] || erreur "à lancer en root"
  command -v pveversion >/dev/null || erreur "cette machine n'est pas un serveur Proxmox VE"
  [ "$(hostname)" = "$NOEUD" ] || erreur "configuration prévue pour $NOEUD, mais cette machine s'appelle $(hostname)"
}

# « sda », « nvme0n1 » ou « serie:XXXX » -> /dev/...
disque() {
  local ref=$1 trouves
  if simule; then echo "/dev/${ref#serie:}"; return; fi
  if [[ $ref == serie:* ]]; then
    trouves=$(lsblk -dnpo NAME,SERIAL | awk -v s="${ref#serie:}" '$2 == s {print $1}')
    [ "$(grep -c . <<<"$trouves")" = 1 ] || { echo "numéro de série ${ref#serie:} : aucun disque, ou plusieurs" >&2; return 1; }
    echo "$trouves"
  else
    [ -b "/dev/$ref" ] || { echo "disque /dev/$ref introuvable" >&2; return 1; }
    echo "/dev/$ref"
  fi
}

# Refuse tout disque monté, déjà utilisé (LVM, ZFS, RAID, Ceph) ou contenant des partitions.
# Ces modules n'effacent jamais un disque qui contient quelque chose : c'est à l'administrateur de le vider.
disque_vierge() {
  simule && return 0
  local d=$1 contenu
  [ "$(lsblk -dno TYPE "$d")" = disk ] || erreur "$d n'est pas un disque entier"
  contenu=$(lsblk -nro TYPE,FSTYPE "$d" | awk '$1 != "disk" || $2 != ""')
  if [ -n "$contenu" ]; then
    lsblk -o NAME,SIZE,TYPE,FSTYPE,LABEL,MOUNTPOINT "$d" >&2
    erreur "$d n'est pas vide. Vérifiez son contenu, puis, si vous êtes sûr, videz-le vous-même : wipefs -a sur ses partitions et sur $d"
  fi
}

confirmer_effacement() {     # $1 = usage, puis la liste des disques
  local usage=$1 rep; shift
  info "Disques qui vont être utilisés pour $usage :"
  simule || lsblk -dno NAME,SIZE,MODEL,SERIAL "$@"
  simule && return 0
  if [ "${CONFIRME_EFFACEMENT:-}" = "$NOEUD" ]; then return 0; fi
  [ -t 0 ] || erreur "confirmation nécessaire : relancez avec CONFIRME_EFFACEMENT=$NOEUD"
  read -rp "Tapez le nom du nœud ($NOEUD) pour confirmer : " rep
  [ "$rep" = "$NOEUD" ] || erreur "abandon, rien n'a été modifié"
}

verifier_noeud
