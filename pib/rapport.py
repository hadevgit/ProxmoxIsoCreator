"""Rapport technique du projet, en Markdown. Aucun mot de passe ni clé d'abonnement."""
import datetime
import os

from . import VERSION, deploiement, materiel, modele, noms, tomlio


def _tableau(tete, lignes):
    e = lambda x: str(x).replace("|", "\\|")
    return "\n".join(["| " + " | ".join(tete) + " |", "|" + "---|" * len(tete)] + ["| " + " | ".join(map(e, l)) + " |" for l in lignes]) + "\n"


def texte(p, fichier, anomalies):
    P, S, R, D, C, B, X = (p[k] for k in ("projet", "systeme", "reseau", "disques", "ceph", "sauvegarde", "donnees"))
    N = p["noeuds"]
    T = [f"# Rapport technique : {P['nom']}\n", f"Établi le {datetime.datetime.now():%d/%m/%Y à %H:%M} par Proxmox ISO Builder {VERSION}.\n"]
    t = T.append
    t("## Vue d'ensemble\n")
    t(_tableau(["Élément", "Valeur"], [
        ["Type", f"cluster « {p['cluster']['nom']} », {len(N)} nœuds" if P["type"] == "cluster" else f"{len(N)} serveur(s) autonome(s)"],
        ["Proxmox VE", P["version_pve"]], ["Domaine", P["domaine"]], ["Dépôt", S["depot"]], ["Administrateur", S["email"]],
        ["Clavier, pays, fuseau", f"{S['clavier']}, {S['pays']}, {S['fuseau']}"], ["Clés SSH", len(S["cles_ssh"])],
        ["Adresses", "fixes" if R["mode"] == "fixe" else "DHCP à l'installation"], ["Passerelle", R["passerelle"] or "DHCP"], ["DNS", ", ".join(R["dns"]) or "DHCP"],
        ["VLAN d'administration", R["vlan_admin"] or "aucun"], ["Agrégation vmbr0", R["agregation"]],
        ["Second réseau vmbr1", f"oui, agrégation {R['second_agregation']}, MTU {R['second_mtu']}" if R["second_pont"] else "non"],
        ["Disques système", f"{D['fs']} {D['raid']}".strip()], ["Disques de données", f"{X['type']} « {X['nom']} » {X['raid'] if X['type'] == 'zfs' else ''}" if X["type"] != "aucun" else "aucun"],
        ["Ceph", f"{C['version'] or 'version par défaut'}, {C['taille']} copies, pool {C['pool']}{', CephFS' if C['cephfs'] else ''}" if C["actif"] else "non"],
        ["QDevice", p["cluster"]["qdevice"] or "non"],
        ["Sauvegarde", f"{B['serveur']}, datastore {B['datastore']}, {B['horaire']}, {B['conservation']}" if B["actif"] else "non"]]))
    t("## Nœuds\n")
    t(_tableau(["Nœud", "Adresse", "Cartes vmbr0", "Cartes vmbr1", "Disques système", "Données", "Ceph"], [
        [n["nom"], n["ip"] or "DHCP", " ".join(n["cartes"]), " ".join(n["cartes2"]), " ".join(n["disques"]), " ".join(n["donnees"]), " ".join(n["osd"] + ([f"DB:{n['osd_db']}"] if n["osd_db"] else []))]
        for n in N]))
    t("Tous les disques de ce tableau sont effacés : les disques système dès le démarrage sur l'ISO, les autres en post-installation après confirmation.\n")
    if p["vlans"]:
        t("## Plan des VLAN\n")
        L = []
        for v in p["vlans"]:
            adm = v["role"] == "admin"
            L.append([v["id"] or "sans", modele.nom_vlan(p, v), modele.ROLES[v["role"]][0], v.get("pont", "vmbr0"), "" if adm else v.get("reseau", "")]
                     + [n["ip"] if adm else modele.ip_vlan(p, n, v) for n in N])
        t(_tableau(["VLAN", "Nom", "Usage", "Pont", "Réseau"] + [n["nom"] for n in N], L))
        t("À reporter sur le switch : ces VLAN doivent passer étiquetés sur les ports des serveurs.\n")
    if p["stockages"]:
        t("## Stockages en réseau\n")
        t(_tableau(["Nom", "Type", "Paramètres"], [[s["id"], s["type"], ", ".join(f"{noms.fichier('stockages', k)} {v}" for k, v in s.items() if k not in ("id", "type"))] for s in p["stockages"]]))
    if p["ha_ressources"] or p["replications"]:
        t("## Haute disponibilité et réplication\n")
        t(_tableau(["Machine", "Réglage"], [[h["ressource"], "HA, nœuds préférés : " + (", ".join(h.get("noeuds", [])) or "tous")] for h in p["ha_ressources"]]
                   + [[r["id"], f"réplication vers {r['cible']}, {r.get('horaire', '*/15')}"] for r in p["replications"]]))
    for n in N:
        inv = materiel.lire(fichier, n["nom"])
        if inv:
            t(f"## Matériel de {n['nom']}\n")
            t(_tableau(["Disque", "Type", "Taille", "Modèle", "Série"], [[d["nom"], materiel.type_disque(d), materiel.taille(d["taille"]), d["modele"], d["serie"]] for d in inv["disques"]]))
            t(_tableau(["Carte", "MAC", "Débit", "Lien"], [[c["nom"], c["mac"], f"{c['debit']} Mbit/s" if c["debit"] else "", "oui" if c["lien"] else "non"] for c in inv["cartes"]]))
    t("## Contrôles\n")
    t("\n".join(f"- **{n}** : {m}" for n, m in anomalies) + "\n" if anomalies else "Aucune anomalie.\n")
    t("## Étapes de post-installation\n")
    t("\n".join(f"{i}. {e[1]} (`{e[0]}`)" for i, e in enumerate(deploiement.etapes_utiles(p), 1)) + "\n")
    return "\n".join(T)


def ecrire(p, fichier, anomalies):
    f = os.path.join(os.path.dirname(fichier), "rapport.md")
    tomlio.ecrire_fichier(f, texte(p, fichier, anomalies))
    return f
