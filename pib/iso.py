"""Téléchargement, vérification SHA-256 et préparation des ISO avec proxmox-auto-install-assistant."""
import functools
import hashlib
import os
import re
import shutil
import subprocess
import urllib.request

from . import versions
from .journal import journal
from .tomlio import Erreur

SITE = "https://enterprise.proxmox.com/iso"
OUTIL = "proxmox-auto-install-assistant"


def nom_iso(version):
    return f"proxmox-ve_{version}.iso"


def dossier_iso():
    return os.environ.get("PIB_ISO") or os.path.expanduser("~/.cache/proxmox-iso-builder")


def somme_officielle(version):
    """Somme SHA-256 publiée par Proxmox ; à défaut, celle connue de cette version de l'outil."""
    versions.decoupe(version)
    connue = versions.SHA256.get(version)
    try:
        with urllib.request.urlopen(f"{SITE}/SHA256SUMS", timeout=20) as r:
            m = re.search(rf"^([0-9a-f]{{64}})\s+\*?{re.escape(nom_iso(version))}$", r.read().decode(), re.M)
    except OSError as e:
        if connue:
            journal(f"SHA256SUMS injoignable ({e}) : somme intégrée utilisée")
            return connue
        raise Erreur(f"impossible de lire {SITE}/SHA256SUMS : {e}")
    if not m:
        raise Erreur(f"Proxmox ne publie pas {nom_iso(version)}")
    if connue and connue != m[1]:
        raise Erreur(f"la somme publiée pour {nom_iso(version)} diffère de celle connue de l'outil : arrêt par sécurité")
    return m[1]


def _publiees(delai=20):
    """Versions présentes sur le site de Proxmox. Lève OSError s'il est injoignable."""
    with urllib.request.urlopen(f"{SITE}/SHA256SUMS", timeout=delai) as r:
        return set(re.findall(r"proxmox-ve_(\d+\.\d+-\d+)\.iso", r.read().decode()))


def _triees(v):
    return sorted((x for x in v if versions.decoupe(x)[:2] >= versions.MINIMUM), key=versions.decoupe, reverse=True)


@functools.lru_cache
def versions_disponibles():
    try:
        v = _publiees(5)        # l'assistant n'attend pas longtemps : la liste intégrée suffit
    except OSError:
        v = set()
    return [x for x in _triees(v | set(versions.SHA256)) if versions.majeure(x) in versions.SUITE]


def derniere_version():
    """La plus récente publiée et gérée par cet outil, lue sur le site : jamais devinée."""
    try:
        v = _triees(_publiees())
    except OSError as e:
        raise Erreur(f"impossible de connaître la dernière version ({e}) ; précisez-la avec --version")
    gerees = [x for x in v if versions.majeure(x) in versions.SUITE]
    if not gerees:
        raise Erreur("aucune version utilisable publiée par Proxmox")
    if v[0] != gerees[0]:
        journal(f"Proxmox VE {v[0]} existe, mais cet outil ne gère pas encore cette génération : {gerees[0]} est utilisée")
    return gerees[0]


def sha256(fichier):
    with open(fichier, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest() if hasattr(hashlib, "file_digest") else _sha(f)


def _sha(f):
    h = hashlib.sha256()
    for b in iter(lambda: f.read(1 << 20), b""):
        h.update(b)
    return h.hexdigest()


def verifier(fichier, version):
    attendue = somme_officielle(version)
    journal(f"vérification SHA-256 de {fichier}")
    obtenue = sha256(fichier)
    if obtenue != attendue:
        raise Erreur(f"SHA-256 incorrect pour {fichier}\n  attendu : {attendue}\n  obtenu  : {obtenue}")
    journal(f"SHA-256 correct : {obtenue}")
    return obtenue


def obtenir(version, source=None):
    """Chemin d'une ISO officielle vérifiée ; téléchargement avec reprise si elle manque."""
    if source:
        if not os.path.isfile(source):
            raise Erreur(f"ISO introuvable : {source}")
        verifier(source, version)
        return os.path.abspath(source)
    os.makedirs(dossier_iso(), exist_ok=True)
    cible = os.path.join(dossier_iso(), nom_iso(version))
    if not os.path.exists(cible):
        libre = shutil.disk_usage(dossier_iso()).free
        if libre < 3e9:
            raise Erreur(f"place insuffisante dans {dossier_iso()} : 3 Go nécessaires")
        journal(f"téléchargement de {SITE}/{nom_iso(version)}")
        part = cible + ".part"
        r = subprocess.run(["curl", "-fL", "--retry", "3", "-C", "-", "-o", part, f"{SITE}/{nom_iso(version)}"])
        if r.returncode:
            raise Erreur("téléchargement interrompu ; relancez la commande pour le reprendre")
        try:
            verifier(part, version)
        except Erreur:
            os.unlink(part)
            raise
        os.replace(part, cible)
        return cible
    verifier(cible, version)
    return cible


def executer(args):
    """Lance l'outil officiel et rend (code, sortie)."""
    for x in (OUTIL, "xorriso"):
        if not shutil.which(x):
            raise Erreur(f"{x} est absent : lancez ./install.sh (ou ./install.sh --sans-sudo)")
    r = subprocess.run([OUTIL, *args], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    return r.returncode, r.stdout.strip()


def valider_reponse(fichier):
    code, sortie = executer(["validate-answer", fichier])
    if code:
        raise Erreur(f"answer.toml refusé par l'outil officiel :\n{sortie}")
    return sortie


def preparer(source, sortie, reponse=None, url=None, empreinte=None, jeton=None, vlan=0):
    """prepare-iso, puis contrôle du résultat avec inspect-iso."""
    dossier = os.path.dirname(sortie)
    os.makedirs(dossier, exist_ok=True)
    if shutil.disk_usage(dossier).free < 5e9:
        raise Erreur(f"place insuffisante dans {dossier} : 5 Go nécessaires pendant la préparation")
    tmp = sortie + ".tmp"
    args = ["prepare-iso", source, "--output", tmp, "--tmp", dossier]
    if reponse:
        args += ["--fetch-from", "iso", "--answer-file", reponse]
    else:
        args += ["--fetch-from", "http", "--url", url]
        args += ["--cert-fingerprint", empreinte] if empreinte else []
        args += ["--answer-auth-token", jeton] if jeton else []
        args += ["--vlan-id", str(vlan)] if vlan else []
    try:
        code, texte = executer(args)
        if code or not os.path.exists(tmp):
            raise Erreur(f"prepare-iso a échoué :\n{texte}")
        os.chmod(tmp, 0o600)        # l'ISO contient l'empreinte du mot de passe root
        code, inspection = executer(["inspect-iso", tmp])
        if code:
            raise Erreur(f"l'ISO produite est refusée par inspect-iso :\n{inspection}")
        os.replace(tmp, sortie)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)
    somme = sha256(sortie)
    with open(sortie + ".sha256", "w") as f:
        f.write(f"{somme}  {os.path.basename(sortie)}\n")
    journal(f"ISO prête : {sortie} (SHA-256 {somme})")
    return somme, inspection
