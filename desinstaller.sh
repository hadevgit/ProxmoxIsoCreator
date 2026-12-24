#!/bin/bash
# Retire la commande pib et le dépôt Proxmox ajoutés par install.sh. Vos projets et vos ISO sont conservés.
set -euo pipefail
# Installation sans sudo, dans le dossier personnel
rm -rf "$HOME/.local/share/proxmox-iso-builder"
if [ "$(readlink "$HOME/.local/bin/pib")" = "$(cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")" && pwd)/pib.sh" ]; then rm -f "$HOME/.local/bin/pib"; fi
if [ ! -L /usr/local/bin/pib ] && [ ! -e /etc/apt/sources.list.d/proxmox-iso-builder.sources ] && [ ! -d /opt/proxmox-iso-builder ]; then echo "Terminé. Projets : ~/proxmox-iso-builder, ISO : ~/.cache/proxmox-iso-builder"; exit 0; fi
S=(); [ "$(id -u)" = 0 ] || S=(sudo)
if [ -e /etc/apt/sources.list.d/proxmox-iso-builder.sources ]; then "${S[@]}" apt-get -y remove proxmox-auto-install-assistant; fi
if [ -d /opt/proxmox-iso-builder/outil ]; then "${S[@]}" rm -rf /opt/proxmox-iso-builder /usr/local/bin/proxmox-auto-install-assistant; fi
"${S[@]}" rm -f /usr/local/bin/pib /etc/apt/sources.list.d/proxmox-iso-builder.sources /etc/apt/preferences.d/proxmox-iso-builder
echo "Terminé. Projets : ~/proxmox-iso-builder, ISO : ~/.cache/proxmox-iso-builder"
