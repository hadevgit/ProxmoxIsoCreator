#!/bin/bash
# Lance tous les tests, un processus par fichier. Aucun accès réseau, aucun disque réel.
cd "$(dirname "$0")" || exit 1
export PYTHONDONTWRITEBYTECODE=1
T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
for f in test_*.py; do python3 -W error::ResourceWarning "$f" >"$T/$f" 2>&1 & P[$!]=$f; done
echec=0
for p in "${!P[@]}"; do wait "$p" || echec=1; echo "== ${P[$p]}"; cat "$T/${P[$p]}"; done
if command -v shellcheck >/dev/null; then (cd .. && shellcheck -x -P postinstall -S warning ./*.sh postinstall/*.sh outils/*.sh tests/*.sh) && echo "== shellcheck OK" || echec=1; fi
[ $echec = 0 ] && echo "TOUS LES TESTS SONT PASSÉS" || echo "ÉCHEC"
exit $echec
