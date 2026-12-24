"""Commande pib : menus interactifs et sous-commandes."""
import argparse
import copy
import os
import sys

from . import VERSION, assistant, deploiement, iso, journal as J, materiel, modele, rapport, reponse, serveur, tomlio, ui as interface, validation, versions, vm
from .journal import journal
from .tomlio import Erreur


def controler(p, fichier, afficher=True):
    """Toutes les vérifications locales. Lève Erreur si le projet ne peut pas être installé."""
    A = validation.valider(p)
    if not validation.bloquant(A):
        for n in p["noeuds"]:
            inv = materiel.lire(fichier, n["nom"])
            if inv:
                A += materiel.controler(p, n, inv)
    if afficher:
        for n, m in A:
            journal(f"  [{n}] {m}")
    E = validation.bloquant(A)
    if E:
        raise Erreur(f"{len(E)} erreur(s) à corriger dans le projet :\n" + "\n".join("  - " + m for m in E))
    return A


def reponses(p, fichier, seuls=None):
    """Écrit et fait valider par l'outil officiel un answer.toml par nœud."""
    d = os.path.join(os.path.dirname(fichier), "reponses")
    R = {}
    for n in p["noeuds"]:
        if seuls and n["nom"] not in seuls:
            continue
        f = os.path.join(d, f"{n['nom']}.toml")
        tomlio.ecrire_fichier(f, reponse.texte(p, n, materiel.lire(fichier, n["nom"])))
        iso.valider_reponse(f)
        journal(f"  {n['nom']} : answer.toml accepté par l'outil officiel")
        R[n["nom"]] = f
    return R


def noeuds_choisis(p, noms):
    inconnus = set(noms or []) - {n["nom"] for n in p["noeuds"]}
    if inconnus:
        raise Erreur(f"nœud inconnu : {', '.join(sorted(inconnus))}")
    return [n for n in p["noeuds"] if not noms or n["nom"] in noms]


def confirmer(noeuds, quoi, deja, detail):
    """Exige que le nom de chaque nœud soit retapé, sauf s'il a été donné en option."""
    reste = [n for n in noeuds if n["nom"] not in deja]
    if not reste:
        return
    print(f"\n{'!' * 70}\n{quoi}\n" + "\n".join(f"  {n['nom']} : {detail(n)}" for n in noeuds) + f"\n{'!' * 70}")
    if not sys.stdin.isatty():
        raise Erreur("confirmation nécessaire : ajoutez " + " ".join(f"--confirme-effacement {n['nom']}" for n in reste))
    for n in reste:
        if input(f"Tapez {n['nom']} pour confirmer : ").strip() != n["nom"]:
            raise Erreur("abandon, rien n'a été fait")


def mode_test(p, fichier):
    J.ouvrir(fichier, "test")
    journal("Contrôle du projet")
    A = controler(p, fichier)
    journal("Fichiers de réponses")
    reponses(p, fichier)
    if all(n["ip"] for n in p["noeuds"]):
        journal("Simulation de la post-installation (aucune connexion)")
        deploiement.simuler(p, fichier)
    journal(f"\nTEST RÉUSSI. Rapport : {rapport.ecrire(p, fichier, A)}")


def mode_iso(p, fichier, noms=None, source=None, confirme=()):
    J.ouvrir(fichier, "iso")
    N = noeuds_choisis(p, noms)
    A = controler(p, fichier)
    confirmer(N, "Un serveur démarré sur son ISO EFFACE SES DISQUES SYSTÈME SANS RIEN DEMANDER :", confirme, lambda n: " ".join(n["disques"]))
    R = reponses(p, fichier, [n["nom"] for n in N])
    src = iso.obtenir(p["projet"]["version_pve"], source)
    d = os.path.join(os.path.dirname(fichier), "iso")
    L = []
    for n in N:
        s = os.path.join(d, f"{n['nom']}-pve{p['projet']['version_pve']}-EFFACE-DISQUES.iso")
        journal(f"préparation de l'ISO de {n['nom']}")
        iso.preparer(src, s, R[n["nom"]])
        L.append(s)
    rapport.ecrire(p, fichier, A)
    journal("\nISO prêtes :\n" + "\n".join("  " + x for x in L))
    journal("Écriture sur clé USB (remplacez sdX par la clé, vérifiée avec lsblk ; son contenu sera perdu) :\n"
            f"  sudo dd bs=1M conv=fdatasync status=progress if='{L[0]}' of=/dev/sdX")
    return L


def mode_recreer(p, fichier, version=None, noms=None, source=None, confirme=()):
    """Refait les ISO avec les réponses déjà enregistrées, sur la dernière version de Proxmox VE ou celle demandée."""
    J.ouvrir(fichier, "recreer")
    avant = p["projet"]["version_pve"]
    apres = version or iso.derniere_version()
    if versions.decoupe(apres) < versions.decoupe(avant) and not version:
        raise Erreur(f"le projet utilise {avant}, plus récente que la dernière publiée ({apres})")
    journal(f"Proxmox VE {avant} -> {apres}" if avant != apres else f"Proxmox VE {apres} : le projet a déjà cette version, ISO refaites à l'identique")
    q = copy.deepcopy(p)
    q["projet"]["version_pve"] = apres
    L = mode_iso(q, fichier, noms, source, confirme)
    if avant != apres:          # seulement après réussite ; les anciennes ISO sont conservées
        modele.enregistrer(q, fichier)
        journal(f"Le projet utilise maintenant Proxmox VE {apres}. Les ISO {avant} sont conservées.")
    return L


def mode_multi(p, fichier, adresse, port=8443, source=None, confirme=(), servir=True, vlan=0):
    """Une ISO commune et un serveur HTTPS qui donne à chaque machine sa configuration."""
    if not validation.ip_ok(adresse or ""):
        raise Erreur("indiquez l'adresse IP de ce poste, joignable par les serveurs (--adresse)")
    J.ouvrir(fichier, "multi-serveur")
    A = controler(p, fichier)
    confirmer(p["noeuds"], "Tout serveur de cette liste démarré sur l'ISO commune EFFACE SES DISQUES SYSTÈME :", confirme, lambda n: " ".join(n["disques"]))
    R = reponses(p, fichier)
    textes = {}
    for k, f in R.items():
        with open(f, encoding="utf-8") as h:
            textes[k] = h.read()
    T = serveur.table(p, textes)
    d = os.path.join(os.path.dirname(fichier), "serveur")
    c, k, emp = serveur.certificat(d, adresse)
    jeton = serveur.jeton(d)
    hote = f"[{adresse}]" if ":" in adresse else adresse
    s = os.path.join(os.path.dirname(fichier), "iso", f"commune-pve{p['projet']['version_pve']}-{adresse.replace(':', '_')}-{port}-EFFACE-DISQUES.iso")
    if not os.path.exists(s):
        iso.preparer(iso.obtenir(p["projet"]["version_pve"], source), s, url=f"https://{hote}:{port}/answer", empreinte=emp, jeton=jeton, vlan=vlan)
    rapport.ecrire(p, fichier, A)
    journal(f"ISO commune : {s}\nLes serveurs doivent obtenir une adresse par DHCP au démarrage pour joindre {adresse}:{port}.")
    if servir:
        S = serveur.creer(T, "::" if ":" in adresse else "0.0.0.0", port, c, k, jeton)
        journal(f"Serveur de réponses actif pour {', '.join(R)}. Ctrl+C pour l'arrêter une fois les installations lancées.")
        try:
            S.serve_forever()
        except KeyboardInterrupt:
            journal("serveur de réponses arrêté")
    return s


def mode_post(p, fichier, confirme=(), simulation=False, etapes=None, refaire=False, cle=None, noms=None):
    J.ouvrir(fichier, "post-installation")
    controler(p, fichier)
    if simulation:
        return deploiement.simuler(p, fichier)
    N = [n for n in noeuds_choisis(p, noms) if deploiement.destructif(p, n)]
    if N and (not etapes or {"donnees", "ceph-osd"} & set(etapes)):
        confirmer(N, "Les disques suivants seront utilisés pour les données et Ceph (refusés s'ils ne sont pas vides) :", confirme,
                  lambda n: " ".join(deploiement.destructif(p, n)))
        confirme = [n["nom"] for n in N]
    deploiement.deployer(p, fichier, set(confirme), etapes, refaire, cle, noms)
    journal("\nPOST-INSTALLATION TERMINÉE")
    for n in p["noeuds"]:
        journal(f"  {n['nom']} : https://{deploiement.ip(n)}:8006")


# ------------------------------------------------------------------ menus

def _projets():
    d = modele.dossier_projets()
    return sorted(x for x in (os.listdir(d) if os.path.isdir(d) else []) if os.path.isfile(os.path.join(d, x, "projet.toml")))


def _pause():
    try:
        input("\nEntrée pour revenir au menu...")
    except EOFError:
        raise interface.Quitter()


def assister(u, fichier, nom):
    p = modele.charger(fichier) if os.path.exists(fichier) else modele.nouveau(nom)
    a = p.get("assistant", {})
    if a.get("etape", "niveau") != "niveau":
        r = u.menu("Reprise", "Ce projet n'est pas terminé.", [("suite", "Reprendre où je m'étais arrêté"), ("debut", "Repasser toutes les questions (réponses gardées)")], "suite")
        if r is None:
            return
        if r == "debut":
            a["etape"] = "niveau"
    if not assistant.Assistant(u, p, fichier).lancer():
        return
    try:
        A = controler(p, fichier, False)
        texte = "Le projet est valide.\n\n" + "\n".join(f"- {m}" for _, m in A)
    except Erreur as e:
        texte = str(e)
    u.message("Bilan", texte)


def menu_projet(u, nom):
    fichier = modele.chemin_projet(nom)
    if not os.path.exists(fichier):
        assister(u, fichier, nom)
    while os.path.exists(fichier):
        c = u.menu(f"Projet {nom}", "Dans l'ordre : TEST, puis ISO (ou MULTI-SERVEUR), puis POST-INSTALLATION une fois les serveurs démarrés.", [
            ("test", "TEST              tout vérifier, sans rien modifier"),
            ("iso", "ISO               une ISO par serveur"),
            ("recreer", "RECRÉER L'ISO     mêmes réponses, dernière version de Proxmox"),
            ("multi", "MULTI-SERVEUR     une ISO commune et un serveur de réponses"),
            ("post", "POST-INSTALLATION réseau, cluster, stockage, Ceph, sauvegardes"),
            ("vm", "Essayer une ISO dans une machine virtuelle"),
            ("modifier", "Modifier les réponses"), ("rapport", "Lire le rapport technique"), ("journal", "Lire le dernier journal")], "test")
        if c is None:
            return
        try:
            if c == "modifier":
                assister(u, fichier, nom)
                continue
            p = modele.charger(fichier)
            if c == "rapport":
                u.message("Rapport", rapport.texte(p, fichier, validation.valider(p)))
                continue
            if c == "journal":
                d = os.path.join(os.path.dirname(fichier), "journaux")
                L = sorted(os.listdir(d)) if os.path.isdir(d) else []
                if L:
                    with open(os.path.join(d, L[-1]), encoding="utf-8") as h:
                        u.message(L[-1], h.read()[-20000:])
                else:
                    u.message("Journal", "Aucun journal pour l'instant.")
                continue
            if c == "test":
                mode_test(p, fichier)
            elif c == "iso":
                noms = [n["nom"] for n in p["noeuds"]]
                r = u.cases("ISO", "Pour quels serveurs ? (environ 2 Go par ISO)", [(x, x) for x in noms], noms)
                if not r:
                    continue
                mode_iso(p, fichier, r)
            elif c == "recreer":
                mode_recreer(p, fichier)
            elif c == "multi":
                a = u.saisie("Multi-serveur", "Adresse IP de CE poste, joignable par les serveurs à installer.", "",
                             lambda x: None if validation.ip_ok(x) else "adresse IP invalide")
                if not a:
                    continue
                mode_multi(p, fichier, a)
            elif c == "post":
                r = u.menu("Post-installation", "Les serveurs doivent être installés et démarrés.", [("simuler", "Simuler : afficher les commandes"), ("lancer", "Lancer pour de vrai")], "simuler")
                if not r:
                    continue
                mode_post(p, fichier, simulation=r == "simuler")
            elif c == "vm":
                d = os.path.join(os.path.dirname(fichier), "iso")
                L = [x for x in sorted(os.listdir(d)) if x.endswith(".iso") and not x.startswith("commune")] if os.path.isdir(d) else []
                if not L:
                    u.message("Essai", "Créez d'abord une ISO.")
                    continue
                r = u.menu("Essai", "Quelle ISO ?", [(x, x) for x in L])
                if not r:
                    continue
                n = next(n for n in p["noeuds"] if r.startswith(n["nom"] + "-pve"))
                vm.essayer(p, n, os.path.join(d, r), os.path.join(os.path.dirname(fichier), "vm", n["nom"]))
        except Erreur as e:
            journal(f"\nERREUR : {e}")
        except KeyboardInterrupt:
            journal("\ninterrompu")
        _pause()


def menu(u):
    while True:
        L = _projets()
        c = u.menu(f"Proxmox ISO Builder {VERSION}", "Chaque projet décrit un serveur ou un cluster.",
                   [("nouveau", "Nouveau projet")] + [(f"p:{x}", f"Ouvrir : {x}") for x in L] + [("quitter", "Quitter")], f"p:{L[0]}" if L else "nouveau")
        if c in (None, "quitter"):
            return
        if c == "nouveau":
            def libre(x):
                try:
                    return "ce projet existe déjà" if os.path.exists(modele.chemin_projet(x)) else None
                except Erreur as e:
                    return str(e)
            nom = u.saisie("Nouveau projet", "Nom du projet (ex. maison, prod-paris).", "", libre)
            if nom and not nom.endswith(".toml"):
                menu_projet(u, nom)
        else:
            menu_projet(u, c[2:])


def principal(argv=None):
    a = argparse.ArgumentParser(prog="pib", description="Proxmox ISO Builder : ISO d'installation automatisée Proxmox VE. Sans argument : menus interactifs.")
    a.add_argument("--version", action="version", version=VERSION)
    a.add_argument("--texte", action="store_true", help="questions en texte simple, sans fenêtres")
    s = a.add_subparsers(dest="c", metavar="commande")

    def cmd(nom, aide, projet=True):
        x = s.add_parser(nom, help=aide, description=aide)
        if projet:
            x.add_argument("projet", help="nom du projet, ou chemin d'un fichier .toml")
        return x
    eff = dict(action="append", default=[], metavar="NŒUD", help="confirme l'effacement des disques de ce nœud (répétable)")
    cmd("assistant", "crée ou modifie un projet")
    cmd("test", "mode TEST : vérifie tout sans rien modifier")
    x = cmd("iso", "mode ISO : une ISO par serveur")
    x.add_argument("--noeud", action="append", help="seulement ce nœud (répétable)")
    x.add_argument("--source", help="ISO officielle déjà téléchargée (sa somme SHA-256 est vérifiée)")
    x.add_argument("--confirme-effacement", **eff)
    x = cmd("recreer", "refait les ISO avec les réponses enregistrées, sur la dernière version de Proxmox VE")
    x.add_argument("--version", dest="version_pve", help="version voulue, ex. 9.3-1 (par défaut : la dernière publiée)")
    x.add_argument("--noeud", action="append", help="seulement ce nœud (répétable)")
    x.add_argument("--source", help="ISO officielle déjà téléchargée (sa somme SHA-256 est vérifiée)")
    x.add_argument("--confirme-effacement", **eff)
    x = cmd("multi", "mode MULTI-SERVEUR : une ISO commune et un serveur de réponses HTTPS")
    x.add_argument("--adresse", required=True, help="adresse IP de ce poste, joignable par les serveurs")
    x.add_argument("--port", type=int, default=8443)
    x.add_argument("--vlan", type=int, default=0, help="VLAN étiqueté à utiliser pendant l'installation (ISO 9.3 ou plus)")
    x.add_argument("--source", help="ISO officielle déjà téléchargée")
    x.add_argument("--iso-seulement", action="store_true", help="crée l'ISO sans démarrer le serveur")
    x.add_argument("--confirme-effacement", **eff)
    x = cmd("deployer", "mode POST-INSTALLATION : configure les serveurs installés, par SSH")
    x.add_argument("--simulation", action="store_true", help="affiche les commandes sans se connecter")
    x.add_argument("--etape", action="append", help="seulement cette étape, même déjà faite (répétable) : " + ", ".join(e[0] for e in deploiement.ETAPES))
    x.add_argument("--noeud", action="append", help="seulement ce nœud (répétable)")
    x.add_argument("--refaire", action="store_true", help="rejoue les étapes déjà réussies")
    x.add_argument("--cle", help="clé SSH privée à utiliser")
    x.add_argument("--confirme-effacement", **eff)
    cmd("scripts", "écrit les scripts de post-installation, à copier soi-même sur les serveurs")
    x = cmd("vm", "essaie l'ISO d'un nœud dans une machine virtuelle QEMU")
    x.add_argument("--noeud", help="obligatoire si le projet a plusieurs nœuds")
    x.add_argument("--iso", help="ISO à essayer (par défaut, celle du projet)")
    x.add_argument("--memoire", type=int, default=3072, help="en Mio")
    x.add_argument("--port-ssh", type=int, default=2222)
    x.add_argument("--port-web", type=int, default=8006)
    x.add_argument("--sans-ecran", action="store_true")
    cmd("rapport", "écrit le rapport technique")
    x = cmd("materiel", "détecte disques et cartes réseau", False)
    x.add_argument("--ssh", help="machine distante, ex. root@192.168.1.50 (par défaut : cette machine)")
    x.add_argument("--json", action="store_true", help="format à fournir à l'assistant")
    x = cmd("telecharger", "télécharge et vérifie une ISO officielle", False)
    x.add_argument("version_pve", nargs="?", default=modele.DEFAUT)
    cmd("versions", "liste les ISO Proxmox VE utilisables", False)
    o = a.parse_args(argv)
    try:
        if not o.c:
            menu(interface.choisir(o.texte))
        elif o.c == "materiel":
            i = materiel.detecter(o.ssh)
            if o.json:
                import json
                print(json.dumps(i, indent=1, ensure_ascii=False))
            else:
                print("\n".join(["Disques :"] + ["  " + materiel.libelle_disque(d) for d in i["disques"]] + ["Cartes réseau :"] + ["  " + materiel.libelle_carte(c) for c in i["cartes"]]))
        elif o.c == "telecharger":
            print(iso.obtenir(o.version_pve))
        elif o.c == "versions":
            print("\n".join(iso.versions_disponibles()))
        else:
            f = modele.chemin_projet(o.projet)
            if o.c == "assistant":
                assister(interface.choisir(o.texte), f, o.projet)
                return 0
            p = modele.charger(f)
            if o.c == "test":
                mode_test(p, f)
            elif o.c == "iso":
                mode_iso(p, f, o.noeud, o.source, o.confirme_effacement)
            elif o.c == "recreer":
                mode_recreer(p, f, o.version_pve, o.noeud, o.source, o.confirme_effacement)
            elif o.c == "multi":
                mode_multi(p, f, o.adresse, o.port, o.source, o.confirme_effacement, not o.iso_seulement, o.vlan)
            elif o.c == "deployer":
                mode_post(p, f, o.confirme_effacement, o.simulation, o.etape, o.refaire, o.cle, o.noeud)
            elif o.c == "scripts":
                controler(p, f)
                for n, d in deploiement.preparer(p, f).items():
                    print(f"{n} : {d}")
            elif o.c == "rapport":
                print(rapport.ecrire(p, f, validation.valider(p)))
            elif o.c == "vm":
                if not o.noeud and len(p["noeuds"]) > 1:
                    raise Erreur("précisez --noeud : " + ", ".join(n["nom"] for n in p["noeuds"]))
                n = noeuds_choisis(p, [o.noeud or p["noeuds"][0]["nom"]])[0]
                i = o.iso or os.path.join(os.path.dirname(f), "iso", f"{n['nom']}-pve{p['projet']['version_pve']}-EFFACE-DISQUES.iso")
                if not os.path.isfile(i):
                    raise Erreur(f"ISO introuvable : {i}")
                vm.essayer(p, n, os.path.abspath(i), os.path.join(os.path.dirname(f), "vm", n["nom"]), o.port_ssh, o.port_web, o.memoire, not o.sans_ecran)
    except Erreur as e:
        journal(f"ERREUR : {e}", ecran=False)
        print(f"ERREUR : {e}", file=sys.stderr)
        return 1
    except interface.Quitter:
        print("\nProjet enregistré, à reprendre quand vous voulez.")
    except KeyboardInterrupt:
        print("\nInterrompu.", file=sys.stderr)
        return 130
    return 0
