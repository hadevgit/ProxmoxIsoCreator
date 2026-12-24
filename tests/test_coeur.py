"""Format de projet, validation et génération d'answer.toml."""
import copy
import os
import shutil
import unittest

from commun import EXEMPLES, HASH, Cas, exemple
from pib import iso, materiel, modele, noms, rapport, reponse, tomlio, validation
from pib.tomlio import Erreur


class Projet(Cas):
    def test_toml_aller_retour(self):
        d = {"a": 1, "b": 'é"\\\n\x7f', "c": True, "t": {"x-y": [1, 2], "aa:bb": "k", "vide": []}, "l": [{"n": "1", "s": {"z": 1.5}}, {"n": "2"}]}
        self.assertEqual(tomlio.tomllib.loads(tomlio.ecrire(d)), d)

    def test_projet_aller_retour_et_droits(self):
        for i in range(1, len(EXEMPLES) + 1):
            p = exemple(i)
            modele.enregistrer(p, self.fichier)
            self.assertEqual(modele.charger(self.fichier), p)
            self.assertEqual(os.stat(self.fichier).st_mode & 0o777, 0o600)

    def test_cle_inconnue_ou_mauvais_type_refuse(self):
        for d in ({"reseaux": {}}, {"reseau": {"passerele": "x"}}, {"reseau": {"vlan_admin": "10"}}, {"noeuds": [{"nome": "x"}]}, {"noeuds": [{"disques": "sda"}]}):
            with self.assertRaises(Erreur):
                modele.completer(d)

    def test_nom_de_projet_sans_evasion(self):
        for x in ("../x", "a/b", "", "-x", "a b"):
            with self.assertRaises(Erreur):
                modele.chemin_projet(x)


class Noms(Cas):
    """Le fichier de projet est en anglais, les anciens fichiers en français restent lisibles."""

    def test_toutes_les_cles_sont_traduites(self):
        self.assertEqual(set(noms.SECTIONS), set(modele.DEFAUTS) | {"assistant"})
        for s, v in modele.DEFAUTS.items():
            if isinstance(v, dict):
                self.assertEqual(set(noms.CLES[s]), set(v), s)
        self.assertEqual(set(noms.CLES["noeuds"]), set(modele.NOEUD))
        self.assertEqual(set(noms.CLES["stockages"]), validation.CHAMPS_STOCKAGE)
        for s, t in noms.CLES.items():
            self.assertEqual(len(set(t.values())), len(t), s)

    def test_aller_retour_et_ancien_fichier(self):
        for i in range(1, len(EXEMPLES) + 1):
            p = exemple(i)
            p["assistant"] = {"complet": True, "etape": "dns", "fini": False}
            f = noms.vers_fichier(p)
            self.assertFalse({"projet", "noeuds", "reseau", "donnees"} & set(f))
            self.assertNotIn("autonome", str(f))
            modele.enregistrer(p, self.fichier)
            self.assertEqual(modele.charger(self.fichier), p)
            tomlio.ecrire_fichier(self.fichier, tomlio.ecrire(p).replace("serial:", "serie:"))      # tel qu'écrit avant la 1.2
            self.assertEqual(modele.charger(self.fichier), p)

    def test_noms_refuses(self):
        for texte, attendu in (('[project]\nnom = "x"', "project.nom"), ('[projects]\nname = "x"', "projects"), ('[project]\ntype = "autonome"', "standalone"),
                               ('[network]\nbond = 3', "network.bond"), ('project = "x"', "project")):
            tomlio.ecrire_fichier(self.fichier, texte)
            with self.assertRaisesRegex(Erreur, attendu):
                modele.charger(self.fichier)


class Validation(Cas):
    def test_exemples_valides(self):
        for i in range(1, len(EXEMPLES) + 1):
            self.assertEqual(validation.bloquant(validation.valider(exemple(i))), [], EXEMPLES[i - 1])

    def test_exemples_sans_mot_de_passe_refuses(self):
        for f in EXEMPLES:
            self.assertIn("mot de passe root", " ".join(validation.bloquant(validation.valider(modele.charger(f)))))

    def refuse(self, i, modif, attendu):
        p = exemple(i)
        modif(p)
        E = validation.bloquant(validation.valider(p))
        self.assertTrue(any(attendu in e for e in E), f"« {attendu} » absent de {E}")

    def test_refus(self):
        def met(*chemin, v):
            def f(p):
                for c in chemin[:-1]:
                    p = p[c]
                p[chemin[-1]] = v
            return f
        for i, modif, attendu in [
            (1, met("noeuds", 0, "ip", v="192.168.1.0/24"), "adresse IP invalide"),
            (1, met("noeuds", 0, "ip", v="192.168.1.1/24"), "même adresse que la passerelle"),
            (1, met("reseau", "passerelle", v="10.0.0.1"), "n'est pas dans"),
            (1, met("noeuds", 0, "nom", v="PVE_1"), "nom d'hôte invalide"),
            (1, met("noeuds", 0, "disques", v=[]), "aucun disque système"),
            (1, met("noeuds", 0, "disques", v=["sda", "sdb"]), "un seul disque"),
            (1, met("projet", "version_pve", v="8.4-1"), "9.1 et suivantes"),
            (1, met("projet", "version_pve", v="neuf"), "version Proxmox VE invalide"),
            (1, met("reseau", "vlan_admin", v=1), "entre 2 et 4094"),
            (2, met("disques", "raid", v="raidz-1"), "au moins 3"),
            (2, met("disques", "raid", v="raid10"), "au moins 4"),
            (2, met("noeuds", 0, "donnees", v=["sdc"]), "data.type vaut"),
            (2, met("sauvegarde", "empreinte", v="AA:BB"), "empreinte SHA-256"),
            (2, met("stockages", 0, "export", v="volume1"), "commence par"),
            (2, met("vlans", 0, "reseau", v="192.168.10.0/25"), "chevauche"),
            (2, met("vlans", 1, "id", v=50), "déclaré deux fois"),
            (3, met("noeuds", 1, "ip", v="192.168.20.11/24"), "en double"),
            (3, met("noeuds", 1, "cartes", v=["bc:24:11:00:01:01", "bc:24:11:00:02:02"]), "MAC en double"),
            (3, met("noeuds", 1, "cartes", v=["bc:24:11:00:02:02"]), "au moins 2 cartes"),
            (3, met("cluster", "qdevice", v=""), "au moins 3 votes"),
            (3, met("cluster", "qdevice", v="192.168.20.11"), "extérieure"),
            (3, met("cluster", "nom", v="un-nom-bien-trop-long"), "nom du cluster"),
            (3, met("disques", "fs", v="ext4"), "RAID"),
            (3, met("projet", "version_pve", v="9.2-1"), "9.3"),
            (3, met("reseau", "mode", v="dhcp"), "IP fixes"),
            (3, met("replications", 0, "cible", v="pve09"), "nœud cible inconnu"),
            (4, met("projet", "version_pve", v="9.1-1"), "9.3"),
            (4, met("noeuds", 0, "osd", v=["serial:SYS1A"]), "plusieurs usages"),
            (4, met("ceph", "version", v="reef"), "indisponible"),
            (4, met("noeuds", 2, "osd", v=[]), "3 copies"),
            (4, met("reseau", "second_pont", v=False), "vmbr1 non défini"),
            (4, met("nomenclature", "modele", v="{truc}"), "naming.template"),
            (4, met("stockages", 0, "cible", v="disque1"), "iqn."),
            (4, met("stockages", 1, "id", v="san1"), "en double"),
        ]:
            with self.subTest(attendu=attendu, exemple=i):
                self.refuse(i, modif, attendu)

    def test_ceph_a_deux_noeuds_refuse(self):
        self.refuse(4, lambda p: p["noeuds"].pop(), "au moins 3 nœuds")

    def test_disques_par_modele(self):
        p = exemple(2)
        p["noeuds"][0].update(disques=["model:Samsung*"], donnees=[])
        p["donnees"]["type"] = "aucun"
        self.assertEqual(validation.bloquant(validation.valider(p)), [])

    def test_validation_ne_plante_jamais(self):
        """Chaque valeur remplacée par une valeur vide ou absurde : des erreurs lisibles, jamais d'exception."""
        def variantes(d, chemin=()):
            for k, v in (d.items() if isinstance(d, dict) else enumerate(d)):
                yield (*chemin, k), v
                if isinstance(v, (dict, list)):
                    yield from variantes(v, (*chemin, k))
        for i in range(1, len(EXEMPLES) + 1):
            p = exemple(i)
            for chemin, v in list(variantes(p)):
                for x in {str: ["", "???", "é/|'\""], int: [-1, 0, 99999], list: [[]], bool: [not v]}.get(type(v), []):
                    q = copy.deepcopy(p)
                    c = q
                    for k in chemin[:-1]:
                        c = c[k]
                    c[chemin[-1]] = x
                    with self.subTest(chemin=chemin, valeur=x):
                        if not validation.bloquant(validation.valider(q)):
                            for n in q["noeuds"]:
                                reponse.texte(q, n)
                            rapport.texte(q, self.fichier, [])


def inventaire():
    D = [("sda", "AAA", "M1_AAA", "0x1"), ("sdb", "BBB", "M1_BBB", "0x2"), ("sdc", "CCC", "M1_CCC", "0x3"), ("sdd", "DDD", "M1_DDD", "0x4")]
    return {"disques": [{"nom": n, "taille": 480e9, "rotatif": False, "transport": "sata", "modele": "M1", "serie": s, "partitions": 0,
                         "udev": {"ID_SERIAL": l, "ID_SERIAL_SHORT": s, "ID_WWN": w, "ID_PATH": "pci-" + n}} for n, s, l, w in D],
            "cartes": [{"nom": "eno1", "mac": "BC:24:11:00:00:01", "debit": 1000, "lien": True}]}


class Reponse(Cas):
    def test_reseau_fixe(self):
        r = reponse.construire(exemple(2), exemple(2)["noeuds"][0])
        self.assertEqual(r["network"]["filter"], {"ID_NET_NAME_MAC": "*bc2411000001"})
        self.assertEqual((r["network"]["cidr"], r["network"]["gateway"], r["network"]["dns"]), ("192.168.10.11/24", "192.168.10.1", "192.168.10.1"))
        self.assertEqual(r["global"]["root-password-hashed"], HASH)

    def test_lacp_et_vlan(self):
        p = exemple(4)
        n = reponse.construire(p, p["noeuds"][0])["network"]
        self.assertEqual(n["bond"], {"members": ["bc:24:11:01:01:01", "bc:24:11:01:01:02"], "mode": "802.3ad", "hash-policy": "layer3+4"})
        self.assertEqual(n["vlan"], {"vid": 10})
        self.assertNotIn("filter", n)

    def test_dhcp(self):
        p = exemple(1)
        p["reseau"].update(mode="dhcp", passerelle="", dns=[])
        p["noeuds"][0].update(ip="", cartes=[])
        self.assertEqual(validation.bloquant(validation.valider(p)), [])
        self.assertEqual(reponse.construire(p, p["noeuds"][0])["network"], {"source": "from-dhcp"})

    def test_filtre_distingue_chaque_disque(self):
        inv = inventaire()
        for series in (["AAA"], ["BBB", "CCC"], ["AAA", "BBB", "DDD"]):
            f = reponse.filtre_series(series, inv)
            touches = [d["serie"] for d in inv["disques"] if any(d["udev"].get(k) == v for k, v in f.items())]
            self.assertEqual(touches, series)

    def test_filtre_refuse_ambigu(self):
        inv = inventaire()
        inv["disques"][1]["serie"] = "AAA"
        with self.assertRaises(Erreur):
            reponse.filtre_series(["AAA"], inv)
        with self.assertRaises(Erreur):
            reponse.filtre_series(["1", "2", "3"])

    def test_controle_du_materiel(self):
        p = exemple(2)
        n = p["noeuds"][0]
        n["disques"] = ["serial:AAA", "serial:ZZZ"]
        A = materiel.controler(p, n, inventaire())
        self.assertEqual([m for x, m in A if x == "erreur"], ["pve01 : disque serial:ZZZ absent de l'inventaire"])

    def test_adresses_vlan(self):
        p = exemple(4)
        v = modele.vlan_role(p, "ceph-public")
        self.assertEqual([modele.ip_vlan(p, n, v) for n in p["noeuds"]], ["10.10.30.11/24", "10.10.30.12/24", "10.10.30.13/24"])
        p["noeuds"][0]["adresses"] = {"30": "10.10.30.99/24"}
        self.assertEqual(modele.ip_vlan(p, p["noeuds"][0], v), "10.10.30.99/24")

    def test_rapport_sans_secret(self):
        for i in range(1, len(EXEMPLES) + 1):
            p = exemple(i)
            t = rapport.texte(p, self.fichier, validation.valider(p))
            self.assertNotIn(HASH, t)


@unittest.skipUnless(shutil.which(iso.OUTIL), "outil officiel absent")
class OutilOfficiel(Cas):
    """Chaque combinaison est soumise à proxmox-auto-install-assistant validate-answer."""

    def accepte(self, p):
        self.assertEqual(validation.bloquant(validation.valider(p)), [])
        for n in p["noeuds"]:
            f = os.path.join(self.tmp, n["nom"] + ".toml")
            tomlio.ecrire_fichier(f, reponse.texte(p, n))
            self.assertIn("no errors found", iso.valider_reponse(f))

    def test_exemples(self):
        for i in range(1, len(EXEMPLES) + 1):
            self.accepte(exemple(i))

    def test_disques(self):
        for fs, niveaux in validation.RAID.items():
            for raid, nb in niveaux.items():
                for comp in validation.COMPRESSION.get(fs, ["on"]):
                    p = exemple(1)
                    p["disques"].update(fs=fs, raid=raid, hdsize=100, compress=comp, swapsize=0, maxroot=20, maxvz=0, minfree=5, arc_max=2048)
                    p["noeuds"][0]["disques"] = [f"sd{x}" for x in "abcdef"[:nb]]
                    with self.subTest(fs=fs, raid=raid, compress=comp):
                        self.accepte(p)

    def test_modele_abonnement_et_carte_par_nom(self):
        p = exemple(1)
        p["noeuds"][0].update(disques=["model:Samsung*"], abonnement="pve2c-0123456789", cartes=["eno1"])
        self.accepte(p)

    def test_agregations_claviers(self):
        for m in validation.AGREGATIONS[1:]:
            for h in validation.HACHAGES:
                p = exemple(3)
                p["reseau"].update(agregation=m, hachage=h)
                self.accepte(p)
        for k in validation.CLAVIERS:
            p = exemple(1)
            p["systeme"]["clavier"] = k
            self.accepte(p)

    def test_l_outil_refuse_bien_une_erreur(self):
        f = os.path.join(self.tmp, "x.toml")
        tomlio.ecrire_fichier(f, reponse.texte(exemple(1), exemple(1)["noeuds"][0]).replace("ext4", "ext9"))
        with self.assertRaises(Erreur):
            iso.valider_reponse(f)


if __name__ == "__main__":
    unittest.main()
