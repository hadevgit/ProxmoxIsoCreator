"""Compatibilités par version de Proxmox VE.
Source : https://pve.proxmox.com/wiki/Automated_Installation (« Answer file format changes »)
et https://pve.proxmox.com/wiki/Package_Repositories (versions de Ceph)."""
import re

from .tomlio import Erreur

# Sommes officielles (https://enterprise.proxmox.com/iso/SHA256SUMS), secours si le site est injoignable
SHA256 = {
    "9.1-1": "6d8f5afc78c0c66812d7272cde7c8b98be7eb54401ceb045400db05eb5ae6d22",
    "9.2-1": "4e88fe416df9b527624a175f24c9aa07c714d3332afb1ee3dbf3879573ef2c6c",
    "9.3-1": "cc4fc97b9ac3a5712ad5b665195753571923a18e11f5c2ebb113fdc29a50bd36",
}
DEFAUT = "9.3-1"
MINIMUM = (9, 1)        # versions 9 seulement
FONCTIONS = {           # fonction -> première version de l'ISO qui la gère
    "abonnement": ((9, 2), "clé d'abonnement dans le fichier de réponses"),
    "agregation": ((9, 3), "agrégation de cartes (bond) dès l'installation"),
    "vlan": ((9, 3), "VLAN d'administration dès l'installation"),
}
CEPH = {9: ["tentacle", "squid"]}
SUITE = {9: "trixie"}   # générations de Proxmox VE gérées, avec leur Debian


def decoupe(v):
    m = re.fullmatch(r"(\d+)\.(\d+)-(\d+)", v or "")
    if not m:
        raise Erreur(f"version Proxmox VE invalide : « {v} » (attendu : {DEFAUT})")
    return tuple(int(x) for x in m.groups())


def gere(version, fonction):
    return decoupe(version)[:2] >= FONCTIONS[fonction][0]


def majeure(version):
    return decoupe(version)[0]
