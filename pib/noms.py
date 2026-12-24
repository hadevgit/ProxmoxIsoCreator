"""Noms anglais du fichier de projet. Le programme travaille avec ses noms internes ; seul le fichier est traduit,
à la lecture et à l'écriture. Les fichiers écrits avant la version 1.2 (noms français) restent lisibles."""
from .tomlio import Erreur

SECTIONS = {
    "format": "format", "projet": "project", "systeme": "system", "reseau": "network", "nomenclature": "naming", "disques": "disks",
    "noeuds": "nodes", "vlans": "vlans", "stockages": "storages", "replications": "replications", "ha_ressources": "ha_resources",
    "donnees": "data", "cluster": "cluster", "ceph": "ceph", "ha": "ha", "sauvegarde": "backup", "assistant": "wizard",
}
CLES = {    # section -> nom interne -> nom dans le fichier ; les autres clés portent déjà le même nom
    "projet": {"nom": "name", "type": "type", "version_pve": "pve_version", "site": "site", "domaine": "domain"},
    "systeme": {"clavier": "keyboard", "pays": "country", "fuseau": "timezone", "email": "email", "mot_de_passe_hash": "password_hash",
                "cles_ssh": "ssh_keys", "fin": "when_done", "depot": "repository", "mises_a_jour": "updates"},
    "reseau": {"mode": "mode", "passerelle": "gateway", "dns": "dns", "vlan_admin": "admin_vlan", "agregation": "bond", "hachage": "hash_policy",
               "second_pont": "second_bridge", "second_agregation": "second_bond", "second_mtu": "second_mtu"},
    "nomenclature": {"modele": "template"},
    "disques": {k: k for k in ("fs", "raid", "hdsize", "swapsize", "maxroot", "maxvz", "minfree", "ashift", "arc_max", "compress")},
    "donnees": {"type": "type", "nom": "name", "raid": "raid"},
    "cluster": {"nom": "name", "qdevice": "qdevice"},
    "ceph": {"actif": "enabled", "version": "version", "pool": "pool", "taille": "size", "taille_min": "min_size", "cephfs": "cephfs"},
    "ha": {"politique": "policy"},
    "sauvegarde": {"actif": "enabled", "id": "id", "serveur": "server", "port": "port", "datastore": "datastore", "utilisateur": "username",
                   "empreinte": "fingerprint", "espace": "namespace", "horaire": "schedule", "conservation": "retention"},
    "noeuds": {"nom": "name", "ip": "ip", "cartes": "nics", "cartes2": "nics2", "disques": "disks", "donnees": "data_disks", "osd": "osd",
               "osd_db": "osd_db", "abonnement": "subscription", "adresses": "addresses"},
    "vlans": {"id": "id", "role": "role", "nom": "name", "reseau": "network", "pont": "bridge"},
    "stockages": {"id": "id", "type": "type", "serveur": "server", "export": "export", "portail": "portal", "cible": "target", "vg": "vg",
                  "partage": "share", "utilisateur": "username", "contenu": "content", "options": "options", "lvm": "lvm"},
    "ha_ressources": {"ressource": "resource", "noeuds": "nodes"},
    "replications": {"id": "id", "cible": "target", "horaire": "schedule"},
    "assistant": {"complet": "full", "etape": "step", "fini": "finished"},
}
_AGREGATION = {"aucune": "none"}
ROLES = {"ceph-interne": "ceph-internal", "stockage": "storage", "sauvegarde": "backup"}
VALEURS = {
    ("projet", "type"): {"autonome": "standalone"}, ("reseau", "mode"): {"fixe": "static"},
    ("reseau", "agregation"): _AGREGATION, ("reseau", "second_agregation"): _AGREGATION,
    ("donnees", "type"): {"aucun": "none"}, ("vlans", "role"): ROLES,
}


def fichier(section, cle=None):
    """Nom affiché à l'utilisateur, tel qu'il l'écrit dans le fichier."""
    return SECTIONS.get(section, section) if cle is None else CLES.get(section, {}).get(cle, cle)


def _table(section, d, cles, valeurs, strict):
    if not isinstance(d, dict):
        raise Erreur(f"section « {fichier(section)} » : mauvais type")
    out = {}
    for k, v in d.items():
        if k not in cles and strict:
            raise Erreur(f"clé inconnue : « {fichier(section)}.{k} »")
        interne = k if not strict else cles[k]
        if isinstance(v, str):
            v = valeurs(section, interne if strict else k, v)
        out[cles.get(k, k)] = v
    return out


def _convertir(d, sections, cles, valeurs, strict):
    out = {}
    for s, v in d.items():
        if s not in sections:
            raise Erreur(f"section inconnue dans le projet : « {s} »")
        t = sections[s]
        interne = t if strict else s
        if interne not in CLES:
            out[t] = v
        elif isinstance(v, list):
            out[t] = [_table(interne, x, cles(interne), valeurs, strict) for x in v]
        else:
            out[t] = _table(interne, v, cles(interne), valeurs, strict)
    return out


def vers_fichier(p):
    return _convertir(p, SECTIONS, CLES.get, lambda s, k, v: VALEURS.get((s, k), {}).get(v, v), False)


def depuis_fichier(d):
    if "projet" in d or "noeuds" in d:          # ancien fichier en français : disques « serie: » et « modele: »
        for n in d.get("noeuds", []) if isinstance(d.get("noeuds"), list) else []:
            for c in ("disques", "donnees", "osd"):
                if isinstance(n.get(c), list):
                    n[c] = [disque(x) for x in n[c]]
            if "osd_db" in n:
                n["osd_db"] = disque(n["osd_db"])
        return d

    def valeur(s, k, v):
        T = VALEURS.get((s, k), {})
        if v in T:                               # valeur française dans un fichier anglais : refusée plus loin sous le bon nom
            raise Erreur(f"« {fichier(s)}.{fichier(s, k)} » : écrivez « {T[v]} » et non « {v} »")
        return {b: a for a, b in T.items()}.get(v, v)
    return _convertir(d, {b: a for a, b in SECTIONS.items()}, lambda s: {b: a for a, b in CLES[s].items()}, valeur, True)


def disque(x):
    return "serial:" + x[6:] if isinstance(x, str) and x.startswith("serie:") else "model:" + x[7:] if isinstance(x, str) and x.startswith("modele:") else x
