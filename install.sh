#!/bin/bash
# Installe ce qu'il faut pour Proxmox ISO Builder sur Debian ou Ubuntu, et la commande « pib ».
# usage : ./install.sh                (demande sudo)
#         ./install.sh --sans-sudo   (tout dans votre dossier personnel, aucun droit particulier)
set -euo pipefail
R=$(cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")" && pwd)
command -v apt-get >/dev/null || { echo "Debian ou Ubuntu attendu (apt-get introuvable)"; exit 1; }
[ "$(dpkg --print-architecture)" = amd64 ] || { echo "L'outil officiel Proxmox n'est fourni ici que pour amd64."; exit 1; }
SANS=0
case ${1:-} in --sans-sudo) SANS=1 ;; "") ;; *) echo "usage : ./install.sh [--sans-sudo]"; exit 1 ;; esac
S=(); [ "$(id -u)" = 0 ] || S=(sudo)
OUTIL=proxmox-auto-install-assistant
PRIVE=/opt/proxmox-iso-builder/outil; BIN=/usr/local/bin
[ $SANS = 0 ] || { S=(); PRIVE=$HOME/.local/share/proxmox-iso-builder/outil; BIN=$HOME/.local/bin; }
libc=$(dpkg-query -W -f '${Version}' libc6)
dpkg --compare-versions "$libc" ge 2.36 || { echo "Système trop ancien : Ubuntu 24.04 ou Debian 12 au minimum."; exit 1; }
case $PRIVE in *[!A-Za-z0-9/._-]*) echo "Chemin non géré : $PRIVE"; exit 1 ;; esac
T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
mkdir -p "$T"/{etc/preferences.d,etc/apt.conf.d,etc/trusted.gpg.d,lists/partial,cache/archives/partial,sys/lists/partial,sys/cache/archives/partial,deb,racine,prive/lib}
: >"$T/status"

if [ $SANS = 1 ]; then
  manque=()
  for c in python3 curl openssl ssh ssh-keygen lsblk udevadm ip; do command -v $c >/dev/null || manque+=("$c"); done
  python3 -c 'import sys; sys.exit(sys.version_info < (3, 11))' 2>/dev/null || manque+=("python3 (3.11 ou plus)")
  [ ${#manque[@]} = 0 ] || { echo "Absents de ce système : ${manque[*]}. Demandez à l'administrateur de les installer, puis relancez."; exit 1; }
  command -v whiptail >/dev/null || echo "whiptail est absent : les questions seront posées en texte simple."
  if [ ! -x /usr/bin/xorriso ]; then
    echo "xorriso : paquets de votre système, dépliés dans $PRIVE."
    A=(-q -o "Dir::State::lists=$T/sys/lists" -o "Dir::Cache=$T/sys/cache")      # listes à part : celles du système ne sont pas modifiables sans sudo
    apt-get "${A[@]}" update
    apt-get "${A[@]}" -s install --no-install-recommends xorriso | sed -n 's/^Inst \([^ ]*\).*/\1/p' >"$T/liste"
    [ -s "$T/liste" ] || { echo "xorriso est introuvable dans les dépôts de ce système."; exit 1; }
    mkdir "$T/xorriso"
    (cd "$T/xorriso" && xargs -a "$T/liste" apt-get "${A[@]}" download)
    for d in "$T"/xorriso/*.deb; do dpkg-deb -x "$d" "$T/prive/xorriso.d"; done
    printf '#!/bin/sh\nLD_LIBRARY_PATH=%s/xorriso.d/usr/lib/x86_64-linux-gnu exec %s/xorriso.d/usr/bin/xorriso "$@"\n' "$PRIVE" "$PRIVE" >"$T/prive/xorriso"
    chmod 755 "$T/prive/xorriso"
  fi
else
  if [ "$(id -u)" != 0 ] && ! sudo -v; then echo "Pas de droits sudo ? Lancez : ./install.sh --sans-sudo"; exit 1; fi
  P=(python3 curl xorriso whiptail openssl openssh-client ca-certificates udev iproute2 util-linux)
  python3 -c 'import sys; sys.exit(sys.version_info < (3, 11))' 2>/dev/null || P+=(python3-tomli)
  echo "Paquets nécessaires : ${P[*]}"
  "${S[@]}" apt-get -q update
  "${S[@]}" env DEBIAN_FRONTEND=noninteractive apt-get -q -y install --no-install-recommends "${P[@]}"
fi

LISTE=/etc/apt/sources.list.d/proxmox-iso-builder.sources
if [ $SANS = 0 ] && command -v $OUTIL >/dev/null && [ ! -e $LISTE ] && [ ! -e "$PRIVE" ]; then
  echo "$OUTIL est déjà installé par ailleurs : conservé."
else
  echo "Installation de $OUTIL depuis le dépôt officiel de Proxmox."
  curl -fsSL https://enterprise.proxmox.com/debian/proxmox-archive-keyring-trixie.gpg -o "$T/pve.gpg"
  echo "136673be77aba35dcce385b28737689ad64fd785a797e57897589aed08db6e45  $T/pve.gpg" | sha256sum -c --quiet - || { echo "Clé du dépôt Proxmox inattendue : arrêt."; exit 1; }
  RECENT=0; if dpkg --compare-versions "$libc" ge 2.39; then RECENT=1; fi
  if [ $RECENT = 1 ] && [ $SANS = 0 ]; then
    K=/usr/share/keyrings/proxmox-archive-keyring.gpg
    [ -e $K ] || "${S[@]}" install -m 644 "$T/pve.gpg" $K
    # Priorité -1 : apt ne prendra JAMAIS un autre paquet dans ce dépôt, votre système n'est pas transformé en Proxmox
    printf 'Package: *\nPin: origin download.proxmox.com\nPin-Priority: -1\n\nPackage: %s\nPin: origin download.proxmox.com\nPin-Priority: 500\n' $OUTIL \
      | "${S[@]}" tee /etc/apt/preferences.d/proxmox-iso-builder >/dev/null
    printf 'Types: deb\nURIs: http://download.proxmox.com/debian/pve\nSuites: trixie\nComponents: pve-no-subscription\nArchitectures: amd64\nSigned-By: %s\n' $K \
      | "${S[@]}" tee $LISTE >/dev/null
    "${S[@]}" apt-get -q update
    "${S[@]}" env DEBIAN_FRONTEND=noninteractive apt-get -q -y install --no-install-recommends $OUTIL
  else
    # Dossier privé, utilisé par cet outil seulement : ni les paquets du système ni la configuration d'apt ne changent.
    # Sur Debian 12, l'outil officiel demande en plus des bibliothèques de Debian 13, rangées au même endroit.
    echo "Outil placé dans $PRIVE, sans toucher au système."
    L=("$OUTIL"); printf 'deb [signed-by=%s] http://download.proxmox.com/debian/pve trixie pve-no-subscription\n' "$T/pve.gpg" >"$T/etc/sources.list"
    if [ $RECENT = 0 ]; then
      L+=(libc6 libcrypt1 libgcc-s1 libssl3t64 libzstd1)
      printf 'deb [signed-by=/usr/share/keyrings/debian-archive-keyring.gpg] http://deb.debian.org/debian trixie main\n' >>"$T/etc/sources.list"
    fi
    printf '%s\n' "Dir::Etc \"$T/etc\";" "Dir::Etc::sourcelist \"$T/etc/sources.list\";" 'Dir::Etc::sourceparts "/dev/null";' "Dir::State \"$T\";" \
      "Dir::State::lists \"$T/lists\";" "Dir::State::status \"$T/status\";" "Dir::Cache \"$T/cache\";" 'APT::Update::Error-Mode "any";' 'APT::Sandbox::User "root";' >"$T/apt.conf"
    # Les signatures des dépôts sont vérifiées par apt
    APT_CONFIG="$T/apt.conf" apt-get -q update
    (cd "$T/deb" && APT_CONFIG="$T/apt.conf" apt-get -q download "${L[@]}")
    for d in "$T"/deb/*.deb; do dpkg-deb -x "$d" "$T/racine"; done
    find "$T/racine" \( -type f -o -type l \) -path '*x86_64-linux-gnu/*' -name '*.so*' -not -path '*/gconv/*' -exec cp -a -t "$T/prive/lib" {} +
    cp "$T/racine/usr/bin/$OUTIL" "$T/prive/$OUTIL.bin"
    C="$PRIVE/$OUTIL.bin"; [ $RECENT = 1 ] || C="$PRIVE/lib/ld-linux-x86-64.so.2 --library-path $PRIVE/lib $C"
    printf '#!/bin/sh\n# Outil officiel Proxmox, placé ici par Proxmox ISO Builder\nexec %s "$@"\n' "$C" >"$T/prive/$OUTIL"
    chmod 755 "$T/prive" "$T/prive/lib" "$T/prive/$OUTIL" "$T/prive/$OUTIL.bin"
    "${S[@]}" rm -rf "$PRIVE"
    "${S[@]}" mkdir -p "$(dirname "$PRIVE")"
    "${S[@]}" cp -r --preserve=mode,links "$T/prive" "$PRIVE"
    [ $SANS = 1 ] || "${S[@]}" ln -sfn "$PRIVE/$OUTIL" $BIN/$OUTIL
  fi
fi
[ $SANS = 0 ] || PATH=$PRIVE:$PATH      # pib.sh fait de même
$OUTIL --version >/dev/null || { echo "$OUTIL ne démarre pas sur ce système."; exit 1; }
chmod +x "$R/pib.sh"
"${S[@]}" mkdir -p "$BIN"
"${S[@]}" ln -sfn "$R/pib.sh" "$BIN/pib"
case ":$PATH:" in
  *":$BIN:"*) echo; echo "Terminé. Lancez : pib" ;;
  *) echo; echo "Terminé. Lancez : $R/pib.sh   (ou « pib » après avoir fermé puis rouvert votre session)" ;;
esac
