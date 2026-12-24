"""Assistant : une liste d'étapes recalculée après chaque réponse. Le projet est enregistré à chaque étape."""
import glob
import ipaddress
import os
import subprocess

from . import iso, materiel, modele, validation as V, versions
from .tomlio import Erreur

AGREG = [("active-backup", "Secours : une carte active, l'autre prend le relais (aucun réglage du switch)"),
         ("802.3ad", "LACP 802.3ad : débit cumulé (switch à configurer en LACP)"),
         ("balance-xor", "balance-xor : répartition fixe (agrégat statique sur le switch)")]


class Etape:
    def __init__(self, cle, section, fonction, avancee=False):
        self.cle, self.section, self.fonction, self.avancee = cle, section, fonction, avancee


def empreinte_mdp(mdp):
    r = subprocess.run(["openssl", "passwd", "-6", "-stdin"], input=mdp + "\n", capture_output=True, text=True)
    if r.returncode:
        raise Erreur("openssl est nécessaire pour chiffrer le mot de passe")
    return r.stdout.strip()


def verif(test, message):
    return lambda x: None if test(x) else message


facultatif = lambda f: (lambda x: not x or f(x))


class Rappel:
    """Interface qui ajoute, au-dessus de chaque question, l'erreur à corriger."""

    def __init__(self, ui, note):
        self._ui, self._note = ui, note

    def __getattr__(self, nom):
        f = getattr(self._ui, nom)
        return f if nom == "message" else lambda titre, texte, *a, **k: f(titre, self._note + texte, *a, **k)


class Assistant:
    def __init__(self, ui, p, fichier):
        self.ui, self.p, self.fichier = ui, p, fichier
        self.titre = ""

    # --- aides : posent une question et rangent la réponse ; False = retour arrière
    def saisie(self, d, cle, texte, test=None, conv=str, defaut=None):
        def v(x):
            e = test(x) if test else None
            if e:
                return e
            try:
                conv(x)
            except ValueError:
                return "nombre attendu"
        actuel = d[cle] if d[cle] not in ("", []) else (defaut if defaut is not None else "")
        r = self.ui.saisie(self.titre, texte, " ".join(actuel) if isinstance(actuel, list) else actuel, v)
        if r is None:
            return False
        d[cle] = conv(r)
        return True

    def menu(self, d, cle, texte, options):
        r = self.ui.menu(self.titre, texte, options, d[cle])
        if r is None:
            return False
        d[cle] = r
        return True

    def ouinon(self, d, cle, texte):
        r = self.ui.ouinon(self.titre, texte, d[cle])
        if r is None:
            return False
        d[cle] = r
        return True

    # --- liste des étapes selon les réponses déjà données
    def etapes(self):
        p, E = self.p, []
        P, S, R, D, C, B, X = (p[k] for k in ("projet", "systeme", "reseau", "disques", "ceph", "sauvegarde", "donnees"))
        cluster = P["type"] == "cluster"
        fixe = R["mode"] == "fixe"

        def e(cle, section, f, avancee=False):
            E.append(Etape(cle, section, f, avancee))

        e("niveau", "Projet", self.niveau)
        e("type", "Projet", self.type_projet)
        e("version", "Projet", lambda: self.menu(P, "version_pve", "Version de Proxmox VE à installer.\nLa plus récente est conseillée.",
                                                 [(v, f"Proxmox VE {v}") for v in iso.versions_disponibles()]))
        e("site", "Projet", lambda: self.saisie(P, "site", "Code du site, utilisé dans le nom des VLAN (ex. PARIS1).",
                                                verif(lambda x: x.isalnum() and x.isascii() and len(x) <= 12, "12 lettres ou chiffres au plus"), str.upper), True)
        e("domaine", "Projet", lambda: self.saisie(P, "domaine", "Domaine DNS interne des serveurs (ex. lan, entreprise.local).",
                                                   verif(V.domaine_ok, "domaine invalide"), str.lower))
        e("pays", "Système", lambda: self.saisie(S, "pays", "Pays (code à deux lettres : fr, be, ch, ca...).",
                                                 verif(lambda x: len(x) == 2 and x.isalpha() and x.isascii(), "deux lettres"), str.lower), True)
        e("clavier", "Système", lambda: self.menu(S, "clavier", "Clavier de la console.", [(k, k) for k in ["fr", "fr-be", "fr-ch", "fr-ca"]
                                                  + [k for k in V.CLAVIERS if not k.startswith("fr")]]), True)
        e("fuseau", "Système", lambda: self.saisie(S, "fuseau", "Fuseau horaire.", verif(
            lambda x: os.path.isfile(f"/usr/share/zoneinfo/{x}") if os.path.isdir("/usr/share/zoneinfo/Europe") else "/" in x, "fuseau inconnu")), True)
        e("email", "Système", lambda: self.saisie(S, "email", "Adresse e-mail de l'administrateur (alertes de Proxmox).",
                                                  verif(lambda x: x.count("@") == 1 and "." in x.split("@")[1] and " " not in x, "adresse invalide")))
        e("motdepasse", "Système", self.mot_de_passe)
        e("ssh", "Système", self.cle_ssh)
        e("depot", "Système", lambda: self.menu(S, "depot", "Source des mises à jour Proxmox.", [
            ("no-subscription", "Sans abonnement (gratuit, tests et usage non critique)"),
            ("enterprise", "Entreprise (abonnement payant requis, conseillé en production)")]))
        e("fin", "Système", lambda: self.menu(S, "fin", "Une fois l'installation terminée, le serveur doit :", [
            ("reboot", "Redémarrer (retirez la clé USB, sinon l'installation recommence)"), ("power-off", "S'éteindre (plus sûr avec une clé USB)")]))
        e("nombre", "Nœuds", self.nombre)

        if not cluster:
            e("mode", "Réseau", self.mode)
        if fixe:
            e("reseau_admin", "Réseau", self.premiere_ip)
            e("passerelle", "Réseau", lambda: self.saisie(R, "passerelle", "Passerelle (adresse de la box ou du routeur).", verif(V.ip_ok, "adresse IP invalide"),
                                                          defaut=self.passerelle_probable()))
            e("dns", "Réseau", lambda: self.saisie(R, "dns", "Serveurs DNS, un à trois, séparés par des espaces.", verif(
                lambda x: 1 <= len(x.split()) <= 3 and all(map(V.ip_ok, x.split())), "une à trois adresses IP"), str.split, defaut=R["passerelle"]))
        e("agregation", "Réseau", lambda: self.menu(R, "agregation", "Regrouper plusieurs cartes réseau pour l'administration et les VM ?\n"
                                                    "Demande au moins 2 cartes par serveur et l'ISO 9.3 ou plus récente.",
                                                    [("aucune", "Non, une seule carte")] + AGREG))
        if R["agregation"] in ("802.3ad", "balance-xor"):
            e("hachage", "Réseau", lambda: self.menu(R, "hachage", "Répartition du trafic entre les cartes.", [
                ("layer3+4", "layer3+4 : par connexion (meilleure répartition)"), ("layer2+3", "layer2+3 : par adresses MAC et IP"),
                ("layer2", "layer2 : par adresse MAC")]), True)
        e("second", "Réseau", lambda: self.ouinon(R, "second_pont", "Ajouter un second réseau physique séparé (pont vmbr1) ?\n"
                                                  "Utile pour Ceph, le stockage ou Corosync sur d'autres cartes."))
        if R["second_pont"]:
            e("second_agreg", "Réseau", lambda: self.menu(R, "second_agregation", "Regrouper les cartes de ce second réseau ?",
                                                          [("aucune", "Non, une seule carte")] + AGREG))
            e("second_mtu", "Réseau", lambda: self.saisie(R, "second_mtu", "MTU du second réseau : 1500, ou 9000 (jumbo) si le switch l'accepte partout.",
                                                          verif(lambda x: x.isdigit() and 1280 <= int(x) <= 9216, "entre 1280 et 9216"), int), True)
        if fixe:
            e("vlan_admin", "VLAN", self.vlan_admin)
            e("vlans", "VLAN", self.vlans)
            for v in [v for v in p["vlans"] if v["role"] != "admin"]:
                e(f"vlan-{v['role']}-{v['id']}", "VLAN", lambda v=v: self.vlan(v))
            if p["vlans"]:
                e("nomenclature", "VLAN", lambda: self.saisie(p["nomenclature"], "modele", "Modèle des noms de VLAN.\n{site}, {role} et {id} seront remplacés, "
                                                              "ex. PARIS1-STOCKAGE-50.", verif(lambda x: "{id}" in x or "{role}" in x, "utilisez au moins {role} ou {id}")), True)

        e("fs", "Disques", self.systeme_fichiers)
        if D["fs"] in ("zfs", "btrfs"):
            e("raid", "Disques", self.raid)
            e("compress", "Disques", lambda: self.menu(D, "compress", "Compression.", [(c, c) for c in V.COMPRESSION[D["fs"]]]), True)
        if D["fs"] == "zfs":
            e("arc", "Disques", lambda: self.saisie(D, "arc_max", "Mémoire maximale du cache ZFS, en Mio (0 = réglage de Proxmox).",
                                                    verif(str.isdigit, "nombre entier"), int), True)
        if D["fs"] in ("ext4", "xfs"):
            e("swap", "Disques", lambda: self.saisie(D, "swapsize", "Taille du swap en Gio (-1 = automatique, 0 = aucun).",
                                                     verif(lambda x: x.lstrip("-").isdigit() and int(x) >= -1, "nombre entier"), int), True)
            e("maxroot", "Disques", lambda: self.saisie(D, "maxroot", "Taille maximale de la partition système en Gio (0 = automatique).",
                                                        verif(str.isdigit, "nombre entier"), int), True)
            e("maxvz", "Disques", lambda: self.saisie(D, "maxvz", "Taille maximale du volume LVM-thin des VM en Gio (-1 = tout l'espace, 0 = pas de volume).",
                                                      verif(lambda x: x.lstrip("-").isdigit() and int(x) >= -1, "nombre entier"), int), True)
        e("hdsize", "Disques", lambda: self.saisie(D, "hdsize", "Place utilisée sur les disques système en Gio (0 = tout le disque).",
                                                   verif(str.isdigit, "nombre entier"), int), True)
        e("donnees", "Disques", self.donnees)
        if X["type"] == "zfs":
            e("donnees_raid", "Disques", lambda: self.menu(X, "raid", "Niveau RAID du stockage de données.", [
                ("single", "Aucun (1 disque)"), ("mirror", "Miroir (2 disques ou plus)"), ("raid10", "RAID10 (4 disques, 6...)"),
                ("raidz", "RAIDZ1 (3 disques ou plus)"), ("raidz2", "RAIDZ2 (4 disques ou plus)"), ("raidz3", "RAIDZ3 (5 disques ou plus)")]))
        if X["type"] != "aucun":
            e("donnees_nom", "Disques", lambda: self.saisie(X, "nom", "Nom du stockage de données dans Proxmox.",
                                                            verif(V.IDENT.fullmatch, "lettres, chiffres et tirets"), str))
        if cluster and len(p["noeuds"]) >= 3:
            e("ceph", "Ceph", self.ceph)
        if C["actif"]:
            vs = self.versions_ceph()
            e("ceph_version", "Ceph", lambda: self.menu(C, "version", "Version de Ceph.", [(v, v.capitalize() + (" (conseillée)" if v == vs[0] else "")) for v in vs]), True)
            e("ceph_taille", "Ceph", lambda: self.saisie(C, "taille", "Nombre de copies de chaque donnée (3 conseillé).",
                                                         verif(lambda x: x.isdigit() and 2 <= int(x) <= 7, "entre 2 et 7"), int), True)
            e("ceph_pool", "Ceph", lambda: self.saisie(C, "pool", "Nom du pool RBD pour les disques des VM.", verif(V.IDENT.fullmatch, "lettres, chiffres et tirets")), True)
            e("cephfs", "Ceph", lambda: self.ouinon(C, "cephfs", "Créer aussi un CephFS (dossier partagé pour les ISO, modèles et sauvegardes) ?"))

        for i, n in enumerate(p["noeuds"]):
            e(f"materiel-{i}", f"Nœud {i + 1}", lambda n=n: self.materiel(n))
            e(f"nom-{i}", f"Nœud {i + 1}", lambda n=n: self.nom_noeud(n))
            if fixe and i:
                e(f"ip-{i}", f"Nœud {i + 1}", lambda n=n: self.saisie(n, "ip", f"Adresse IP de {n['nom']}, avec son masque.", verif(V.cidr_hote_ok, "ex. 192.168.1.12/24")))
            e(f"cartes-{i}", f"Nœud {i + 1}", lambda n=n: self.cartes(n, "cartes", R["agregation"] != "aucune", "administration (vmbr0)"))
            if R["second_pont"]:
                e(f"cartes2-{i}", f"Nœud {i + 1}", lambda n=n: self.cartes(n, "cartes2", R["second_agregation"] != "aucune", "second réseau (vmbr1)"))
            e(f"disques-{i}", f"Nœud {i + 1}", lambda n=n: self.disques(n, "disques", "SYSTÈME : ils seront ENTIÈREMENT EFFACÉS à l'installation"))
            if X["type"] != "aucun":
                e(f"ddonnees-{i}", f"Nœud {i + 1}", lambda n=n: self.disques(n, "donnees", f"du stockage « {X['nom']} » (effacés en post-installation)", True))
            if C["actif"]:
                e(f"osd-{i}", f"Nœud {i + 1}", lambda n=n: self.disques(n, "osd", "de Ceph (OSD, effacés en post-installation)", True))
            if S["depot"] == "enterprise" and self.abonnement_possible():
                e(f"abo-{i}", f"Nœud {i + 1}", lambda n=n: self.saisie(n, "abonnement", f"Clé d'abonnement de {n['nom']} (vide = à saisir plus tard)."))

        if cluster:
            e("cluster_nom", "Cluster", lambda: self.saisie(p["cluster"], "nom", "Nom du cluster (15 caractères au plus). Il ne pourra plus être changé.",
                                                            verif(lambda x: 0 < len(x) <= 15 and x.replace("-", "").isalnum() and x[0] != "-", "lettres, chiffres et tirets"),
                                                            defaut=P["nom"].replace("_", "-")[:15].strip("-")))
            if len(p["noeuds"]) % 2 == 0:
                e("qdevice", "Cluster", lambda: self.saisie(p["cluster"], "qdevice", "Nombre pair de nœuds : un QDevice (petite machine Debian extérieure) évite le blocage "
                                                            "si la moitié tombe.\nSon adresse IP, ou vide pour s'en passer.", verif(facultatif(V.ip_ok), "adresse IP invalide")))
            e("ha", "Cluster", lambda: self.menu(p["ha"], "politique", "Quand on éteint ou redémarre un nœud, les VM en haute disponibilité :", [
                ("conditional", "Repartent ailleurs si extinction, attendent si redémarrage (défaut)"), ("migrate", "Migrent d'abord vers un autre nœud"),
                ("failover", "Repartent toujours ailleurs"), ("freeze", "Restent sur le nœud")]), True)
        e("stockages", "Stockage", self.stockages)
        e("pbs", "Sauvegarde", lambda: self.ouinon(B, "actif", "Brancher un Proxmox Backup Server existant et programmer les sauvegardes ?"))
        if B["actif"]:
            e("pbs_serveur", "Sauvegarde", lambda: self.saisie(B, "serveur", "Adresse du Proxmox Backup Server.", verif(bool, "obligatoire")))
            e("pbs_datastore", "Sauvegarde", lambda: self.saisie(B, "datastore", "Nom du datastore.", verif(bool, "obligatoire")))
            e("pbs_user", "Sauvegarde", lambda: self.saisie(B, "utilisateur", "Utilisateur ou jeton : nom@pbs ou nom@pbs!jeton.\nLe secret sera demandé en post-installation, "
                                                            "il n'est jamais enregistré.", verif(lambda x: "@" in x, "nom@pbs ou nom@pbs!jeton")))
            e("pbs_empreinte", "Sauvegarde", lambda: self.saisie(B, "empreinte", "Empreinte SHA-256 du certificat (tableau de bord de PBS, « Show Fingerprint »).\n"
                                                                 "Vide si son certificat est reconnu.", verif(facultatif(lambda x: len(x) == 95 and x.count(":") == 31), "32 octets séparés par « : »")))
            e("pbs_horaire", "Sauvegarde", lambda: self.saisie(B, "horaire", "Horaire des sauvegardes (ex. 02:00, ou « sat 03:00 »).", verif(bool, "obligatoire")))
        return E

    # --- étapes particulières
    def niveau(self):
        a = self.p.setdefault("assistant", {})
        r = self.ui.menu(self.titre, "Bienvenue. Quel niveau de détail ?\nLe projet est enregistré à chaque étape : vous pouvez quitter et reprendre plus tard.",
                         [("rapide", "Rapide : les questions essentielles, bons réglages par défaut"), ("complet", "Complet : tous les réglages")],
                         "complet" if a.get("complet") else "rapide")
        if r is None:
            return False
        a["complet"] = r == "complet"
        return True

    def type_projet(self):
        if not self.menu(self.p["projet"], "type", "Que voulez-vous installer ?", [
                ("autonome", "Serveur(s) autonome(s)"), ("cluster", "Cluster de plusieurs nœuds (migration, haute disponibilité, Ceph)")]):
            return False
        if self.p["projet"]["type"] == "cluster":
            self.p["reseau"]["mode"] = "fixe"
        else:       # ces réglages n'existent que pour un cluster
            self.sans_ceph()
            self.p["vlans"] = [v for v in self.p["vlans"] if v["role"] in ("admin", "stockage", "sauvegarde", "vm")]
        return True

    def mot_de_passe(self):
        S = self.p["systeme"]
        while True:
            if S["mot_de_passe_hash"]:
                r = self.ui.menu(self.titre, "Un mot de passe root est déjà enregistré (chiffré).", [("garder", "Le garder"), ("changer", "Le changer")], "garder")
                if r is None:
                    return False
                if r == "garder":
                    return True
            a = self.ui.secret(self.titre, "Mot de passe root des serveurs (10 caractères au moins).\nSeule son empreinte chiffrée est enregistrée.")
            if a is None:
                return False
            if len(a) < 10:
                self.ui.message("À corriger", "10 caractères au moins.")
            elif a != self.ui.secret(self.titre, "Confirmez le mot de passe."):
                self.ui.message("À corriger", "Les deux saisies sont différentes.")
            else:
                S["mot_de_passe_hash"] = empreinte_mdp(a)
                return True

    def cle_ssh(self):
        S = self.p["systeme"]
        trouvees = []
        for f in sorted(glob.glob(os.path.expanduser("~/.ssh/*.pub"))):
            with open(f, errors="replace") as h:
                t = h.read().strip()
            if t.startswith(("ssh-", "ecdsa-", "sk-")) and "\n" not in t:
                trouvees.append((t, f"{os.path.basename(f)}  {t.split()[0]}"))
        trouvees += [(k, k[:50]) for k in S["cles_ssh"] if k not in [t for t, _ in trouvees]]
        if trouvees:
            r = self.ui.cases(self.titre, "Clés SSH autorisées à se connecter en root.\nIl en faut une pour la post-installation automatique.", trouvees,
                              S["cles_ssh"] or [trouvees[0][0]])
            if r is None:
                return False
            S["cles_ssh"] = r
            return True
        r = self.ui.menu(self.titre, "Aucune clé SSH sur cette machine. Elle sert à la post-installation automatique.", [
            ("creer", "En créer une (~/.ssh/id_ed25519)"), ("coller", "Coller une clé publique"), ("sans", "Continuer sans")], "creer")
        if r == "creer":
            f = os.path.expanduser("~/.ssh/id_ed25519")
            os.makedirs(os.path.dirname(f), mode=0o700, exist_ok=True)
            if not os.path.exists(f):
                subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", f], check=True)
            with open(f + ".pub") as h:
                S["cles_ssh"] = [h.read().strip()]
        elif r == "coller":
            k = self.ui.saisie(self.titre, "Clé publique (ssh-ed25519 AAAA...).", "", verif(lambda x: x.startswith(("ssh-", "ecdsa-")), "clé publique attendue"))
            if k is None:
                return False
            S["cles_ssh"] = [k]
        return r is not None

    def nombre(self):
        p, cluster = self.p, self.p["projet"]["type"] == "cluster"
        mini = 2 if cluster else 1
        r = self.ui.saisie(self.titre, "Nombre de nœuds du cluster.\n3 au moins pour la haute disponibilité et Ceph ; un nombre impair est préférable." if cluster
                           else "Nombre de serveurs à installer avec ces réglages.", max(len(p["noeuds"]), 3 if cluster else 1),
                           verif(lambda x: x.isdigit() and mini <= int(x) <= 32, f"entre {mini} et 32"))
        if r is None:
            return False
        nb = int(r)
        if nb < len(p["noeuds"]) and not self.ui.ouinon(self.titre, f"Supprimer du projet : {', '.join(n['nom'] for n in p['noeuds'][nb:])} ?", False):
            return False
        del p["noeuds"][nb:]
        while len(p["noeuds"]) < nb:
            p["noeuds"].append(modele.noeud(nom=f"pve{len(p['noeuds']) + 1:02d}"))
        if nb < 3:
            self.sans_ceph()
        return True

    def sans_ceph(self):
        self.p["ceph"]["actif"] = False
        for n in self.p["noeuds"]:
            n["osd"], n["osd_db"] = [], ""

    def ceph(self):
        if not self.ouinon(self.p["ceph"], "actif", "Installer Ceph (stockage réparti entre les nœuds) ?\nDemande 3 nœuds, des disques dédiés "
                           "et un réseau rapide (10 Gbit/s ou plus)."):
            return False
        if not self.p["ceph"]["actif"]:
            self.sans_ceph()
        return True

    def mode(self):
        R = self.p["reseau"]
        if not self.menu(R, "mode", "Adresse IP du ou des serveurs.", [
                ("fixe", "Adresse fixe (conseillé)"), ("dhcp", "Donnée par le DHCP pendant l'installation, puis figée")]):
            return False
        if R["mode"] == "dhcp":         # les VLAN où le serveur a une adresse demandent une adresse fixe
            R["vlan_admin"] = 0
            self.p["vlans"] = [v for v in self.p["vlans"] if v["role"] == "vm"]
        return True

    def abonnement_possible(self):
        try:
            return versions.gere(self.p["projet"]["version_pve"], "abonnement")
        except Erreur:
            return False

    def versions_ceph(self):
        try:
            return versions.CEPH[versions.majeure(self.p["projet"]["version_pve"])]
        except (Erreur, KeyError):          # version de Proxmox invalide : signalée par les contrôles
            return versions.CEPH[max(versions.CEPH)]

    def premiere_ip(self):
        N = self.p["noeuds"]
        if not self.saisie(N[0], "ip", f"Adresse IP {'du premier nœud' if len(N) > 1 else 'du serveur'}, avec son masque (ex. 192.168.1.11/24)." +
                           ("\nLes nœuds suivants recevront les adresses qui suivent, modifiables ensuite." if len(N) > 1 else ""),
                           verif(V.cidr_hote_ok, "adresse et masque attendus, ex. 192.168.1.11/24")):
            return False
        base = ipaddress.ip_interface(N[0]["ip"])
        pris = {n["ip"].split("/")[0] for n in N}
        for i, n in enumerate(N[1:], 1):
            if not V.cidr_hote_ok(n["ip"]) or ipaddress.ip_interface(n["ip"]).network != base.network:
                a = f"{base.ip + i}/{base.network.prefixlen}"
                n["ip"] = a if V.cidr_hote_ok(a) and base.ip + i in base.network and str(base.ip + i) not in pris else ""
        return True

    def passerelle_probable(self):
        try:
            r = ipaddress.ip_interface(self.p["noeuds"][0]["ip"]).network
            return str(r.network_address + 1)
        except (ValueError, IndexError):
            return ""

    def vlan_admin(self):
        p = self.p
        if not self.saisie(p["reseau"], "vlan_admin", "VLAN de l'administration des serveurs.\n0 = pas d'étiquette (cas courant). Sinon le port du switch doit laisser "
                           "passer ce VLAN étiqueté, et l'ISO 9.3 ou plus récente est nécessaire.",
                           verif(lambda x: x == "0" or x.isdigit() and 2 <= int(x) <= 4094, "0, ou un numéro de 2 à 4094"), int):
            return False
        p["vlans"] = [v for v in p["vlans"] if v["role"] != "admin"]
        if p["reseau"]["vlan_admin"]:
            p["vlans"].insert(0, {"id": p["reseau"]["vlan_admin"], "role": "admin"})
        return True

    def vlans(self):
        p = self.p
        cluster = p["projet"]["type"] == "cluster"
        O = [(r, f"{lib} (VLAN {vid} proposé)") for r, (lib, vid, _) in modele.ROLES.items()
             if r not in ("admin", "vm") and (cluster or r in ("stockage", "sauvegarde"))]
        O.append(("vm", "Réseaux des machines virtuelles"))
        coches = {v["role"] for v in p["vlans"]}
        r = self.ui.cases(self.titre, "Quels réseaux séparer dans des VLAN ?\nLaissez vide si votre switch ne gère pas les VLAN.", O, coches)
        if r is None:
            return False
        p["vlans"] = [v for v in p["vlans"] if v["role"] == "admin" or v["role"] in r]
        for role in r:
            if role != "vm" and role not in coches:
                vid = modele.ROLES[role][1]
                pont = "vmbr1" if p["reseau"]["second_pont"] and role in ("ceph-public", "ceph-interne", "stockage", "migration") else "vmbr0"
                p["vlans"].append({"id": vid, "role": role, "reseau": f"10.10.{vid}.0/24", "pont": pont})
        if "vm" in r:
            actuels = " ".join(str(v["id"]) for v in p["vlans"] if v["role"] == "vm") or "100"
            n = self.ui.saisie(self.titre, "Numéros des VLAN pour les VM, séparés par des espaces.", actuels, verif(
                lambda x: x.split() and all(i.isdigit() and 2 <= int(i) <= 4094 for i in x.split()) and len(set(x.split())) == len(x.split()), "numéros de 2 à 4094"))
            if n is None:
                return False
            ids = [int(i) for i in n.split()]
            garde = {v["id"]: v for v in p["vlans"] if v["role"] == "vm"}
            p["vlans"] = [v for v in p["vlans"] if v["role"] != "vm"] + [garde.get(i, {"id": i, "role": "vm", "pont": "vmbr0"}) for i in ids]
        return True

    def vlan(self, v):
        lib = modele.ROLES[v["role"]][0]
        v.setdefault("pont", "vmbr0")
        if self.p["reseau"]["second_pont"]:
            if not self.menu(v, "pont", f"{lib} : quel réseau physique ?", [("vmbr0", "vmbr0 : cartes d'administration"), ("vmbr1", "vmbr1 : second réseau")]):
                return False
        else:
            v["pont"] = "vmbr0"
        if v["role"] == "vm":
            v.setdefault("nom", "")
            ok = self.saisie(v, "nom", f"Nom du VLAN {v['id']} des machines virtuelles.", verif(facultatif(lambda x: len(x) <= 40), "40 caractères au plus"),
                             defaut=modele.nom_vlan(self.p, {**v, "nom": ""}))
            return ok
        sans = v["pont"] == "vmbr1"
        if not self.saisie(v, "id", f"{lib} : numéro du VLAN" + (" (0 = pas d'étiquette, réseau dédié)." if sans else "."),
                           verif(lambda x: x.isdigit() and (2 <= int(x) <= 4094 or sans and x == "0"), "numéro de 2 à 4094"), int):
            return False
        v.setdefault("reseau", f"10.10.{v['id'] % 256}.0/24")
        return self.saisie(v, "reseau", f"{lib} : adresse du réseau.\nChaque nœud y prendra le même dernier numéro que son adresse d'administration.",
                           verif(V.reseau_ok, "ex. 10.10.20.0/24"))

    def systeme_fichiers(self):
        D, avant = self.p["disques"], self.p["disques"]["fs"]
        if not self.menu(D, "fs", "Disques système : organisation.", [
                ("ext4", "ext4 + LVM-thin : 1 disque, ou RAID fait par une carte matérielle"), ("zfs", "ZFS : RAID logiciel (miroir...), instantanés, réplication"),
                ("xfs", "xfs + LVM-thin : 1 disque, ou RAID matériel"), ("btrfs", "Btrfs : aperçu technologique")]):
            return False
        if D["fs"] != avant or D["raid"] not in V.RAID[D["fs"]]:
            D["raid"] = "raid1" if D["fs"] in ("zfs", "btrfs") else ""
            D["compress"] = "on" if D["fs"] == "zfs" else "off"
        return True

    def raid(self):
        T = {"raid0": "RAID0 : aucune protection (ou 1 seul disque)", "raid1": "RAID1 : miroir, 2 disques (conseillé)", "raid10": "RAID10 : 4 disques ou plus, rapide",
             "raidz-1": "RAIDZ1 : 3 disques ou plus, 1 panne supportée", "raidz-2": "RAIDZ2 : 4 disques ou plus, 2 pannes", "raidz-3": "RAIDZ3 : 5 disques ou plus, 3 pannes"}
        return self.menu(self.p["disques"], "raid", "Niveau RAID des disques système.", [(r, T[r]) for r in V.RAID[self.p["disques"]["fs"]]])

    def donnees(self):
        ok = self.menu(self.p["donnees"], "type", "Autres disques locaux à préparer pour les VM ? (créés en post-installation)", [
            ("aucun", "Non"), ("zfs", "ZFS (RAID logiciel, réplication possible)"), ("lvmthin", "LVM-thin (1 disque)"),
            ("ext4", "Dossier ext4 (1 disque : ISO, sauvegardes)"), ("xfs", "Dossier xfs (1 disque)")])
        if ok and self.p["donnees"]["type"] == "aucun":
            for n in self.p["noeuds"]:
                n["donnees"] = []
        return ok

    def materiel(self, n):
        inv = materiel.lire(self.fichier, n["nom"])
        O = [("garder", "Garder l'inventaire enregistré")] if inv else []
        O += [("manuel", "Saisir à la main (MAC et disques)"), ("ssh", "Le détecter par SSH (serveur déjà démarré sous Linux)"),
              ("fichier", "Lire un fichier créé par tools/inventory.sh sur le serveur"), ("local", "Détecter CETTE machine (c'est elle qui sera installée)")]
        while True:
            r = self.ui.menu(self.titre, f"Matériel de {n['nom']} : disques et cartes réseau.", O, "garder" if inv else "manuel")
            if r is None:
                return False
            try:
                if r == "manuel" and inv:
                    os.unlink(materiel.chemin(self.fichier, n["nom"]))
                if r in ("garder", "manuel"):
                    return True
                if r == "local":
                    i = materiel.detecter()
                else:
                    x = self.ui.saisie(self.titre, "Connexion SSH (ex. root@192.168.1.50)." if r == "ssh" else "Chemin du fichier JSON.", "", verif(bool, "obligatoire"))
                    if x is None:
                        continue
                    if r == "ssh":
                        i = materiel.detecter(x)
                    else:
                        with open(os.path.expanduser(x)) as f:
                            i = materiel.analyser(f.read())
                materiel.enregistrer(self.fichier, n["nom"], i)
                self.ui.message(self.titre, "Disques :\n" + "\n".join("  " + materiel.libelle_disque(d) for d in i["disques"]) +
                                "\n\nCartes réseau :\n" + "\n".join("  " + materiel.libelle_carte(c) for c in i["cartes"]))
                return True
            except (Erreur, OSError) as ex:
                self.ui.message("Détection impossible", str(ex))

    def nom_noeud(self, n):
        avant = n["nom"]
        autres = [x["nom"] for x in self.p["noeuds"] if x is not n]
        if not self.saisie(n, "nom", "Nom du serveur (minuscules, chiffres, tirets). Difficile à changer ensuite.",
                           lambda x: "nom invalide" if not V.HOTE.fullmatch(x) or x.isdigit() else "nom déjà pris" if x in autres else None):
            return False
        if n["nom"] != avant and os.path.exists(materiel.chemin(self.fichier, avant)):
            os.replace(materiel.chemin(self.fichier, avant), materiel.chemin(self.fichier, n["nom"]))
        return True

    def cartes(self, n, cle, plusieurs, usage):
        inv = materiel.lire(self.fichier, n["nom"])
        texte = f"{n['nom']} : carte(s) réseau pour {usage}."
        if inv and inv["cartes"]:
            O = [(c["mac"].lower(), materiel.libelle_carte(c)) for c in inv["cartes"]]
            if not plusieurs:
                r = self.ui.menu(self.titre, texte, O, n[cle][0] if n[cle] else next((c["mac"].lower() for c in inv["cartes"] if c["lien"]), None))
                r = None if r is None else [r]
            else:
                r = self.ui.cases(self.titre, texte + " Cochez-en au moins deux.", O, n[cle])
                while r is not None and len(r) < 2:
                    self.ui.message("À corriger", "Au moins deux cartes.")
                    r = self.ui.cases(self.titre, texte, O, r)
            if r is None:
                return False
            n[cle] = r
            return True
        seule = not plusieurs and cle == "cartes"

        def test(x):
            L = x.lower().replace("-", ":").split()
            if seule and L == ["*"] or not plusieurs and seule and self.p["reseau"]["mode"] == "dhcp" and not L:
                return None
            if len(L) < (2 if plusieurs else 1) or (not plusieurs and len(L) > 1):
                return "au moins deux adresses MAC" if plusieurs else "une seule carte"
            return None if all(modele.MAC.fullmatch(m) for m in L) else "adresse MAC attendue, ex. bc:24:11:aa:bb:cc"
        return self.saisie(n, cle, texte + ("\nAdresses MAC séparées par des espaces." if plusieurs else "\nSon adresse MAC" +
                           (", ou * pour la première carte (serveur à une seule carte)." if seule else ".")), test,
                           lambda x: x.lower().replace("-", ":").split(), defaut="*" if seule else None)

    def disques(self, n, cle, usage, facult=False):
        inv = materiel.lire(self.fichier, n["nom"])
        texte = f"{n['nom']} : disques {usage}."
        pris = [d for c in ("disques", "donnees", "osd") if c != cle for d in n[c]] if cle != "disques" else []
        if inv and inv["disques"]:
            O = [("serial:" + d["serie"] if d["serie"] and " " not in d["serie"] else d["nom"], materiel.libelle_disque(d)) for d in inv["disques"]]
            O = [(t, l) for t, l in O if t not in pris]
            r = self.ui.cases(self.titre, texte, O, n[cle]) if O else []
            while r == [] and not facult:
                self.ui.message("À corriger", "Choisissez au moins un disque.")
                r = self.ui.cases(self.titre, texte, O, [])
            if r is None:
                return False
            n[cle] = r
            return True

        def test(x):
            L = x.split()
            if not L and not facult:
                return "au moins un disque"
            if set(L) & set(pris):
                return "disque déjà utilisé : " + " ".join(set(L) & set(pris))
            return None if len(set(L)) == len(L) else "disque en double"
        nb = V.RAID[self.p["disques"]["fs"]].get(self.p["disques"]["raid"], 1) if cle == "disques" else 0
        return self.saisie(n, cle, texte + "\nNoms (sda, nvme0n1) ou numéros de série (serial:S4EWNX0), séparés par des espaces." + (f"\n{nb} disque(s) au minimum." if nb else
                           "\nVide = aucun."), test, str.split, defaut=" ".join(f"sd{x}" for x in "abcdefgh"[:nb]) if nb else None)

    def stockages(self):
        L = self.p["stockages"]
        while True:
            t = "\n".join(f"  {s['id']} : {s['type']} {s.get('serveur') or s.get('portail') or s.get('vg')}" for s in L) or "  aucun"
            r = self.ui.menu(self.titre, f"Stockages en réseau à brancher en post-installation :\n{t}", [
                ("suite", "Continuer")] + [("nfs", "Ajouter un partage NFS"), ("cifs", "Ajouter un partage Windows (SMB/CIFS)"),
                ("iscsi", "Ajouter une cible iSCSI"), ("san-lvm", "Ajouter un groupe LVM partagé (SAN Fibre Channel)")]
                + ([("retirer", "Retirer le dernier")] if L else []), "suite")
            if r is None:
                return False
            if r == "suite":
                return True
            if r == "retirer":
                L.pop()
                continue
            s = {"id": "", "type": r}
            Q = {"serveur": "Adresse du serveur.", "export": "Chemin exporté (ex. /volume1/proxmox).", "portail": "Portail iSCSI (adresse, port facultatif).",
                 "cible": "Cible iSCSI (iqn....).", "vg": "Groupe de volumes LVM déjà créé sur le SAN.", "partage": "Nom du partage.",
                 "utilisateur": "Utilisateur (mot de passe demandé en post-installation)."}
            if not self.saisie(s, "id", "Nom de ce stockage dans Proxmox (ex. nas1).", lambda x: "lettres, chiffres et tirets" if not V.IDENT.fullmatch(x)
                               else "nom déjà pris" if x in [y["id"] for y in L] + [self.p["donnees"]["nom"], "local", "local-lvm", "local-zfs"] else None):
                continue
            for c in V.STOCKAGES[r]:
                s[c] = ""
                if not self.saisie(s, c, Q[c], verif(bool, "obligatoire")):
                    break
            else:
                if r in ("nfs", "cifs"):
                    c = self.ui.cases(self.titre, "Contenu autorisé.", [("images", "Disques des VM"), ("rootdir", "Conteneurs"), ("backup", "Sauvegardes"),
                                                                       ("iso", "Images ISO"), ("vztmpl", "Modèles de conteneurs")], ["images", "backup", "iso"])
                    if not c:
                        continue
                    s["contenu"] = c
                if r == "iscsi":
                    b = self.ui.ouinon(self.titre, "Créer un LVM partagé sur ce LUN (conseillé) ?\nLe LUN devra être vide.")
                    if b is None:
                        continue
                    s["lvm"] = b
                L.append(s)

    # --- correction : seulement les questions liées aux erreurs
    def a_corriger(self, erreurs, faites=()):
        """Première question à poser pour ces erreurs, ou None."""
        E = {e.cle: e for e in self.etapes()}
        return next((E[c] for m in erreurs for c in m.questions if c in E and c not in faites), None)

    def corriger(self, controle):
        """Pose une fois chaque question liée à une erreur ; une erreur déjà réglée par une réponse précédente n'en pose plus.
        « controle » renvoie les erreurs restantes. Renvoie False si l'utilisateur revient en arrière dès la première question."""
        ui, faites, reprise = self.ui, [], None
        try:
            while True:
                erreurs = controle()
                e = next((x for x in self.etapes() if x.cle == reprise), None) or self.a_corriger(erreurs, faites)
                reprise = None
                if e is None:
                    return True
                liees = [m for m in erreurs if e.cle in m.questions]
                self.titre = f"À corriger : {len(erreurs)}   {e.section}"
                self.ui = Rappel(ui, "".join(f"!! {m}\n" for m in liees[:3]) + ("\n" if liees else ""))
                if e.fonction():
                    faites.append(e.cle)
                    modele.enregistrer(self.p, self.fichier)
                elif faites:
                    reprise = faites.pop()
                else:
                    return False
        finally:
            self.ui = ui

    # --- déroulement
    def lancer(self):
        """Pose les questions. Renvoie True si l'assistant est allé au bout, False s'il a été quitté."""
        a = self.p.setdefault("assistant", {})
        cle, sens = a.get("etape", "niveau"), 1
        while True:
            E = [e for e in self.etapes() if a.get("complet") or not e.avancee]
            cles = [e.cle for e in E]
            i = cles.index(cle) if cle in cles else 0
            e = E[i]
            self.titre = f"[{i + 1}/{len(E)}  {100 * i // len(E)} %]  {e.section}"
            avance = e.fonction()
            E = [x for x in self.etapes() if a.get("complet") or not x.avancee]      # la réponse a pu changer la suite
            cles = [x.cle for x in E]
            i = cles.index(e.cle) if e.cle in cles else i
            if avance and i + 1 >= len(E):
                a.update(etape="niveau", fini=True)
                modele.enregistrer(self.p, self.fichier)
                return True
            if not avance and i == 0:
                modele.enregistrer(self.p, self.fichier)
                return False
            cle = cles[i + 1 if avance else i - 1]
            a.update(etape=cle, fini=False)
            modele.enregistrer(self.p, self.fichier)
