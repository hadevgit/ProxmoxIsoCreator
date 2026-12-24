#!/bin/bash
# Retire la commande pib et le dépôt Proxmox ajoutés par install.sh. Vos projets et vos ISO sont conservés.
set -euo pipefail
S=(); [ "$(id -u)" = 0 ] || S=(sudo)
if [ -e /etc/apt/sources.list.d/proxmox-iso-builder.sources ]; then "${S[@]}" apt-get -y remove proxmox-auto-install-assistant; fi
if [ -d /opt/proxmox-iso-builder/outil ]; then "${S[@]}" rm -rf /opt/proxmox-iso-builder /usr/local/bin/proxmox-auto-install-assistant; fi
"${S[@]}" rm -f /usr/local/bin/pib /etc/apt/sources.list.d/proxmox-iso-builder.sources /etc/apt/preferences.d/proxmox-iso-builder
echo "Terminé. Projets : ~/proxmox-iso-builder, ISO : ~/.cache/proxmox-iso-builder"
