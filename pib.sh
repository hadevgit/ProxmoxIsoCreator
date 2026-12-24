#!/bin/bash
# Lance Proxmox ISO Builder. Sans argument : menus interactifs. Aide : ./pib.sh --help
set -euo pipefail
R=$(cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")" && pwd)
# Outils installés sans sudo par « install.sh --sans-sudo »
D=$HOME/.local/share/proxmox-iso-builder/outil; [ ! -d "$D" ] || export PATH="$D:$PATH"
command -v python3 >/dev/null || { echo "Python 3 est nécessaire : lancez ./install.sh"; exit 1; }
python3 -c 'import sys
try: import tomllib
except ImportError: import tomli
sys.exit(sys.version_info < (3, 9))' 2>/dev/null || { echo "Python 3.9 ou plus récent et python3-tomli sont nécessaires : lancez ./install.sh"; exit 1; }
PYTHONPATH="$R" PYTHONDONTWRITEBYTECODE=1 exec python3 -c 'import sys; from pib.cli import principal; sys.exit(principal())' "$@"
