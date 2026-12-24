#!/bin/bash
# Ceph. usage : 50-ceph.sh installer|init|mon|mgr|osd|pool
. "$(dirname "$0")/commun.sh"
[ "$CEPH" = 1 ] || { info "Ceph non demandé"; exit 0; }
service() { ! simule && systemctl is-active --quiet "ceph-$1@$NOEUD"; }
case ${1:-} in
  installer)
    if ! simule && command -v ceph-osd >/dev/null; then info "Ceph déjà installé"; exit 0; fi
    # apt demande une confirmation : « yes » y répond
    info "+ pveceph install --repository $DEPOT --version $CEPH_VERSION"
    simule || pveceph install --repository "$DEPOT" --version "$CEPH_VERSION" < <(yes 2>/dev/null || true) ;;
  init)
    premier || exit 0
    a=(--size "$CEPH_TAILLE" --min_size "$CEPH_TAILLE_MIN" --network "$CEPH_PUBLIC"); [ -z "$CEPH_INTERNE" ] || a+=(--cluster-network "$CEPH_INTERNE")
    if ! simule && [ -e /etc/pve/ceph.conf ]; then info "Ceph déjà initialisé"; else x pveceph init "${a[@]}"; fi ;;
  mon) [ "$CEPH_MON" = 1 ] || exit 0; if service mon; then info "moniteur déjà actif"; else x pveceph mon create; fi ;;
  mgr) [ "$CEPH_MON" = 1 ] || exit 0; if service mgr; then info "gestionnaire déjà actif"; else x pveceph mgr create; fi ;;
  osd)
    L=(); for d in "${DISQUES_OSD[@]}"; do
      p=$(disque "$d") || erreur "disque $d"
      if ! simule && lsblk -nro NAME "$p" | grep '^ceph--' >/dev/null; then info "$p est déjà un OSD"; continue; fi
      disque_vierge "$p"; L+=("$p"); done
    [ ${#L[@]} -gt 0 ] || { info "aucun nouvel OSD"; exit 0; }
    db=(); [ -z "$OSD_DB" ] || { b=$(disque "$OSD_DB") || erreur "disque $OSD_DB"; db=(--db_dev "$b"); }
    confirmer_effacement "Ceph (OSD)" "${L[@]}"
    for p in "${L[@]}"; do x pveceph osd create "$p" "${db[@]}"; done ;;
  pool)
    if [ "$CEPHFS" = 1 ] && [ "$CEPH_MON" = 1 ] && ! service mds; then x pveceph mds create; fi
    [ "$NOEUD" = "$DERNIER_MON" ] || exit 0       # une fois tous les MDS créés
    if ! simule; then
      for _ in $(seq 60); do [ "$(ceph osd stat -f json | champ num_up_osds)" -ge "$CEPH_TAILLE" ] && break; sleep 2; done
      [ "$(ceph osd stat -f json | champ num_up_osds)" -ge "$CEPH_TAILLE" ] || erreur "pas assez d'OSD actifs : ceph -s"
    fi
    if ! simule && ceph osd pool ls | grep -xF -- "$CEPH_POOL" >/dev/null; then info "pool $CEPH_POOL déjà présent"; else
      x pveceph pool create "$CEPH_POOL" --size "$CEPH_TAILLE" --min_size "$CEPH_TAILLE_MIN" --pg_autoscale_mode on --application rbd --add_storages 1; fi
    if [ "$CEPHFS" = 1 ]; then
      if ! simule && ceph fs ls -f json | grep '"name":"cephfs"' >/dev/null; then info "CephFS déjà présent"; else x pveceph fs create --name cephfs --add-storage 1; fi
    fi ;;
  *) erreur "usage : $0 installer|init|mon|mgr|osd|pool" ;;
esac
