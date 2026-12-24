"""Format d'un projet : valeurs par défaut, lecture, enregistrement, adresses des nœuds."""
import copy
import ipaddress
import os
import re

from . import noms, tomlio
from .tomlio import Erreur
from .versions import DEFAUT

ROLES = {   # rôle -> (libellé, VLAN proposé, le nœud y a une adresse IP)
    "admin": ("Administration", 10, True),
    "cluster": ("Cluster (Corosync)", 20, True),
    "ceph-public": ("Ceph public", 30, True),
    "ceph-interne": ("Ceph interne (réplication)", 40, True),
    "stockage": ("Stockage NFS / iSCSI", 50, True),
    "migration": ("Migration des VM", 60, True),
    "sauvegarde": ("Sauvegarde (PBS)", 70, True),
    "vm": ("Machines virtuelles", 100, False),
}
DEFAUTS = {
    "format": 1,
    "projet": {"nom": "", "type": "autonome", "version_pve": DEFAUT, "site": "SITE1", "domaine": "lan"},
    "systeme": {"clavier": "fr", "pays": "fr", "fuseau": "Europe/Paris", "email": "", "mot_de_passe_hash": "",
                "cles_ssh": [], "fin": "reboot", "depot": "no-subscription", "mises_a_jour": True},
    "reseau": {"mode": "fixe", "passerelle": "", "dns": [], "vlan_admin": 0, "agregation": "aucune", "hachage": "layer3+4",
               "second_pont": False, "second_agregation": "aucune", "second_mtu": 1500},
    "nomenclature": {"modele": "{site}-{role}-{id}"},
    "disques": {"fs": "ext4", "raid": "", "hdsize": 0, "swapsize": -1, "maxroot": 0, "maxvz": -1, "minfree": 0,
                "ashift": 12, "arc_max": 0, "compress": "on"},
    "noeuds": [], "vlans": [], "stockages": [], "replications": [], "ha_ressources": [],
    "donnees": {"type": "aucun", "nom": "donnees", "raid": "single"},
    "cluster": {"nom": "", "qdevice": ""},
    "ceph": {"actif": False, "version": "", "pool": "vm-ceph", "taille": 3, "taille_min": 2, "cephfs": False},
    "ha": {"politique": "conditional"},
    "sauvegarde": {"actif": False, "id": "pbs", "serveur": "", "port": 8007, "datastore": "", "utilisateur": "", "empreinte": "",
                   "espace": "", "horaire": "02:00", "conservation": "keep-daily=7,keep-weekly=4,keep-monthly=6"},
}
NOEUD = {"nom": "", "ip": "", "cartes": [], "cartes2": [], "disques": [], "donnees": [], "osd": [], "osd_db": "",
         "abonnement": "", "adresses": {}}
MAC = re.compile(r"([0-9a-f]{2}:){5}[0-9a-f]{2}")


def nouveau(nom=""):
    p = copy.deepcopy(DEFAUTS)
    p["projet"]["nom"] = nom
    return p


def noeud(**k):
    return {**copy.deepcopy(NOEUD), **k}


def completer(d):
    """Ajoute les valeurs par défaut et refuse les clés inconnues : une faute de frappe ne passe pas inaperçue."""
    p = nouveau()
    for k, v in d.items():
        if k == "assistant":
            p[k] = v
            continue
        if k not in p:
            raise Erreur(f"section inconnue dans le projet : « {k} »")
        if type(v) is not type(p[k]):
            raise Erreur(f"section « {noms.fichier(k)} » : mauvais type")
        if isinstance(v, dict):
            for c, x in v.items():
                if c not in p[k]:
                    raise Erreur(f"clé inconnue : « {noms.fichier(k)}.{noms.fichier(k, c)} »")
                if type(x) is not type(p[k][c]):
                    raise Erreur(f"« {noms.fichier(k)}.{noms.fichier(k, c)} » : type {type(p[k][c]).__name__} attendu")
            p[k].update(v)
        else:
            p[k] = v
    noeuds = []
    for n in p["noeuds"]:
        for c, x in n.items():
            if c not in NOEUD:
                raise Erreur(f"clé inconnue pour un nœud : « {c} »")
            if type(x) is not type(NOEUD[c]):
                raise Erreur(f"nœud {n.get('nom', '?')}, « {noms.fichier('noeuds', c)} » : type {type(NOEUD[c]).__name__} attendu")
        n = noeud(**n)
        for c in ("cartes", "cartes2"):
            n[c] = [x.lower().replace("-", ":") if MAC.fullmatch(x.lower().replace("-", ":")) else x for x in n[c]]
        noeuds.append(n)
    p["noeuds"] = noeuds
    return p


def charger(fichier):
    return completer(noms.depuis_fichier(tomlio.charger(fichier)))


def enregistrer(p, fichier):
    tete = "# Projet Proxmox ISO Builder. Contient l'empreinte du mot de passe root : ne pas partager.\n"
    tomlio.ecrire_fichier(fichier, tete + tomlio.ecrire(noms.vers_fichier(p)))


def dossier_projets():
    return os.environ.get("PIB_PROJECTS") or os.path.expanduser("~/proxmox-iso-builder")


def chemin_projet(nom):
    """Accepte un nom de projet ou un chemin vers un fichier .toml."""
    if nom.endswith(".toml"):
        return os.path.abspath(nom)
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,40}", nom):
        raise Erreur("nom de projet : lettres, chiffres, « - » et « _ » seulement")
    d = os.path.join(dossier_projets(), nom)
    # avant la version 1.2, le fichier s'appelait projet.toml
    ancien = not os.path.exists(os.path.join(d, "project.toml")) and os.path.exists(os.path.join(d, "projet.toml"))
    return os.path.join(d, "projet.toml" if ancien else "project.toml")


def nom_vlan(p, v):
    if v.get("nom"):
        return v["nom"]
    try:
        n = p["nomenclature"]["modele"].format(site=p["projet"]["site"], role=v["role"].upper(), id=v["id"])
    except (KeyError, IndexError, ValueError):
        raise Erreur("naming.template : seuls {site}, {role} et {id} sont utilisables")
    return n


def vlan_role(p, role):
    return next((v for v in p["vlans"] if v["role"] == role), None)


def ip_vlan(p, n, v):
    """Adresse du nœud dans un VLAN : même numéro d'hôte que son adresse d'administration, sauf exception déclarée."""
    if not ROLES[v["role"]][2] or not v.get("reseau"):
        return ""
    if str(v["id"]) in n["adresses"]:
        return n["adresses"][str(v["id"])]
    net = ipaddress.ip_network(v["reseau"])
    adm = ipaddress.ip_interface(n["ip"])
    rang = int(adm.ip) - int(adm.network.network_address)
    if net.version != adm.version or not 0 < rang < net.num_addresses - (1 if net.version == 4 else 0):
        raise Erreur(f"VLAN {v['id']} : pas d'adresse n° {rang} dans {v['reseau']} pour {n['nom']}")
    return f"{net[rang]}/{net.prefixlen}"


def vlans_hote(p):
    """VLAN dans lesquels les nœuds reçoivent une adresse après l'installation (hors administration)."""
    return [v for v in p["vlans"] if v["role"] not in ("admin", "vm") and v.get("reseau")]
