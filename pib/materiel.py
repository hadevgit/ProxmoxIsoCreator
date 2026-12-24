"""Détection du matériel : cette machine, une machine distante par SSH, ou un inventaire déjà enregistré."""
import json
import os
import subprocess

from . import modele, tomlio
from .validation import message
from .tomlio import Erreur

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(RACINE, "tools", "inventory.sh")


def analyser(texte):
    try:
        i = json.loads(texte)
        for d in i["disques"]:
            d["nom"], d["taille"] + 0, d["udev"].items(), d["serie"]
        for c in i["cartes"]:
            c["nom"], c["mac"].lower()
    except (ValueError, KeyError, TypeError, AttributeError) as e:
        raise Erreur(f"inventaire illisible : {e!r}")
    return i


def detecter(ssh=None):
    """Exécute tools/inventory.sh ici ou sur « utilisateur@machine » (lecture seule)."""
    if ssh is None:
        r = subprocess.run(["bash", SCRIPT], capture_output=True, text=True)
    else:
        if ssh.startswith("-") or any(c.isspace() for c in ssh):
            raise Erreur("destination SSH invalide")
        with open(SCRIPT) as f:
            r = subprocess.run(["ssh", "-o", "ConnectTimeout=10", "--", ssh, "bash -s"], stdin=f, stdout=subprocess.PIPE, text=True)
    if r.returncode:
        raise Erreur(f"détection impossible sur {ssh or 'cette machine'} {(r.stderr or '').strip()}")
    return analyser(r.stdout)


def chemin(fichier_projet, noeud):
    return os.path.join(os.path.dirname(fichier_projet), "materiel", f"{noeud}.json")


def enregistrer(fichier_projet, noeud, inv):
    tomlio.ecrire_fichier(chemin(fichier_projet, noeud), json.dumps(inv, indent=1, ensure_ascii=False))


def lire(fichier_projet, noeud):
    try:
        with open(chemin(fichier_projet, noeud)) as f:
            return analyser(f.read())
    except FileNotFoundError:
        return None


def type_disque(d):
    if d["nom"].startswith("nvme"):
        return "NVMe"
    return "HDD" if d["rotatif"] else "SSD"


def taille(o):
    for u, k in (("To", 1e12), ("Go", 1e9), ("Mo", 1e6)):
        if o >= k:
            return f"{o / k:.1f} {u}".replace(".0 ", " ").replace(".", ",")
    return f"{o} o"


def libelle_disque(d):
    t = f"{d['nom']}  {type_disque(d)} {taille(d['taille'])}  {d['modele'] or 'modèle inconnu'}  n° {d['serie'] or 'absent'}"
    return t + ("  USB" if d["transport"] == "usb" else "") + ("  CONTIENT DES DONNÉES" if d["partitions"] else "")


def libelle_carte(c):
    e = "branchée" if c["lien"] else "non branchée"
    return f"{c['nom']}  {c['mac']}  {str(c['debit']) + ' Mbit/s' if c['debit'] else ''} {e}  {c.get('modele', '')}".rstrip()


def trouver(inv, ref):
    """Disque de l'inventaire désigné par « sda » ou « serial:XXXX »."""
    cle, v = ("serie", ref[7:]) if ref.startswith("serial:") else ("nom", ref)
    return next((d for d in inv["disques"] if d[cle] == v), None)


def controler(p, n, inv):
    """Compare les choix du projet au matériel réellement présent."""
    A, i = [], p["noeuds"].index(n)
    for cle, liste in (("disques", n["disques"]), ("ddonnees", n["donnees"]), ("osd", n["osd"] + ([n["osd_db"]] if n["osd_db"] else []))):
        for d in liste:
            if not d.startswith("model:") and not trouver(inv, d):
                A.append(("erreur", message(f"{n['nom']} : disque {d} absent de l'inventaire", f"{cle}-{i}")))
    for cle in ("cartes", "cartes2"):
        for m in n[cle]:
            if m != "*" and m not in [x for c in inv["cartes"] for x in (c["mac"].lower(), c["nom"])]:
                A.append(("erreur", message(f"{n['nom']} : carte réseau {m} absente de l'inventaire", f"{cle}-{i}")))
    T = [trouver(inv, d) for d in n["disques"] if not d.startswith("model:")]
    T = [d for d in T if d]
    for d in T:
        if d["taille"] < 16e9:
            A.append(("erreur", message(f"{n['nom']} : {d['nom']} trop petit ({taille(d['taille'])}) pour le système", f"disques-{i}")))
        if d["transport"] == "usb":
            A.append(("avertissement", f"{n['nom']} : {d['nom']} est un disque USB"))
    if len(T) > 1 and max(d["taille"] for d in T) > 1.1 * min(d["taille"] for d in T):
        A.append(("avertissement", f"{n['nom']} : disques système de tailles différentes, la plus petite fixe la capacité"))
    if [d for d in T if d["partitions"]]:
        A.append(("avertissement", f"{n['nom']} : des disques système contiennent déjà des données, qui seront effacées"))
    return A
