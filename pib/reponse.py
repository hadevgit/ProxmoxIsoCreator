"""Génération du fichier answer.toml officiel pour un nœud."""
import re

from . import modele, tomlio
from .tomlio import Erreur

CLES_UDEV = ["ID_SERIAL", "ID_SERIAL_SHORT", "ID_SCSI_SERIAL", "ID_WWN", "ID_PATH"]


def _globe(x):
    """Neutralise les caractères spéciaux des filtres."""
    return re.sub(r"[\[\]*?]", "?", x)


def filtre_series(series, inventaire=None):
    """Filtre udev qui désigne exactement ces numéros de série.

    Un filtre n'accepte qu'une valeur par propriété : chaque disque reçoit donc sa propre propriété
    (filter-match = "any"). Avec un inventaire, on vérifie que chaque valeur ne désigne qu'un seul disque."""
    if inventaire:
        disques = inventaire["disques"]
        choisis = []
        for s in series:
            d = [x for x in disques if x.get("serie") == s]
            if len(d) != 1:
                raise Erreur(f"numéro de série {s} : {len(d)} disque(s) dans l'inventaire")
            choisis.append(d[0])

        def place(i, libres):
            if i == len(choisis):
                return {}
            for c in libres:
                v = choisis[i]["udev"].get(c)
                if v and sum(x["udev"].get(c) == v for x in disques) == 1:
                    suite = place(i + 1, [x for x in libres if x != c])
                    if suite is not None:
                        return {c: _globe(v), **suite}
            return None
        f = place(0, CLES_UDEV)
        if f is not None:
            return f
    elif len(series) <= 2:
        return dict(zip(CLES_UDEV, [f"*{_globe(series[0])}*"] + [f"*{_globe(s)}*" for s in series[1:]]))
    raise Erreur(f"{len(series)} disques système par numéro de série : l'installateur ne peut pas tous les distinguer ; "
                 "désignez-les par nom (sda, sdb...) ou par modèle")


def construire(p, n, inventaire=None):
    P, S, R, D = p["projet"], p["systeme"], p["reseau"], p["disques"]
    g = {"keyboard": S["clavier"], "country": S["pays"], "fqdn": f"{n['nom']}.{P['domaine']}", "mailto": S["email"],
         "timezone": S["fuseau"], "root-password-hashed": S["mot_de_passe_hash"], "reboot-mode": S["fin"]}
    if S["cles_ssh"]:
        g["root-ssh-keys"] = S["cles_ssh"]
    if n["abonnement"]:
        g["subscription-key"] = n["abonnement"]

    bond = R["agregation"] != "aucune"
    if R["mode"] == "dhcp":
        net = {"source": "from-dhcp"}
    else:
        net = {"source": "from-answer", "cidr": n["ip"], "dns": R["dns"][0], "gateway": R["passerelle"]}
        if not bond:
            c = n["cartes"][0]
            net["filter"] = {"ID_NET_NAME_MAC": "*" + c.replace(":", "") if modele.MAC.fullmatch(c) else "*"} \
                if c == "*" or modele.MAC.fullmatch(c) else {"ID_NET_NAME": c}
    macs = [m for m in n["cartes"] + n["cartes2"] if modele.MAC.fullmatch(m)]
    if macs:
        net["interface-name-pinning"] = {"enabled": True, "mapping": {m: f"nic{i}" for i, m in enumerate(macs)}}
    if bond:
        b = {"members": n["cartes"], "mode": R["agregation"]}
        if R["agregation"] in ("802.3ad", "balance-xor"):
            b["hash-policy"] = R["hachage"]
        if R["agregation"] == "active-backup":
            b["primary-interface"] = n["cartes"][0]
        net["bond"] = b
    if R["vlan_admin"]:
        net["vlan"] = {"vid": R["vlan_admin"]}

    disk = {"filesystem": D["fs"]}
    choix = n["disques"]
    if choix[0].startswith("serie:"):
        disk["filter"] = filtre_series([x[6:] for x in choix], inventaire)
        disk["filter-match"] = "any"
    elif choix[0].startswith("modele:"):
        if len(choix) > 1:
            raise Erreur(f"{n['nom']} : un seul modèle de disque possible")
        disk["filter"] = {"ID_MODEL": choix[0][7:]}
    else:
        disk["disk-list"] = choix
    o = {}
    if D["hdsize"]:
        o["hdsize"] = D["hdsize"]
    if D["fs"] == "zfs":
        o = {"raid": D["raid"], "ashift": D["ashift"], "compress": D["compress"], **o}
        if D["arc_max"]:
            o["arc-max"] = D["arc_max"]
    elif D["fs"] == "btrfs":
        o = {"raid": D["raid"], "compress": D["compress"], **o}
    else:
        for c, absent in (("swapsize", -1), ("maxroot", 0), ("maxvz", -1), ("minfree", 0)):
            if D[c] != absent:
                o[c] = D[c]
    if o:
        disk[{"ext4": "lvm", "xfs": "lvm"}.get(D["fs"], D["fs"])] = o
    return {"global": g, "network": net, "disk-setup": disk}


def texte(p, n, inventaire=None):
    return f"# {n['nom']} : généré par Proxmox ISO Builder, ne pas modifier à la main.\n" + tomlio.ecrire(construire(p, n, inventaire))
