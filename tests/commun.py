import os
import shutil
import sys
import tempfile
import unittest

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RACINE)
from pib import assistant, iso, modele, versions  # noqa: E402

iso.versions_disponibles = lambda: sorted(versions.SHA256, reverse=True)     # pas de réseau pendant les tests

EXEMPLES = sorted(os.path.join(RACINE, "examples", f) for f in os.listdir(os.path.join(RACINE, "examples")) if f.endswith(".toml"))
HASH = assistant.empreinte_mdp("mot de passe de test")
CLE = "ssh-ed25519 " + "A" * 68 + " test"


def exemple(i):
    """Exemple n° i, complété comme le ferait l'assistant."""
    p = modele.charger(EXEMPLES[i - 1])
    p["systeme"]["mot_de_passe_hash"] = HASH
    p["systeme"]["cles_ssh"] = [CLE]
    return p


class Cas(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="pib-test-")
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.fichier = os.path.join(self.tmp, "project.toml")
