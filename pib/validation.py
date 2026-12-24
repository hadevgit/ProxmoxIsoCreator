"""Contrôles d'un projet. Chaque anomalie est (niveau, message) ; une « erreur » bloque la création d'ISO."""
import ipaddress
import re

from . import modele, versions
from .noms import fichier as nom_fichier
from .tomlio import Erreur

CLAVIERS = "de de-ch dk en-gb en-us es fi fr fr-be fr-ca fr-ch hu is it jp lt mk nl no pl pt pt-br se si tr".split()
AGREGATIONS = ["aucune", "active-backup", "802.3ad", "balance-xor", "balance-rr", "broadcast", "balance-tlb", "balance-alb"]
HACHAGES = ["layer2", "layer2+3", "layer3+4"]
RAID = {    # système de fichiers -> niveau -> nombre minimal de disques
    "ext4": {"": 1}, "xfs": {"": 1},
    "zfs": {"raid0": 1, "raid1": 2, "raid10": 4, "raidz-1": 3, "raidz-2": 4, "raidz-3": 5},
    "btrfs": {"raid0": 1, "raid1": 2, "raid10": 4},
}
RAID_DONNEES = {"single": 1, "mirror": 2, "raid10": 4, "raidz": 3, "raidz2": 4, "raidz3": 5}
COMPRESSION = {"zfs": "on off lzjb lz4 zle gzip zstd".split(), "btrfs": "on off zlib lzo zstd".split()}
HOTE = re.compile(r"[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?")
IDENT = re.compile(r"[a-zA-Z][a-zA-Z0-9_.-]*[a-zA-Z0-9]")       # identifiant de stockage Proxmox
STOCKAGES = {   # type -> champs obligatoires
    "nfs": ["serveur", "export"], "iscsi": ["portail", "cible"], "san-lvm": ["vg"], "cifs": ["serveur", "partage", "utilisateur"],
}
CHAMPS_STOCKAGE = {"id", "type", "serveur", "export", "portail", "cible", "vg", "partage", "utilisateur", "contenu", "options", "lvm"}


def domaine_ok(d):
    return bool(d) and len(d) < 200 and all(HOTE.fullmatch(x) for x in d.split("."))


def ip_ok(x):
    try:
        return bool(ipaddress.ip_address(x))
    except ValueError:
        return False


def cidr_hote_ok(x):
    """Adresse d'hôte avec masque : 192.168.1.10/24 (ni l'adresse du réseau, ni la diffusion)."""
    try:
        i = ipaddress.ip_interface(x)
    except ValueError:
        return False
    r = i.network
    return "/" in x and (r.num_addresses <= 2 or i.ip not in (r.network_address, r.broadcast_address))


def reseau_ok(x):
    try:
        return "/" in x and bool(ipaddress.ip_network(x))
    except ValueError:
        return False


def _doublons(liste):
    return sorted({x for x in liste if liste.count(x) > 1})


class Message(str):
    """Texte d'une anomalie, avec les questions de l'assistant qui permettent de la corriger (de la plus probable à la moins probable)."""
    questions = ()


def message(texte, *questions):
    m = Message(texte)
    m.questions = questions
    return m


def valider(p):
    A = []
    err = lambda m, *cles: A.append(("erreur", message(m, *cles)))
    avis = lambda m: A.append(("avertissement", m))
    P, S, R, D, N, C = p["projet"], p["systeme"], p["reseau"], p["disques"], p["noeuds"], p["ceph"]
    cluster = P["type"] == "cluster"
    try:
        ver = versions.decoupe(P["version_pve"])
        if ver[:2] < versions.MINIMUM:
            err(f"Proxmox VE {P['version_pve']} : versions 9.1 et suivantes seulement", "version")
        elif ver[0] not in versions.SUITE:
            err(f"Proxmox VE {P['version_pve']} : génération {ver[0]} pas encore gérée par cet outil", "version")
    except Erreur as e:
        return [("erreur", message(str(e), "version"))]
    maj = ver[0]

    def concernes(cle, test):       # question « cle » des nœuds concernés, le dernier d'abord : le premier nœud est rarement en cause
        return [f"{cle}-{i}" for i, n in enumerate(N) if test(n)][::-1]

    # --- général
    if P["type"] not in ("autonome", "cluster"):
        err("project.type : « standalone » ou « cluster »", "type")
    if not domaine_ok(P["domaine"]):
        err(f"nom de domaine invalide : « {P['domaine']} »", "domaine")
    if S["clavier"] not in CLAVIERS:
        err(f"clavier inconnu de l'installateur : « {S['clavier']} »", "clavier")
    if not re.fullmatch(r"[a-z]{2}", S["pays"]):
        err("pays : code à deux lettres minuscules (fr, be, ch...)", "pays")
    if not re.fullmatch(r"[A-Za-z_]+(/[A-Za-z0-9_+-]+)*", S["fuseau"]):
        err(f"fuseau horaire invalide : « {S['fuseau']} »", "fuseau")
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", S["email"]):
        err("adresse e-mail de l'administrateur manquante ou invalide", "email")
    if not re.fullmatch(r"\$(y|6|5|2[aby])\$[^\s:]{10,}", S["mot_de_passe_hash"]):
        err("mot de passe root non défini (empreinte absente ou invalide)", "motdepasse")
    for k in S["cles_ssh"]:
        if not re.fullmatch(r"(ssh-(ed25519|rsa)|ecdsa-sha2-nistp\d+|sk-[a-z0-9@.-]+) [A-Za-z0-9+/=]{40,}( .*)?", k):
            err(f"clé SSH publique invalide : « {k[:40]}... »", "ssh")
    if not S["cles_ssh"]:
        avis("aucune clé SSH : la post-installation demandera le mot de passe root de chaque nœud")
    if S["fin"] not in ("reboot", "power-off"):
        err("system.when_done : « reboot » ou « power-off »", "fin")
    if S["depot"] not in ("no-subscription", "enterprise"):
        err("system.repository : « no-subscription » ou « enterprise »", "depot")
    if S["depot"] == "no-subscription":
        avis("dépôt sans abonnement : Proxmox le déconseille pour la production")

    # --- nœuds
    if not N:
        err("aucun nœud défini", "nombre")
    if not cluster and len(N) > 1 and vlans_cluster(p):
        avis("des serveurs autonomes n'utilisent pas de réseau Corosync")
    if cluster and len(N) < 2:
        err("un cluster demande au moins 2 nœuds", "nombre", "type")
    for x in _doublons([n["nom"] for n in N]):
        err(f"nom de nœud en double : {x}", *concernes("nom", lambda n: x == n["nom"]))
    for x in _doublons([m for n in N for m in n["cartes"] + n["cartes2"] if modele.MAC.fullmatch(m)]):
        err(f"adresse MAC en double : {x}", *concernes("cartes2", lambda n: x in n["cartes2"]), *concernes("cartes", lambda n: x in n["cartes"]))
    fixe = R["mode"] == "fixe"
    if R["mode"] not in ("fixe", "dhcp"):
        err("network.mode : « static » ou « dhcp »", "mode")
    if cluster and not fixe:
        err("un cluster exige des adresses IP fixes (Corosync et les certificats en dépendent)", "type")
    if fixe:
        for x in _doublons([n["ip"].split("/")[0] for n in N if n["ip"]]):
            err(f"adresse IP en double : {x}", *concernes("ip", lambda n: x == n["ip"].split("/")[0]), "reseau_admin")
        if not ip_ok(R["passerelle"]):
            err("passerelle manquante ou invalide", "passerelle")
        if not R["dns"] or not all(ip_ok(x) for x in R["dns"]) or len(R["dns"]) > 3:
            err("DNS : une à trois adresses IP", "dns")
    if R["agregation"] not in AGREGATIONS or R["second_agregation"] not in AGREGATIONS:
        err("mode d'agrégation inconnu ; valeurs : " + ", ".join(["none"] + AGREGATIONS[1:]), "agregation", "second_agreg")
    if R["hachage"] not in HACHAGES:
        err("network.hash_policy : " + ", ".join(HACHAGES), "hachage")
    for m in (R["agregation"], R["second_agregation"]):
        if m in ("balance-tlb", "balance-alb"):
            avis(f"agrégation {m} déconseillée par Proxmox sous un pont utilisé par des VM")
        if m == "802.3ad":
            avis("LACP (802.3ad) : les ports du switch doivent être configurés en LACP avant l'installation")
    va = R["vlan_admin"]
    if va and not 2 <= va <= 4094:
        err("VLAN d'administration : entre 2 et 4094 (0 = sans étiquette)", "vlan_admin")
    if va and not fixe:
        err("VLAN d'administration : demande une adresse IP fixe", "mode")
    for f, utile in (("vlan", va), ("agregation", R["agregation"] != "aucune"), ("abonnement", any(n["abonnement"] for n in N))):
        if utile and not versions.gere(P["version_pve"], f):
            v, texte = versions.FONCTIONS[f]
            err(f"{texte} : demande l'ISO Proxmox VE {v[0]}.{v[1]} ou plus récente (choisie : {P['version_pve']})", "version", *{"vlan": ["vlan_admin"], "agregation": ["agregation"]}.get(f, []))

    fs = D["fs"]
    if fs not in RAID:
        err("disks.fs : " + ", ".join(RAID), "fs")
    elif D["raid"] not in RAID[fs]:
        err(f"RAID « {D['raid']} » impossible en {fs} ; valeurs : " + (", ".join(RAID[fs]) if fs in COMPRESSION else "aucun"), "raid", "fs")
    if fs in COMPRESSION and D["compress"] not in COMPRESSION[fs]:
        err(f"compression {fs} : " + ", ".join(COMPRESSION[fs]), "compress")
    if fs == "zfs" and not 9 <= D["ashift"] <= 16:
        err("disks.ashift : entre 9 et 16 (12 en général)")
    if fs == "zfs" and D["raid"].startswith("raidz"):
        avis("RAIDZ : bon pour la capacité, lent pour des VM ; Proxmox conseille RAID1 ou RAID10 dans ce cas")
    if fs == "btrfs":
        avis("Btrfs est encore présenté comme un aperçu technologique par Proxmox")

    for i, n in enumerate(N):
        t = n["nom"] or "nœud sans nom"
        cle_ip = f"ip-{i}" if i else "reseau_admin"
        if not HOTE.fullmatch(n["nom"]):
            err(f"{t} : nom d'hôte invalide (minuscules, chiffres et tirets)", f"nom-{i}")
        if n["nom"].isdigit():
            err(f"{t} : un nom d'hôte ne peut pas être un simple nombre", f"nom-{i}")
        if fixe:
            if not cidr_hote_ok(n["ip"]):
                err(f"{t} : adresse IP invalide « {n['ip']} » (attendu : 192.168.1.11/24)", cle_ip)
            elif ip_ok(R["passerelle"]):
                ip = ipaddress.ip_interface(n["ip"])
                if ipaddress.ip_address(R["passerelle"]) not in ip.network:
                    err(f"{t} : la passerelle {R['passerelle']} n'est pas dans {ip.network}", "passerelle", cle_ip)
                elif str(ip.ip) == R["passerelle"]:
                    err(f"{t} : même adresse que la passerelle", cle_ip, "passerelle")
        bond = R["agregation"] != "aucune"
        if bond and (len(set(n["cartes"])) < 2 or not all(modele.MAC.fullmatch(m) for m in n["cartes"])):
            err(f"{t} : l'agrégation demande les adresses MAC d'au moins 2 cartes", "agregation", f"cartes-{i}")
        if not bond and fixe and len(n["cartes"]) != 1:
            err(f"{t} : indiquez une carte réseau d'administration (adresse MAC, ou « * » pour la première)", f"cartes-{i}")
        for m in n["cartes"] + n["cartes2"]:
            if m != "*" and not modele.MAC.fullmatch(m) and not re.fullmatch(r"[a-z][a-z0-9]{1,14}", m):
                err(f"{t} : carte réseau invalide « {m} »", f"cartes-{i}", f"cartes2-{i}")
        if n["cartes"] == ["*"]:
            avis(f"{t} : première carte détectée utilisée ; donnez une adresse MAC si le serveur en a plusieurs")
        if R["second_pont"]:
            mini = 1 if R["second_agregation"] == "aucune" else 2
            if len(n["cartes2"]) < mini or (mini == 1 and len(n["cartes2"]) != 1):
                err(f"{t} : second pont vmbr1 : {'une seule carte' if mini == 1 else 'au moins 2 cartes'} attendue(s)", "second", f"cartes2-{i}")
            if not all(modele.MAC.fullmatch(m) for m in n["cartes2"]):
                err(f"{t} : second pont vmbr1 : adresses MAC obligatoires", f"cartes2-{i}")
        # disques
        if not n["disques"]:
            err(f"{t} : aucun disque système choisi", f"disques-{i}")
        genres = {d.split(":")[0] if d.startswith(("serial:", "model:")) else "nom" for d in n["disques"]}
        if len(genres) > 1:
            err(f"{t} : disques système : ne mélangez pas noms, numéros de série et modèle", f"disques-{i}")
        if genres == {"nom"}:
            for d in n["disques"]:
                if not re.fullmatch(r"[a-z]+[a-z0-9]*", d):
                    err(f"{t} : nom de disque invalide « {d} » (attendu : sda, nvme0n1)", f"disques-{i}")
            avis(f"{t} : disques désignés par nom ({', '.join(n['disques'])}) ; l'ordre peut changer d'un démarrage à l'autre, "
                 "le numéro de série est plus sûr")
        if fs in RAID and D["raid"] in RAID[fs] and genres and genres != {"model"}:
            mini = RAID[fs][D["raid"]]
            nb = len(n["disques"])
            if nb < mini:
                err(f"{t} : {fs} {D['raid']} demande au moins {mini} disque(s), {nb} choisi(s)", "raid", f"disques-{i}")
            if D["raid"] == "raid10" and nb % 2:
                err(f"{t} : RAID10 demande un nombre pair de disques", "raid", f"disques-{i}")
            if D["raid"] == "raid1" and nb > 2:
                avis(f"{t} : RAID1 sur {nb} disques = {nb} copies identiques, capacité d'un seul disque")
            if fs in ("ext4", "xfs") and nb > 1:
                err(f"{t} : {fs} s'installe sur un seul disque ; pour un RAID, choisissez ZFS", f"disques-{i}", "fs")
        roles = [("système", d) for d in n["disques"]] + [("données", d) for d in n["donnees"]] + [("Ceph", d) for d in n["osd"]]
        roles += [("Ceph DB", n["osd_db"])] if n["osd_db"] else []
        noms = [d.replace("/dev/", "") for _, d in roles]
        for x in _doublons(noms):
            err(f"{t} : le disque {x} a plusieurs usages", f"ddonnees-{i}", f"osd-{i}", f"disques-{i}")
        for u, d in roles[len(n["disques"]):]:
            if not re.fullmatch(r"serial:[^\s|'\"]+|[a-z]+[a-z0-9]*", d):
                err(f"{t} : disque {u} invalide « {d} » (nom, ou serial:NUMERO)", f"ddonnees-{i}" if u == "données" else f"osd-{i}")
        if genres == {"model"} and (n["donnees"] or n["osd"]):
            avis(f"{t} : tout disque du modèle choisi sera pris par le système ; vérifiez qu'aucun disque de données n'a ce modèle")
        if n["abonnement"] and not re.fullmatch(r"pve\d+[a-z]-[0-9a-f]{10}", n["abonnement"]):
            err(f"{t} : clé d'abonnement invalide (attendu : pve2c-0123456789)", f"abo-{i}", "depot")

    # --- VLAN
    ids = [v.get("id") for v in p["vlans"]]
    cles_vlan = [f"vlan-{v.get('role')}-{v.get('id')}" for v in p["vlans"]]
    for x in _doublons(ids):
        err(f"VLAN {x} déclaré deux fois", *[c for c, v in zip(cles_vlan, p["vlans"]) if v.get("id") == x][::-1])
    for cle, v in zip(cles_vlan, p["vlans"]):
        inconnues = set(v) - {"id", "role", "nom", "reseau", "pont"}
        if inconnues or not isinstance(v.get("id"), int) or v.get("role") not in modele.ROLES:
            err(f"VLAN {v.get('id', '?')} : rôle ou champ invalide {', '.join(sorted(inconnues))}")
            continue
        t, pont = f"VLAN {v['id']}", v.get("pont", "vmbr0")
        if pont not in ("vmbr0", "vmbr1") or (pont == "vmbr1" and not R["second_pont"]):
            err(f"{t} : pont {pont} non défini", cle, "second")
        if v["id"] == 0 and pont != "vmbr1":
            err("réseau sans étiquette (id 0) : seulement sur le second pont vmbr1", cle)
        elif v["id"] and not 2 <= v["id"] <= 4094:
            err(f"{t} : numéro entre 2 et 4094", cle)
        if v["role"] == "admin" and v["id"] != va:
            err(f"{t} : rôle administration, mais network.admin_vlan vaut {va}", "vlan_admin")
        if v["role"] != "admin" and va and v["id"] == va:
            err(f"{t} : déjà utilisé pour l'administration", cle, "vlan_admin")
        try:
            nom = modele.nom_vlan(p, v)
            if not re.fullmatch(r"[\w ()*+,\-./:;<=>?@\[\]^]{1,256}", nom):
                err(f"{t} : nom « {nom} » refusé par Proxmox", cle if v["role"] == "vm" else "nomenclature", "site")
        except Erreur as e:
            err(str(e), "nomenclature")
        if v["role"] == "admin":
            continue
        if v.get("reseau") and not reseau_ok(v["reseau"]):
            err(f"{t} : réseau invalide « {v['reseau']} » (attendu : 10.20.0.0/24)", cle)
        elif modele.ROLES[v["role"]][2] and not v.get("reseau"):
            err(f"{t} ({v['role']}) : réseau obligatoire", cle)
        elif v.get("reseau") and v["role"] != "vm":
            if not fixe:
                err(f"{t} : les adresses des VLAN demandent des adresses d'administration fixes", "mode")
                continue
            r = ipaddress.ip_network(v["reseau"])
            for n in N:
                if not cidr_hote_ok(n["ip"]):
                    continue
                try:
                    a = modele.ip_vlan(p, n, v)
                    if not cidr_hote_ok(a) or ipaddress.ip_interface(a).network != r:
                        err(f"{t} : adresse {a} de {n['nom']} hors de {r}", cle)
                except Erreur as e:
                    err(str(e), cle)
                adm = ipaddress.ip_interface(n["ip"]).network
                if adm.version == r.version and adm.overlaps(r):
                    err(f"{t} : {r} chevauche le réseau d'administration {adm}", cle)
                    break
    reseaux = [(v["id"], ipaddress.ip_network(v["reseau"])) for v in p["vlans"] if v.get("reseau") and reseau_ok(v["reseau"])
               and v.get("role") != "admin"]
    for i, (a, x) in enumerate(reseaux):
        for b, y in reseaux[i + 1:]:
            if x.version == y.version and x.overlaps(y):
                err(f"VLAN {a} et {b} : réseaux {x} et {y} qui se chevauchent", *[c for c, v in zip(cles_vlan, p["vlans"]) if v["id"] in (a, b)][::-1])
    for r in set(modele.ROLES) - {"vm"}:
        if sum(v.get("role") == r for v in p["vlans"]) > 1:
            err(f"un seul VLAN possible pour le rôle « {r} »")

    # --- cluster, HA, réplication
    if cluster:
        if not re.fullmatch(r"[A-Za-z0-9]([A-Za-z0-9-]{0,13}[A-Za-z0-9])?", p["cluster"]["nom"]):
            err("nom du cluster : 1 à 15 caractères, lettres, chiffres et tirets", "cluster_nom")
        q = p["cluster"]["qdevice"]
        if q and not ip_ok(q):
            err("QDevice : adresse IP invalide", "qdevice")
        if q and ip_ok(q) and q in [n["ip"].split("/")[0] for n in N]:
            err("QDevice : doit être une machine extérieure au cluster", "qdevice")
        if len(N) % 2 == 0 and not q:
            avis(f"{len(N)} nœuds sans QDevice : la perte de {'l’un des deux' if len(N) == 2 else 'la moitié des nœuds'} bloque le cluster ; "
                 "ajoutez un QDevice ou un nœud")
        if len(N) % 2 and q:
            avis("QDevice déconseillé par Proxmox avec un nombre impair de nœuds")
        if not vlans_cluster(p):
            avis("Corosync partage le réseau d'administration : un réseau dédié est conseillé")
        if N and any(ipaddress.ip_interface(n["ip"]).network != ipaddress.ip_interface(N[0]["ip"]).network
                     for n in N if cidr_hote_ok(n["ip"]) and cidr_hote_ok(N[0]["ip"])):
            avis("les nœuds ne sont pas dans le même réseau d'administration")
    else:
        for cle, nom in (("ha_ressources", "haute disponibilité"), ("replications", "réplication ZFS")):
            if p[cle]:
                err(f"{nom} : demande un cluster", "type")
        if C["actif"]:
            err("Ceph : demande un cluster (3 nœuds ou plus)", "type")
    noms = [n["nom"] for n in N]
    if p["ha"]["politique"] not in ("freeze", "failover", "conditional", "migrate"):
        err("ha.policy : freeze, failover, conditional ou migrate", "ha")
    if p["ha_ressources"] and len(N) + bool(p["cluster"]["qdevice"]) < 3:
        err("haute disponibilité : au moins 3 votes nécessaires (3 nœuds, ou 2 nœuds et un QDevice)", "qdevice", "nombre")
    for h in p["ha_ressources"]:
        if set(h) - {"ressource", "noeuds"} or not re.fullmatch(r"(vm|ct):[1-9]\d{2,8}", str(h.get("ressource"))):
            err(f"ressource HA invalide : {h.get('ressource')} (attendu : vm:100 ou ct:101)")
        for x in h.get("noeuds", []):
            if x not in noms:
                err(f"ressource HA {h.get('ressource')} : nœud inconnu « {x} »")
    zfs = fs == "zfs" or p["donnees"]["type"] == "zfs"
    if p["replications"] and not zfs:
        err("réplication : demande un stockage ZFS local sur les nœuds", "fs", "donnees")
    for r in p["replications"]:
        if set(r) - {"id", "cible", "horaire"} or not isinstance(r.get("id"), int) or not 100 <= r["id"] <= 999999999:
            err(f"réplication : numéro de VM invalide « {r.get('id')} »")
        if r.get("cible") not in noms:
            err(f"réplication de {r.get('id')} : nœud cible inconnu « {r.get('cible')} »")
        if not re.fullmatch(r"[\w*/:.,\- ]{1,60}", r.get("horaire", "*/15")):
            err(f"réplication de {r.get('id')} : horaire invalide")

    # --- données locales et Ceph
    X = p["donnees"]
    if X["type"] not in ("aucun", "zfs", "lvmthin", "ext4", "xfs"):
        err("data.type : none, zfs, lvmthin, ext4 ou xfs", "donnees")
    elif X["type"] != "aucun":
        if not IDENT.fullmatch(X["nom"]) or X["nom"] in ("local", "local-lvm", "local-zfs", "rpool", "pve"):
            err(f"nom du stockage de données invalide ou réservé : « {X['nom']} »", "donnees_nom")
        if not any(n["donnees"] for n in N):
            err("stockage de données : aucun disque choisi", *[f"ddonnees-{i}" for i in range(len(N))], "donnees")
        for i, n in enumerate(N):
            nb = len(n["donnees"])
            if X["type"] == "zfs":
                mini = RAID_DONNEES.get(X["raid"])
                if mini is None:
                    err("data.raid : " + ", ".join(RAID_DONNEES), "donnees_raid")
                    break
                if nb and (nb < mini or (X["raid"] == "single" and nb > 1) or (X["raid"] == "raid10" and nb % 2)):
                    err(f"{n['nom']} : ZFS {X['raid']} impossible avec {nb} disque(s) de données", "donnees_raid", f"ddonnees-{i}")
            elif nb > 1:
                err(f"{n['nom']} : un seul disque de données possible en {X['type']} ; choisissez ZFS pour un RAID", f"ddonnees-{i}", "donnees")
    elif any(n["donnees"] for n in N):
        err("des disques de données sont choisis, mais data.type vaut « none »", "donnees")
    if C["actif"]:
        if len(N) < 3:
            err("Ceph : au moins 3 nœuds (documentation Proxmox)", "nombre", "ceph")
        if C["version"] and C["version"] not in versions.CEPH.get(maj, []):
            err(f"Ceph {C['version']} indisponible sur Proxmox VE {maj} ; valeurs : " + ", ".join(versions.CEPH.get(maj, [])), "ceph_version")
        avec = [n for n in N if n["osd"]]
        if not 1 <= C["taille"] <= 7 or not 1 <= C["taille_min"] <= C["taille"]:
            err("Ceph : taille entre 1 et 7, taille_min entre 1 et taille", "ceph_taille")
        if len(avec) < C["taille"]:
            err(f"Ceph : {C['taille']} copies demandent des disques sur {C['taille']} nœuds, {len(avec)} en ont", "ceph_taille", *[f"osd-{i}" for i, n in enumerate(N) if not n["osd"]], "ceph")
        if C["taille"] < 3 or C["taille_min"] < 2:
            avis("Ceph : 3 copies et un minimum de 2 sont conseillés, sinon risque de perte de données")
        if 0 < sum(len(n["osd"]) for n in N) < 12:
            avis("Ceph : Proxmox conseille au moins 12 disques (OSD) répartis également")
        if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_.-]*[A-Za-z0-9]", C["pool"]):
            err("Ceph : nom de pool invalide", "ceph_pool")
        if modele.vlan_role(p, "ceph-interne") and not modele.vlan_role(p, "ceph-public"):
            err("Ceph : le réseau interne demande aussi un réseau public", "vlans")
        if not modele.vlan_role(p, "ceph-public"):
            avis("Ceph utilisera le réseau d'administration : un réseau dédié de 10 Gbit/s ou plus est conseillé")
    elif any(n["osd"] or n["osd_db"] for n in N):
        err("des disques Ceph sont choisis, mais Ceph est désactivé", "ceph", "nombre", "type")

    # --- stockages distants et sauvegarde
    ids = [s.get("id", "") for s in p["stockages"]] + ([p["sauvegarde"]["id"]] if p["sauvegarde"]["actif"] else [])
    ids += [X["nom"]] if X["type"] != "aucun" else []
    ids += [C["pool"]] + (["cephfs"] if C["cephfs"] else []) if C["actif"] else []
    for x in _doublons(ids):
        err(f"identifiant de stockage en double : {x}", "stockages", "donnees_nom", "ceph_pool")
    for s in p["stockages"]:
        t = f"stockage {s.get('id', '?')}"
        if not IDENT.fullmatch(s.get("id", "")):
            err(f"{t} : identifiant invalide", "stockages")
        if s.get("type") not in STOCKAGES:
            err(f"{t} : type inconnu ; valeurs : " + ", ".join(STOCKAGES), "stockages")
            continue
        if set(s) - CHAMPS_STOCKAGE:
            err(f"{t} : champ inconnu " + ", ".join(sorted(set(s) - CHAMPS_STOCKAGE)), "stockages")
        for c in STOCKAGES[s["type"]]:
            if not str(s.get(c, "")).strip():
                err(f"{t} : « {nom_fichier('stockages', c)} » manquant", "stockages")
        if s["type"] == "nfs" and not s.get("export", "/").startswith("/"):
            err(f"{t} : l'export NFS commence par « / »", "stockages")
        if s["type"] == "iscsi" and not re.match(r"(iqn|eui|naa)\.", s.get("cible", "iqn.")):
            err(f"{t} : la cible iSCSI commence par iqn., eui. ou naa.", "stockages")
        if s["type"] in ("iscsi", "san-lvm") and s.get("lvm") is False:
            avis(f"{t} : sans LVM, chaque VM utilise directement un LUN entier")
    B = p["sauvegarde"]
    if B["actif"]:
        for c in ("serveur", "datastore", "utilisateur"):
            if not B[c]:
                err(f"Proxmox Backup Server : « {nom_fichier('sauvegarde', c)} » manquant", {"serveur": "pbs_serveur", "datastore": "pbs_datastore", "utilisateur": "pbs_user"}[c])
        if not IDENT.fullmatch(B["id"]):
            err("Proxmox Backup Server : identifiant invalide")
        if B["utilisateur"] and not re.fullmatch(r"[^\s@!]+@[a-zA-Z0-9_.-]+(![\w.-]+)?", B["utilisateur"]):
            err("Proxmox Backup Server : utilisateur de la forme nom@pbs ou nom@pbs!jeton", "pbs_user")
        if B["empreinte"] and not re.fullmatch(r"([A-Fa-f0-9]{2}:){31}[A-Fa-f0-9]{2}", B["empreinte"]):
            err("Proxmox Backup Server : empreinte SHA-256 invalide (32 octets séparés par « : »)", "pbs_empreinte")
        if not B["empreinte"]:
            avis("Proxmox Backup Server : sans empreinte, seul un certificat reconnu sera accepté")
        if not re.fullmatch(r"(keep-(all|last|hourly|daily|weekly|monthly|yearly)=\d+,?)+", B["conservation"]):
            err("backup.retention : de la forme keep-daily=7,keep-weekly=4")
    return A


def vlans_cluster(p):
    return modele.vlan_role(p, "cluster")


def bloquant(anomalies):
    return [m for n, m in anomalies if n == "erreur"]
