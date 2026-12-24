#!/bin/bash
# Proxmox Backup Server et tâche de sauvegarde planifiée.
. "$(dirname "$0")/commun.sh"
premier || exit 0
[ -n "$PBS_ID" ] || { info "pas de sauvegarde demandée"; exit 0; }
if stockage_existe "$PBS_ID"; then info "stockage $PBS_ID déjà présent"; else
  a=(pbs "$PBS_ID" --server "$PBS_SERVEUR" --port "$PBS_PORT" --datastore "$PBS_DATASTORE" --username "$PBS_UTILISATEUR" --content backup)
  [ -z "$PBS_EMPREINTE" ] || a+=(--fingerprint "$PBS_EMPREINTE")
  [ -z "$PBS_ESPACE" ] || a+=(--namespace "$PBS_ESPACE")
  if simule; then x pvesm add "${a[@]}" --password '<demandé>'; else
    m=${SECRET_PBS:-}
    [ -n "$m" ] || { [ -t 0 ] || erreur "secret PBS manquant (variable SECRET_PBS)"; read -rsp "Mot de passe ou secret du jeton PBS : " m; echo; }
    info "+ pvesm add ${a[*]} --password <masqué>"; pvesm add "${a[@]}" --password "$m"
  fi
fi
if ! simule && pvesh get /cluster/backup/pib-quotidienne --output-format json >/dev/null 2>&1; then info "sauvegarde déjà planifiée"; else
  x pvesh create /cluster/backup --id pib-quotidienne --all 1 --storage "$PBS_ID" --schedule "$PBS_HORAIRE" --mode snapshot --prune-backups "$PBS_CONSERVATION" \
    --enabled 1 --comment "Proxmox ISO Builder"
fi
