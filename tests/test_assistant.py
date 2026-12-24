"""L'assistant, piloté par des réponses écrites à l'avance."""
import os
import subprocess
import sys

from commun import CLE, RACINE, Cas, HASH
from pib import assistant, cli, materiel, modele, ui, validation
from test_coeur import inventaire


class Robot(ui.Base):
    """Répond selon le texte de la question, sinon garde la valeur proposée. « retours » : questions où revenir une fois en arrière."""

    def __init__(self, regles, retours=(), arret=None):
        self.regles, self.retours, self.arret, self.vues = regles, list(retours), arret, []

    def _r(self, texte, defaut):
        self.vues.append(texte)
        if self.arret and self.arret in texte:
            raise ui.Quitter()
        for r in self.retours:
            if r in texte:
                self.retours.remove(r)
                return None
        for k, v in self.regles.items():
            if k in texte:
                return v
        return defaut

    def message(self, titre, texte):
        self.vues.append(texte)

    def menu(self, titre, texte, options, defaut=None):
        r = self._r(texte, defaut or options[0][0])
        assert r is None or r in [t for t, _ in options], f"{r} pas dans {options} ({texte})"
        return r

    def cases(self, titre, texte, options, coches=()):
        r = self._r(texte, [t for t, _ in options if t in coches])
        assert r is None or set(r) <= {t for t, _ in options}, f"{r} pas dans {options}"
        return r

    def saisie(self, titre, texte, defaut="", verif=None):
        r = self._r(texte, str(defaut))
        assert r is None or not (verif and verif(r)), f"{texte} : « {r} » refusé, {verif(r)}"
        return r

    def secret(self, titre, texte):
        return self._r(texte, "motdepasse-de-test")


BASE = {"niveau de détail": "complet", "Adresse e-mail": "a@example.com", "Clés SSH autorisées": [], "Aucune clé SSH": "sans"}
CLUSTER = {**BASE, "Que voulez-vous": "cluster", "Nombre de nœuds": "3", "Adresse IP du premier nœud": "10.0.0.11/24", "Regrouper plusieurs cartes": "802.3ad",
           "second réseau physique": "oui", "Regrouper les cartes de ce second": "aucune", "VLAN de l'administration": "10",
           "Quels réseaux séparer": ["cluster", "ceph-public", "ceph-interne", "migration", "vm"], "Numéros des VLAN": "100 200",
           "Disques système : organisation": "zfs", "Installer Ceph": "oui", "Créer aussi un CephFS": "oui", "Autres disques locaux": "lvmthin"}
for i in (1, 2, 3):
    CLUSTER.update({f"pve0{i} : carte(s) réseau pour admin": f"bc:24:11:00:0{i}:01 BC-24-11-00-0{i}-02", f"pve0{i} : carte(s) réseau pour second": f"bc:24:11:00:0{i}:03",
                    f"pve0{i} : disques SYSTÈME": "sda sdb", f"pve0{i} : disques du stockage": "sdc", f"pve0{i} : disques de Ceph": "sdd sde"})


class TestAssistant(Cas):
    def lancer(self, robot, p=None):
        p = p or modele.nouveau("essai")
        return p, assistant.Assistant(robot, p, self.fichier).lancer()

    def test_serveur_simple_rapide(self):
        r = Robot({**BASE, "niveau de détail": "rapide", "Adresse IP du serveur": "192.168.1.50/24", "Nombre de serveurs": "1"})
        p, fini = self.lancer(r)
        self.assertTrue(fini)
        self.assertEqual(p["reseau"]["passerelle"], "192.168.1.1")
        self.assertEqual([m for m in validation.bloquant(validation.valider(p))], [])
        self.assertFalse([v for v in r.vues if "Installer Ceph" in v or "cluster (" in v or "swap" in v], "questions inutiles posées")
        self.assertEqual(modele.charger(self.fichier), modele.completer(p))
        with open(self.fichier) as f:
            self.assertNotIn("motdepasse-de-test", f.read())

    def test_cluster_complet(self):
        p, fini = self.lancer(Robot(CLUSTER))
        self.assertTrue(fini)
        self.assertEqual(validation.bloquant(validation.valider(p)), [])
        self.assertEqual([n["ip"] for n in p["noeuds"]], ["10.0.0.11/24", "10.0.0.12/24", "10.0.0.13/24"])
        self.assertEqual({v["id"] for v in p["vlans"]}, {10, 20, 30, 40, 60, 100, 200})
        self.assertEqual(p["noeuds"][1]["cartes"], ["bc:24:11:00:02:01", "bc:24:11:00:02:02"])
        self.assertEqual(p["noeuds"][2]["osd"], ["sdd", "sde"])

    def test_retour_arriere(self):
        r = Robot(CLUSTER, retours=["Serveurs DNS", "Installer Ceph", "pve02 : disques SYSTÈME", "Nom du cluster"])
        p, fini = self.lancer(r)
        self.assertTrue(fini and not r.retours)
        self.assertEqual(validation.bloquant(validation.valider(p)), [])
        self.assertEqual(sum("Passerelle (" in v for v in r.vues), 2)

    def test_sauvegarde_et_reprise(self):
        r = Robot(CLUSTER, arret="Serveurs DNS")
        with self.assertRaises(ui.Quitter):
            self.lancer(r)
        p = modele.charger(self.fichier)
        self.assertEqual(p["assistant"]["etape"], "dns")
        r = Robot(CLUSTER)
        p, fini = self.lancer(r, p)
        self.assertTrue(fini and "Serveurs DNS" in r.vues[0])
        self.assertEqual(validation.bloquant(validation.valider(p)), [])

    def test_retour_au_type_autonome_nettoie(self):
        p, _ = self.lancer(Robot(CLUSTER))
        p, _ = self.lancer(Robot({**CLUSTER, "Que voulez-vous": "autonome", "Quels réseaux séparer": ["vm"], "Nombre de serveurs": "3"}), p)
        self.assertEqual(validation.bloquant(validation.valider(p)), [])

    def test_inventaire(self):
        materiel.enregistrer(self.fichier, "pve01", inventaire())
        r = Robot({**BASE, "Adresse IP du serveur": "192.168.1.50/24", "organisation": "zfs", "disques SYSTÈME": ["serie:BBB", "serie:CCC"]})
        p, fini = self.lancer(r)
        self.assertTrue(fini)
        self.assertEqual(p["noeuds"][0]["cartes"], ["bc:24:11:00:00:01"])
        self.assertEqual(cli.controler(p, self.fichier, False)[0][0], "avertissement")

    def test_questions_en_texte(self):
        """Interface texte réelle, à travers la commande pib."""
        env = {**os.environ, "PIB_PROJETS": self.tmp, "HOME": self.tmp, "https_proxy": "http://127.0.0.1:9"}      # aucun accès réseau
        os.makedirs(os.path.join(self.tmp, "t"))
        p = modele.nouveau("t")
        p["systeme"].update(mot_de_passe_hash=HASH, cles_ssh=[CLE], email="a@example.com")
        p["noeuds"] = [modele.noeud(nom="pve01", ip="192.168.1.9/24", cartes=["*"], disques=["sda"])]
        modele.enregistrer(p, os.path.join(self.tmp, "t", "projet.toml"))
        r = subprocess.run([os.path.join(RACINE, "pib.sh"), "--texte", "assistant", "t"], input="\n" * 60, text=True, capture_output=True, env=env)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("Le projet est valide", r.stdout, r.stdout[-1500:])


if __name__ == "__main__":
    import unittest
    unittest.main()
