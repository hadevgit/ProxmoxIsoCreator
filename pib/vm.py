"""Essai d'une ISO dans une machine virtuelle QEMU, sur des disques virtuels : aucun disque réel n'est touché."""
import ipaddress
import os
import shutil
import subprocess

from . import modele, validation
from .journal import journal
from .tomlio import Erreur


def commande(p, n, iso, dossier, port_ssh, port_web, memoire=3072, graphique=False):
    """Disques et cartes conformes au projet : mêmes noms, mêmes numéros de série, mêmes adresses MAC."""
    if p["reseau"]["vlan_admin"]:
        raise Erreur("essai en VM impossible avec un VLAN d'administration : le réseau virtuel de QEMU ne gère pas les étiquettes")
    if n["disques"][0].startswith("model:"):
        raise Erreur("essai en VM impossible quand les disques sont choisis par modèle")
    os.makedirs(dossier, exist_ok=True)
    disques = n["disques"] + n["donnees"] + n["osd"]
    if not n["disques"][0].startswith("serial:"):        # par nom : disques dans l'ordre alphabétique
        disques = sorted(disques)
    cmd = ["qemu-system-x86_64", "-name", n["nom"], "-machine", "q35", "-m", str(memoire), "-smp", "2", "-device", "ahci,id=ahci1", "-device", "ahci,id=ahci2"]
    cmd += ["-enable-kvm", "-cpu", "host"] if os.access("/dev/kvm", os.W_OK) else ["-cpu", "max"]
    if len(disques) > 11:
        raise Erreur("essai en VM limité à 11 disques")
    for i, d in enumerate(disques):
        f = os.path.join(dossier, f"disque{i}.qcow2")
        if not os.path.exists(f):
            subprocess.run(["qemu-img", "create", "-q", "-f", "qcow2", f, "40G" if d in n["disques"] else "20G"], check=True)
        serie = d[7:] if d.startswith("serial:") else f"PIB{i:04d}"
        cmd += ["-drive", f"file={f},if=none,id=d{i},format=qcow2,discard=unmap,cache=unsafe",
                "-device", f"ide-hd,drive=d{i},bus=ahci{1 + i // 6}.{i % 6},serial={serie[:20]},bootindex={i + 1}"]
    if iso:
        cmd += ["-drive", f"file={iso},if=none,id=cd,media=cdrom,readonly=on", "-device", "ide-cd,drive=cd,bus=ahci2.5,bootindex=50", "-no-reboot"]
    macs = [m for m in n["cartes"] + n["cartes2"] if modele.MAC.fullmatch(m)] or ["52:54:00:50:49:42"]
    net = "user,id=n0"
    if n["ip"] and p["reseau"]["mode"] == "fixe":
        i = ipaddress.ip_interface(n["ip"])
        r = i.network
        libre = next(str(a) for a in list(r.hosts())[-3:] if str(a) not in (str(i.ip), p["reseau"]["passerelle"]))
        net += f",net={r},host={p['reseau']['passerelle']},dns={libre},dhcpstart={list(r.hosts())[-5]}" \
               f",hostfwd=tcp:127.0.0.1:{port_ssh}-{i.ip}:22,hostfwd=tcp:127.0.0.1:{port_web}-{i.ip}:8006"
    for k, m in enumerate(macs):
        cmd += ["-netdev", net if k == 0 else f"user,id=n{k},restrict=on", "-device", f"virtio-net-pci,netdev=n{k},mac={m}"]
    cmd += [] if graphique else ["-display", "none"]
    return cmd


def essayer(p, n, iso, dossier, port_ssh=2222, port_web=8006, memoire=3072, graphique=True):
    if not shutil.which("qemu-system-x86_64"):
        raise Erreur("QEMU est nécessaire : sudo apt install qemu-system-x86 qemu-utils")
    err = validation.bloquant(validation.valider(p))
    if err:
        raise Erreur("projet invalide : " + " ; ".join(err))
    journal(f"installation de {n['nom']} dans une machine virtuelle ({memoire} Mio, disques dans {dossier})")
    r = subprocess.run(commande(p, n, iso, dossier, port_ssh, port_web, memoire, graphique))
    if r.returncode:
        raise Erreur(f"QEMU s'est arrêté avec le code {r.returncode}")
    journal(f"installation terminée. Démarrage du serveur : https://localhost:{port_web}  (SSH : port {port_ssh})")
    subprocess.run(commande(p, n, None, dossier, port_ssh, port_web, memoire, graphique))
