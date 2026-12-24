"""Post-installation, distincte des ISO : prépare un paquet par nœud, l'envoie par SSH et enchaîne les étapes."""
import datetime
import getpass
import hashlib
import ipaddress
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import time

from . import modele, tomlio, versions
from .journal import journal
from .materiel import RACINE
from .modele import MAC
from .tomlio import Erreur

DISTANT = "/root/proxmox-iso-builder"
# (identifiant, libellé, script et argument, terminal nécessaire). Une étape passe sur tous les nœuds avant la suivante.
ETAPES = [
    ("check", "Contrôles", "00-check.sh", False),
    ("repos", "Dépôts et mises à jour", "10-repos.sh", False),
    ("network", "Réseau et VLAN", "20-network.sh", False),
    ("cluster", "Cluster", "30-cluster.sh join", False),
    ("cluster-options", "Options du cluster", "30-cluster.sh options", False),
    ("qdevice-package", "QDevice : paquets", "30-cluster.sh qdevice-package", False),
    ("qdevice", "QDevice", "30-cluster.sh qdevice", True),
    ("data", "Disques de données", "40-data.sh", False),
    ("ceph-install", "Ceph : installation", "50-ceph.sh install", False),
    ("ceph-init", "Ceph : configuration", "50-ceph.sh init", False),
    ("ceph-mon", "Ceph : moniteurs", "50-ceph.sh mon", False),
    ("ceph-mgr", "Ceph : gestionnaires", "50-ceph.sh mgr", False),
    ("ceph-osd", "Ceph : disques (OSD)", "50-ceph.sh osd", False),
    ("ceph-pool", "Ceph : pools et CephFS", "50-ceph.sh pool", False),
    ("storage", "Stockages en réseau", "60-storage.sh", False),
    ("vm-vlans", "VLAN des machines virtuelles", "70-vm-vlans.sh", False),
    ("backup", "Sauvegardes", "80-backup.sh", False),
    ("ha", "Haute disponibilité et réplication", "90-ha.sh", False),
    ("status", "État final", "99-status.sh", False),
]
TOUJOURS = {"check", "ha", "status"}      # relancées à chaque fois, même déjà réussies


def etapes_utiles(p):
    """Étapes qui ont quelque chose à faire dans ce projet."""
    cluster = p["projet"]["type"] == "cluster"
    non = set()
    if not cluster:
        non |= {"cluster", "cluster-options", "ha"}
    if not cluster or not p["cluster"]["qdevice"]:
        non |= {"qdevice", "qdevice-package"}
    if p["donnees"]["type"] == "aucun":
        non.add("data")
    if not p["ceph"]["actif"]:
        non |= {e[0] for e in ETAPES if e[0].startswith("ceph-")}
    if not p["stockages"]:
        non.add("storage")
    if not any(v["role"] == "vm" for v in p["vlans"]):
        non.add("vm-vlans")
    if not p["sauvegarde"]["actif"]:
        non.add("backup")
    if not p["ha_ressources"] and not p["replications"]:
        non.add("ha")
    return [e for e in ETAPES if e[0] not in non]


def premier(p, n):
    """Nœud qui exécute les étapes uniques. Des serveurs autonomes sont chacun leur propre premier nœud."""
    return p["noeuds"][0] if p["projet"]["type"] == "cluster" else n


def ip(n):
    return n["ip"].split("/")[0]


def _stockage(s):
    if s["type"] == "nfs":
        a = ["nfs", s["id"], "--server", s["serveur"], "--export", s["export"]]
    elif s["type"] == "cifs":
        a = ["cifs", s["id"], "--server", s["serveur"], "--share", s["partage"], "--username", s["utilisateur"]]
    elif s["type"] == "iscsi":
        return ["iscsi", s["id"], "--portal", s["portail"], "--target", s["cible"], "--content", "none" if s.get("lvm", True) else "images"]
    else:
        return ["lvm", s["id"], "--vgname", s["vg"], "--shared", "1", "--content", "images,rootdir"]
    a += ["--content", ",".join(s.get("contenu") or ["images"])]
    return a + (["--options", s["options"]] if s.get("options") else [])


def configuration(p, n):
    """Texte de node.conf : variables Bash, toutes les valeurs protégées par shlex."""
    P, R, C, B, X = (p[k] for k in ("projet", "reseau", "ceph", "sauvegarde", "donnees"))
    cluster = P["type"] == "cluster"
    maj = versions.majeure(P["version_pve"])
    tete = premier(p, n)
    hote = modele.vlans_hote(p)
    adresse = {v["role"]: modele.ip_vlan(p, n, v) for v in hote}
    reseau = lambda role: str(ipaddress.ip_network(modele.vlan_role(p, role)["reseau"])) if role in adresse else ""
    admin = str(ipaddress.ip_interface(n["ip"]).network) if n["ip"] else ""
    liens = [adresse["cluster"].split("/")[0]] if "cluster" in adresse else []
    liens += [ip(n)] if cluster else []
    noms = [x["nom"] for x in p["noeuds"]]
    nb_mon = 5 if len(noms) >= 7 else 3
    mons = noms[:nb_mon]
    rep, compte = [], {}
    for r in p["replications"]:
        k = compte.get(r["id"], 0)
        compte[r["id"]] = k + 1
        rep.append(f"{r['id']}|{r['cible']}|{r.get('horaire', '*/15')}|{k}")
    V = {
        "NOEUD": n["nom"], "PREMIER": tete["nom"], "PREMIER_IP": ip(tete), "DOMAINE": P["domaine"],
        "PVE_MAJEURE": maj, "SUITE": versions.SUITE.get(maj, ""), "DEPOT": p["systeme"]["depot"], "MISES_A_JOUR": p["systeme"]["mises_a_jour"],
        "AUTRES_IP": [ip(x) for x in p["noeuds"] if x is not n] if cluster else [], "PASSERELLE": R["passerelle"],
        "DNS": R["dns"] if R["mode"] == "fixe" else [],
        "VLAN_AWARE": any(v.get("pont", "vmbr0") == "vmbr0" for v in p["vlans"]),
        "CARTES2": n["cartes2"] if R["second_pont"] else [], "AGREGATION2": R["second_agregation"], "HACHAGE": R["hachage"], "MTU2": R["second_mtu"],
        "CIDR_VMBR1": next((adresse[v["role"]] for v in hote if v["id"] == 0), ""),
        "VLANS_HOTE": [f"{v['id']}|{v.get('pont', 'vmbr0')}|{adresse[v['role']]}|{modele.nom_vlan(p, v)}" for v in hote if v["id"]],
        "VLANS_VM": [f"{v['id']}|{v.get('pont', 'vmbr0')}|{modele.nom_vlan(p, v)}" for v in p["vlans"] if v["role"] == "vm"],
        "CLUSTER": p["cluster"]["nom"] if cluster else "", "LIENS": liens, "QDEVICE": p["cluster"]["qdevice"],
        "RESEAU_MIGRATION": reseau("migration"), "HA_POLITIQUE": p["ha"]["politique"],
        "DONNEES_TYPE": X["type"], "DONNEES_NOM": X["nom"], "DONNEES_RAID": X["raid"], "DISQUES_DONNEES": n["donnees"],
        "CEPH": C["actif"], "CEPH_VERSION": C["version"] or versions.CEPH.get(maj, [""])[0], "CEPH_PUBLIC": reseau("ceph-public") or admin,
        "CEPH_INTERNE": reseau("ceph-interne"), "CEPH_TAILLE": C["taille"], "CEPH_TAILLE_MIN": C["taille_min"], "CEPH_POOL": C["pool"],
        "CEPHFS": C["cephfs"], "CEPH_MON": n["nom"] in mons, "DERNIER_MON": mons[-1], "DISQUES_OSD": n["osd"], "OSD_DB": n["osd_db"],
        "NB_STOCKAGES": len(p["stockages"]), "ISCSI": any(s["type"] == "iscsi" for s in p["stockages"]),
        "ISCSI_LVM": [s["id"] for s in p["stockages"] if s["type"] == "iscsi" and s.get("lvm", True)],
        "PBS_ID": B["id"] if B["actif"] else "", "PBS_SERVEUR": B["serveur"], "PBS_PORT": B["port"], "PBS_DATASTORE": B["datastore"],
        "PBS_UTILISATEUR": B["utilisateur"], "PBS_EMPREINTE": B["empreinte"], "PBS_ESPACE": B["espace"], "PBS_HORAIRE": B["horaire"],
        "PBS_CONSERVATION": B["conservation"],
        "HA": [f"{h['ressource']}|{','.join(h.get('noeuds', []))}" for h in p["ha_ressources"]], "REPLICATIONS": rep,
    }
    V.update({f"STOCKAGE_{i}": _stockage(s) for i, s in enumerate(p["stockages"], 1)})
    L = [f"# Configuration de post-installation de {n['nom']}, générée par Proxmox ISO Builder. Aucun secret ici.", "# shellcheck disable=SC2034"]
    for k, v in V.items():
        if isinstance(v, list):
            L.append(f"{k}=({' '.join(shlex.quote(str(x)) for x in v)})")
        else:
            L.append(f"{k}={shlex.quote(str(int(v) if isinstance(v, bool) else v))}")
    return "\n".join(L) + "\n"


def preparer(p, fichier):
    """Écrit <projet>/post-installation/<nœud>/ : utilisable aussi à la main, sans SSH depuis ce poste."""
    base = os.path.join(os.path.dirname(fichier), "post-installation")
    dossiers = {}
    for n in p["noeuds"]:
        d = os.path.join(base, n["nom"])
        shutil.rmtree(d, ignore_errors=True)
        shutil.copytree(os.path.join(RACINE, "postinstall"), d)
        tomlio.ecrire_fichier(os.path.join(d, "node.conf"), configuration(p, n))
        dossiers[n["nom"]] = d
    return dossiers


def destructif(p, n):
    return n["donnees"] + n["osd"]


class SSH:
    """Connexions root avec une session partagée : au plus un mot de passe par nœud."""

    def __init__(self, fichier, cle=None):
        self.hotes = os.path.join(os.path.dirname(fichier), "known_hosts")
        # chemin court : la longueur d'une socket Unix est limitée à 108 caractères
        self.sock = os.path.join(os.environ.get("XDG_RUNTIME_DIR") or os.path.expanduser("~/.ssh"), "pib-%C")
        os.makedirs(os.path.dirname(self.sock), mode=0o700, exist_ok=True)
        self.opts = ["-o", f"UserKnownHostsFile={self.hotes}", "-o", "StrictHostKeyChecking=accept-new", "-o", "ConnectTimeout=10",
                     "-o", "ControlMaster=auto", "-o", f"ControlPath={self.sock}", "-o", "ControlPersist=600",
                     "-o", "ServerAliveInterval=15", "-o", "ServerAliveCountMax=8"] + (["-i", cle] if cle else [])

    def cmd(self, hote, commande, tty=False):
        return ["ssh", *(["-t"] if tty else []), *self.opts, f"root@{hote}", commande]

    def lire(self, hote, commande, entree=None):
        r = subprocess.run(self.cmd(hote, commande), input=entree, stdout=subprocess.PIPE, text=True)
        if r.returncode:
            raise Erreur(f"root@{hote} : commande en échec ({r.returncode}) : {commande[:80]}")
        return r.stdout

    def fermer(self, hote):
        subprocess.run(["ssh", *self.opts, "-O", "exit", f"root@{hote}"], capture_output=True)

    def suivre(self, hote, commande, entree, tty):
        """Exécute en affichant et en journalisant la sortie ligne par ligne."""
        if tty:
            return subprocess.run(self.cmd(hote, commande, True)).returncode
        pr = subprocess.Popen(self.cmd(hote, commande), stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace")
        try:
            pr.stdin.write(entree)
            pr.stdin.close()
        except BrokenPipeError:
            pass
        for l in pr.stdout:
            journal(l.rstrip())
        return pr.wait()


def choisir_etapes(p, seulement=None):
    """Étapes utiles au projet, ou seulement celles demandées."""
    E = etapes_utiles(p)
    if not seulement:
        return E
    inconnues = set(seulement) - {e[0] for e in ETAPES}
    if inconnues:
        raise Erreur(f"étape inconnue : {', '.join(sorted(inconnues))} ; valeurs : " + ", ".join(e[0] for e in ETAPES))
    return [e for e in E if e[0] in seulement]


def simuler(p, fichier, seulement=None):
    """Affiche toutes les commandes, dans l'ordre réel, sans se connecter à quoi que ce soit."""
    E = choisir_etapes(p, seulement)
    D = preparer(p, fichier)
    for cle, lib, script, _ in E:
        journal(f"\n== {lib}")
        for n in p["noeuds"]:
            r = subprocess.run(["bash", *script.split()], cwd=D[n["nom"]], env={**os.environ, "DRY_RUN": "1"}, stdout=subprocess.PIPE,
                               stderr=subprocess.STDOUT, text=True)
            for l in r.stdout.splitlines():
                journal(l)
            if r.returncode:
                raise Erreur(f"simulation en échec : {n['nom']}, {script}")


def _secrets(p):
    """Mots de passe des stockages, demandés maintenant et transmis par l'entrée standard de SSH (jamais écrits sur disque)."""
    S = {}
    L = [(f"SECRET_{re.sub('[^A-Za-z0-9]', '_', s['id'])}", f"mot de passe de {s['utilisateur']} sur {s['serveur']}") for s in p["stockages"] if s["type"] == "cifs"]
    L += [("SECRET_PBS", f"mot de passe ou secret du jeton PBS {p['sauvegarde']['utilisateur']}")] if p["sauvegarde"]["actif"] else []
    for var, lib in L:
        S[var] = os.environ.get(var) or (getpass.getpass(f"{lib} : ") if sys.stdin.isatty() else "")
        if not S[var]:
            raise Erreur(f"{lib} : manquant (variable d'environnement {var})")
    return S


def deployer(p, fichier, confirme, seulement=None, refaire=False, cle=None, noeuds=None):
    """Enchaîne les étapes sur les nœuds. Chaque réussite est notée : relancer reprend là où on s'était arrêté."""
    N = [n for n in p["noeuds"] if not noeuds or n["nom"] in noeuds]
    if any(not n["ip"] for n in N):
        raise Erreur("post-installation : indiquez l'adresse IP de chaque nœud dans le projet (DHCP : l'adresse attribuée)")
    E = choisir_etapes(p, seulement)
    if seulement:
        refaire = True       # demandée explicitement : on la rejoue
    D = preparer(p, fichier)
    # l'état dépend de la configuration : un projet modifié rejoue les étapes (elles sont toutes réexécutables)
    etat_f = os.path.join(os.path.dirname(fichier), "etat.json")
    try:
        with open(etat_f) as f:
            etat = json.load(f)
    except (FileNotFoundError, ValueError):
        etat = {}
    empreinte = {}
    for n in N:
        with open(os.path.join(D[n["nom"]], "node.conf"), "rb") as f:
            empreinte[n["nom"]] = hashlib.sha256(f.read()).hexdigest()[:16]
    secrets = _secrets(p) if any(e[0] in ("storage", "backup") for e in E) else {}
    ssh = SSH(fichier, cle)
    try:
        for n in N:
            journal(f"connexion à {n['nom']} ({ip(n)})")
            h = ssh.lire(ip(n), "hostname").strip()
            if h != n["nom"]:
                raise Erreur(f"{ip(n)} s'appelle « {h} », pas « {n['nom']} » : arrêt par sécurité")
            t = subprocess.run(["tar", "-C", D[n["nom"]], "-cf", "-", "."], stdout=subprocess.PIPE, check=True).stdout
            r = subprocess.run(ssh.cmd(ip(n), f"umask 077; mkdir -p {DISTANT} && tar -C {DISTANT} --no-same-owner -xf -"), input=t)
            if r.returncode:
                raise Erreur(f"envoi des scripts impossible vers {n['nom']}")
        for cle_e, lib, script, tty in E:
            if cle_e == "cluster":
                echanger_cles(p, ssh)
            for n in N:
                k = f"{n['nom']}/{cle_e}"
                if etat.get(k, {}).get("config") == empreinte[n["nom"]] and not refaire and cle_e not in TOUJOURS:
                    journal(f"== {lib} : {n['nom']} déjà fait")
                    continue
                journal(f"== {lib} : {n['nom']}")
                env = f"export CONFIRM_WIPE={shlex.quote(n['nom'])}\n" if n["nom"] in confirme else ""
                env += "".join(f"export {a}={shlex.quote(b)}\n" for a, b in secrets.items()) if cle_e in ("storage", "backup") else ""
                c = f"bash {DISTANT}/{script}"
                for essai in range(2):
                    code = ssh.suivre(ip(n), c, None, True) if tty else ssh.suivre(ip(n), "bash -s", env + f"exec {c} </dev/null\n", False)
                    if code != 255 or essai:
                        break
                    journal(f"liaison SSH coupée avec {n['nom']} : nouvel essai dans 20 secondes")     # les étapes peuvent être rejouées
                    ssh.fermer(ip(n))
                    time.sleep(20)
                if code:
                    raise Erreur(f"{lib} a échoué sur {n['nom']} ({'liaison SSH coupée' if code == 255 else f'code {code}'}). Corrigez, puis relancez la même commande : elle reprendra ici.")
                etat[k] = {"config": empreinte[n["nom"]], "date": f"{datetime.datetime.now():%F %T}"}
                tomlio.ecrire_fichier(etat_f, json.dumps(etat, indent=1))
    finally:
        for n in N:
            ssh.fermer(ip(n))


def echanger_cles(p, ssh):
    """pvecm add --use_ssh demande que chaque nœud puisse ouvrir une session root sur le premier."""
    t = p["noeuds"][0]
    hote = ssh.lire(ip(t), "cat /etc/ssh/ssh_host_ed25519_key.pub").split()[:2]
    if len(hote) != 2 or hote[0] != "ssh-ed25519":
        raise Erreur(f"clé d'hôte illisible sur {t['nom']}")
    for n in p["noeuds"][1:]:
        if ssh.lire(ip(n), "test -e /etc/pve/corosync.conf && echo oui || true").strip() == "oui":
            continue
        k = ssh.lire(ip(n), "test -e /root/.ssh/id_rsa || ssh-keygen -q -t rsa -b 4096 -N '' -f /root/.ssh/id_rsa; cat /root/.ssh/id_rsa.pub").strip()
        if not re.fullmatch(r"ssh-rsa [A-Za-z0-9+/=]+( .*)?", k):
            raise Erreur(f"clé publique illisible sur {n['nom']}")
        ssh.lire(ip(t), f"K={shlex.quote(k)}; F=/root/.ssh/authorized_keys; grep -qxF -- \"$K\" $F || echo \"$K\" >> $F")
        l = shlex.quote(f"{ip(t)} {hote[0]} {hote[1]}")
        ssh.lire(ip(n), f"F=/root/.ssh/known_hosts; touch $F; grep -qxF -- {l} $F || echo {l} >> $F")
