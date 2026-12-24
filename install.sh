#!/bin/bash
# Installe ce qu'il faut pour Proxmox ISO Builder sur Debian ou Ubuntu, et la commande « pib ».
# usage : ./install.sh          (demande sudo si nécessaire)
set -euo pipefail
R=$(cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")" && pwd)
command -v apt-get >/dev/null || { echo "Debian ou Ubuntu attendu (apt-get introuvable)"; exit 1; }
[ "$(dpkg --print-architecture)" = amd64 ] || { echo "L'outil officiel Proxmox n'est fourni ici que pour amd64."; exit 1; }
S=(); [ "$(id -u)" = 0 ] || S=(sudo)
OUTIL=proxmox-auto-install-assistant
PRIVE=/opt/proxmox-iso-builder/outil
libc=$(dpkg-query -W -f '${Version}' libc6)
dpkg --compare-versions "$libc" ge 2.36 || { echo "Système trop ancien : Ubuntu 24.04 ou Debian 12 au minimum."; exit 1; }
P=(python3 curl xorriso whiptail openssl openssh-client ca-certificates udev iproute2 util-linux)
python3 -c 'import sys; sys.exit(sys.version_info < (3, 11))' 2>/dev/null || P+=(python3-tomli)
echo "Paquets nécessaires : ${P[*]}"
"${S[@]}" apt-get -q update
"${S[@]}" env DEBIAN_FRONTEND=noninteractive apt-get -q -y install --no-install-recommends "${P[@]}"

LISTE=/etc/apt/sources.list.d/proxmox-iso-builder.sources
if command -v $OUTIL >/dev/null && [ ! -e $LISTE ] && [ ! -e "$PRIVE" ]; then
  echo "$OUTIL est déjà installé par ailleurs : conservé."
else
  echo "Installation de $OUTIL depuis le dépôt officiel de Proxmox."
  T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
  curl -fsSL https://enterprise.proxmox.com/debian/proxmox-archive-keyring-trixie.gpg -o "$T/pve.gpg"
  echo "136673be77aba35dcce385b28737689ad64fd785a797e57897589aed08db6e45  $T/pve.gpg" | sha256sum -c --quiet - || { echo "Clé du dépôt Proxmox inattendue : arrêt."; exit 1; }
  if dpkg --compare-versions "$libc" ge 2.39; then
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
    # Debian 12 : l'outil officiel demande des bibliothèques de Debian 13. Elles sont rangées dans un dossier privé,
    # utilisé par cet outil seulement. Les paquets du système et la configuration d'apt ne changent pas.
    echo "Debian 12 : bibliothèques de Debian 13 placées dans $PRIVE, sans toucher au système."
    mkdir -p "$T"/{etc/preferences.d,etc/apt.conf.d,etc/trusted.gpg.d,lists/partial,cache/archives/partial,deb,racine}; : >"$T/status"
    D=/usr/share/keyrings/debian-archive-keyring.gpg
    printf 'deb [signed-by=%s] http://deb.debian.org/debian trixie main\ndeb [signed-by=%s] http://download.proxmox.com/debian/pve trixie pve-no-subscription\n' $D "$T/pve.gpg" >"$T/etc/sources.list"
    printf '%s\n' "Dir::Etc \"$T/etc\";" "Dir::Etc::sourcelist \"$T/etc/sources.list\";" 'Dir::Etc::sourceparts "/dev/null";' "Dir::State \"$T\";" \
      "Dir::State::lists \"$T/lists\";" "Dir::State::status \"$T/status\";" "Dir::Cache \"$T/cache\";" 'APT::Update::Error-Mode "any";' 'APT::Sandbox::User "root";' >"$T/apt.conf"
    # Les signatures des deux dépôts sont vérifiées par apt
    APT_CONFIG="$T/apt.conf" apt-get -q update
    (cd "$T/deb" && APT_CONFIG="$T/apt.conf" apt-get -q download $OUTIL libc6 libcrypt1 libgcc-s1 libssl3t64 libzstd1)
    for d in "$T"/deb/*.deb; do dpkg-deb -x "$d" "$T/racine"; done
    mkdir -p "$T/prive/lib"
    find "$T/racine" \( -type f -o -type l \) -path '*x86_64-linux-gnu/*' -name '*.so*' -not -path '*/gconv/*' -exec cp -a -t "$T/prive/lib" {} +
    cp "$T/racine/usr/bin/$OUTIL" "$T/prive/$OUTIL.bin"
    printf '#!/bin/sh\n# Lance l'"'"'outil officiel Proxmox avec ses propres bibliothèques (créé par Proxmox ISO Builder)\nexec %s/lib/ld-linux-x86-64.so.2 --library-path %s/lib %s/%s.bin "$@"\n' "$PRIVE" "$PRIVE" "$PRIVE" $OUTIL >"$T/prive/$OUTIL"
    chmod 755 "$T/prive" "$T/prive/lib" "$T/prive/$OUTIL" "$T/prive/$OUTIL.bin"
    "${S[@]}" rm -rf "$PRIVE"
    "${S[@]}" mkdir -p "$(dirname "$PRIVE")"
    "${S[@]}" cp -r --preserve=mode,links "$T/prive" "$PRIVE"
    "${S[@]}" ln -sfn "$PRIVE/$OUTIL" /usr/local/bin/$OUTIL
  fi
fi
$OUTIL --version >/dev/null || { echo "$OUTIL ne démarre pas sur ce système."; exit 1; }
chmod +x "$R/pib.sh"
"${S[@]}" ln -sfn "$R/pib.sh" /usr/local/bin/pib
echo; echo "Terminé. Lancez : pib"
