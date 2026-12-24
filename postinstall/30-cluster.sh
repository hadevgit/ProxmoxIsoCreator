#!/bin/bash
# Cluster Proxmox : créé sur le premier nœud, rejoint par les autres, un à la fois.
# usage : 30-cluster.sh rejoindre|options|qdevice-paquet|qdevice
. "$(dirname "$0")/commun.sh"
[ -n "$CLUSTER" ] || { info "pas de cluster demandé"; exit 0; }
attendre_quorum() {
  simule && return 0
  for _ in $(seq 60); do pvecm status 2>/dev/null | grep -E '^Quorate: +Yes' >/dev/null && return 0; sleep 2; done
  erreur "pas de quorum après 2 minutes : pvecm status"
}
case ${1:-rejoindre} in
  rejoindre)
    if en_cluster && ! simule; then
      grep -E "cluster_name: $CLUSTER\$" /etc/pve/corosync.conf >/dev/null || erreur "ce nœud fait déjà partie d'un autre cluster"
      info "déjà dans le cluster $CLUSTER"; attendre_quorum; exit 0
    fi
    liens=(); i=0; for l in "${LIENS[@]}"; do liens+=("--link$i" "$l"); i=$((i + 1)); done
    if premier; then
      x pvecm create "$CLUSTER" "${liens[@]}"
    else
      if ! simule; then
        [ -z "$(ls /etc/pve/nodes/*/qemu-server/*.conf /etc/pve/nodes/*/lxc/*.conf 2>/dev/null)" ] || erreur "un nœud contenant des VM ne peut pas rejoindre un cluster"
        ssh -o BatchMode=yes -o ConnectTimeout=10 "root@$PREMIER_IP" true || erreur "connexion SSH de $NOEUD vers $PREMIER impossible (lancez le déploiement avec « pib deployer », qui échange les clés)"
      fi
      x pvecm add "$PREMIER_IP" "${liens[@]}" --use_ssh 1
    fi
    attendre_quorum; info "membre du cluster $CLUSTER" ;;
  options)
    premier || exit 0
    [ -z "$RESEAU_MIGRATION" ] || x pvesh set /cluster/options --migration "type=secure,network=$RESEAU_MIGRATION"
    x pvesh set /cluster/options --ha "shutdown_policy=$HA_POLITIQUE" ;;
  qdevice-paquet)     # sur tous les nœuds, avant la configuration
    [ -z "$QDEVICE" ] || x apt-get -q -y install corosync-qdevice ;;
  qdevice)
    [ -n "$QDEVICE" ] && premier || exit 0
    if ! simule && grep -E '^\s*device \{' /etc/pve/corosync.conf >/dev/null; then info "QDevice déjà configuré"; exit 0; fi
    simule || [ -t 0 ] || ssh -o BatchMode=yes "root@$QDEVICE" true || erreur "QDevice : lancez cette étape dans un terminal, le mot de passe root de $QDEVICE sera demandé"
    x pvecm qdevice setup "$QDEVICE" ;;
  *) erreur "étape inconnue : $1" ;;
esac
