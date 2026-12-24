"""Post-installation, serveur de réponses et vérification des ISO."""
import glob
import json
import os
import ssl
import subprocess
import threading
import urllib.error
import urllib.request
from pathlib import Path
from unittest import mock

from commun import EXEMPLES, HASH, RACINE, Cas, exemple
from pib import cli, deploiement, iso, journal, modele, reponse, serveur, vm
from pib.tomlio import Erreur


class PostInstallation(Cas):
    def simuler(self, i, modif=None):
        p = exemple(i)
        if modif:
            modif(p)
        L = []
        with mock.patch.object(deploiement, "journal", L.append):
            deploiement.simuler(p, self.fichier)
        return "\n".join(L)

    def test_syntaxe_bash(self):
        for f in glob.glob(os.path.join(RACINE, "postinstall", "*.sh")) + glob.glob(os.path.join(RACINE, "*.sh")) + glob.glob(os.path.join(RACINE, "tools", "*.sh")):
            subprocess.run(["bash", "-n", f], check=True)

    def test_serveur_simple_ne_fait_que_le_necessaire(self):
        t = self.simuler(1)
        for x in ("pvecm", "pveceph", "pvesm add", "network"):
            self.assertNotIn(x, t)
        self.assertIn("dist-upgrade", t)

    def test_vlan_et_stockages(self):
        t = self.simuler(2)
        self.assertIn("pvesh create /nodes/pve01/network --iface vmbr0.50 --type vlan --cidr 10.10.50.11/24 --comments LYON1-STOCKAGE-50", t)
        self.assertIn("pvesh create /cluster/sdn/vnets --vnet vm110 --zone vlan0 --tag 110 --alias LYON1-DMZ-110", t)
        self.assertIn("pvesm add nfs nas1 --server 10.10.50.5 --export /volume1/proxmox --content iso\\,vztmpl\\,backup", t)
        self.assertIn("pvesm add pbs pbs --server 192.168.10.20", t)

    def test_cluster_a_deux(self):
        t = self.simuler(3)
        self.assertIn("[pve01] + pvecm create duo --link0 10.10.20.11 --link1 192.168.20.11", t)
        self.assertIn("[pve02] + pvecm add 192.168.20.11 --link0 10.10.20.12 --link1 192.168.20.12 --use_ssh 1", t)
        self.assertEqual(t.count("+ pvecm qdevice setup"), 1)
        self.assertLess(t.index("[pve02] + apt-get -q -y install corosync-qdevice"), t.index("pvecm qdevice setup"))
        self.assertIn("ha-manager rules add node-affinity pib-vm100 --resources vm:100 --nodes pve01", t)
        self.assertIn("pvesr create-local-job 100-0 pve02", t)

    def test_ceph(self):
        t = self.simuler(4)
        self.assertEqual(t.count("+ pveceph init"), 1)
        self.assertIn("--network 10.10.30.0/24 --cluster-network 10.10.40.0/24", t)
        self.assertEqual((t.count("+ pveceph mon create"), t.count("+ pveceph osd create"), t.count("+ pveceph pool create")), (3, 12, 1))
        self.assertLess(t.index("pveceph mds create"), t.index("pveceph fs create"))
        self.assertLess(t.index("pvecm create"), t.index("pvecm add"))
        self.assertIn("--type bond --slaves nic_bc241101010", t.replace("\\", ""))
        self.assertIn("--mtu 9000", t)

    def test_simulation_d_une_seule_etape(self):
        L = []
        with mock.patch.object(deploiement, "journal", L.append):
            deploiement.simuler(exemple(4), self.fichier, ["network"])
        self.assertEqual([l for l in L if l.startswith("\n==")], ["\n== Réseau et VLAN"])
        with self.assertRaisesRegex(Erreur, "étape inconnue : reseau"):
            deploiement.simuler(exemple(4), self.fichier, ["reseau"])

    def test_vrai_nom_de_noeud(self):
        for f in (Path(__file__).resolve().parent.parent / "postinstall").glob("*.sh"):
            self.assertNotIn("/nodes/localhost", f.read_text(), f.name)

    def test_valeurs_hostiles_sans_execution(self):
        """Aucune valeur du projet ne peut être interprétée par Bash."""
        temoin = os.path.join(self.tmp, "pirate")
        p = exemple(2)
        for x in (f"$(touch {temoin})", f"`touch {temoin}`", f"'; touch {temoin}; '", "a b|c"):
            p["stockages"][0]["export"] = x
            p["sauvegarde"]["datastore"] = x
            with mock.patch.object(deploiement, "journal", lambda *_: None):
                deploiement.simuler(p, self.fichier)
        self.assertFalse(os.path.exists(temoin))

    def test_refus_hors_proxmox(self):
        D = deploiement.preparer(exemple(1), self.fichier)
        r = subprocess.run(["bash", "10-repos.sh"], cwd=D["pve01"], capture_output=True, text=True)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("ERREUR", r.stderr)

    def test_disque_non_vide_refuse(self):
        """disque_vierge lit lsblk : tout ce qui n'est pas un disque nu est refusé."""
        D = deploiement.preparer(exemple(1), self.fichier)["pve01"]
        b = os.path.join(self.tmp, "bin")
        os.makedirs(b)
        for contenu, ok in (("disk ", True), ("disk ext4", False), ("disk \npart ", False), ("disk \npart ext4\nlvm ", False), ("disk zfs_member", False)):
            with open(os.path.join(b, "lsblk"), "w") as f:
                f.write(f"#!/bin/bash\n[[ $* == *-dno* ]] && {{ echo disk; exit; }}\nprintf '%s\\n' '{contenu}'\n")
            os.chmod(os.path.join(b, "lsblk"), 0o755)
            s = "id(){ echo 0; }; pveversion(){ :; }; hostname(){ echo pve01; }; . ./common.sh; disque_vierge /dev/sdz"
            r = subprocess.run(["bash", "-c", s], cwd=D, capture_output=True, text=True, env={**os.environ, "PATH": b + ":" + os.environ["PATH"]})
            self.assertEqual(r.returncode == 0, ok, (contenu, r.stderr))

    def test_configuration_sans_secret(self):
        for i in range(1, len(EXEMPLES) + 1):
            for n in exemple(i)["noeuds"]:
                self.assertNotIn(HASH, deploiement.configuration(exemple(i), n))


class Confirmation(Cas):
    def test_iso_refusee_sans_confirmation(self):
        p = exemple(3)
        with mock.patch("sys.stdin") as s, mock.patch.object(iso, "obtenir") as o, mock.patch("builtins.print"):
            s.isatty.return_value = False
            with self.assertRaisesRegex(Erreur, "confirm-wipe pve02"):
                cli.mode_iso(p, self.fichier, confirme=["pve01"])
            o.assert_not_called()

    def test_nom_mal_tape(self):
        with mock.patch("sys.stdin") as s, mock.patch("builtins.input", return_value="oui"), mock.patch("builtins.print"):
            s.isatty.return_value = True
            with self.assertRaisesRegex(Erreur, "abandon"):
                cli.confirmer(exemple(1)["noeuds"], "test", [], lambda n: "")


class Iso(Cas):
    def test_somme_fausse_refusee(self):
        f = os.path.join(self.tmp, "x.iso")
        with open(f, "wb") as h:
            h.write(b"faux")
        with mock.patch.object(iso, "somme_officielle", return_value="0" * 64), mock.patch.object(iso, "journal"):
            with self.assertRaisesRegex(Erreur, "SHA-256 incorrect"):
                iso.obtenir("9.3-1", f)

    def test_somme_publiee_differente_de_la_connue(self):
        r = mock.MagicMock()
        r.__enter__.return_value.read.return_value = b"0" * 64 + b"  proxmox-ve_9.3-1.iso\n"
        with mock.patch("urllib.request.urlopen", return_value=r):
            with self.assertRaisesRegex(Erreur, "sécurité"):
                iso.somme_officielle("9.3-1")

    def test_telechargement_corrompu_supprime(self):
        def faux(cmd, **k):
            with open(cmd[cmd.index("-o") + 1], "wb") as h:
                h.write(b"tronque")
            return mock.Mock(returncode=0)
        with mock.patch.dict(os.environ, PIB_ISO=self.tmp), mock.patch.object(iso.subprocess, "run", faux), mock.patch.object(iso, "journal"), \
                mock.patch.object(iso, "somme_officielle", return_value="0" * 64):
            with self.assertRaises(Erreur):
                iso.obtenir("9.3-1")
        self.assertEqual(os.listdir(self.tmp), [])

    def test_journal_masque_les_secrets(self):
        journal.ouvrir(self.fichier, "x")
        journal.journal(f"hash {HASH} cle pve2c-0123456789", ecran=False)
        with open(journal._fichier) as f:
            t = f.read()
        journal._fichier = None
        self.assertNotIn(HASH, t)
        self.assertNotIn("0123456789", t)


class ServeurDeReponses(Cas):
    def setUp(self):
        super().setUp()
        self.p = exemple(3)
        R = {n["nom"]: reponse.texte(self.p, n) for n in self.p["noeuds"]}
        c, k, self.emp = serveur.certificat(self.tmp, "127.0.0.1")
        self.assertEqual(os.stat(k).st_mode & 0o077, 0)
        self.jeton = serveur.jeton(self.tmp)
        self.s = serveur.creer(serveur.table(self.p, R), "127.0.0.1", 0, c, k, self.jeton)
        self.ctx = ssl.create_default_context(cafile=c)
        threading.Thread(target=self.s.serve_forever, daemon=True).start()
        self.addCleanup(self.s.server_close)
        self.addCleanup(self.s.shutdown)

    def demander(self, corps, jeton=None, chemin="/answer"):
        r = urllib.request.Request(f"https://127.0.0.1:{self.s.server_port}{chemin}", data=corps, headers={"Authorization": f"Bearer {jeton or self.jeton}"})
        with mock.patch.object(serveur, "journal"):
            try:
                with urllib.request.urlopen(r, context=self.ctx, timeout=10) as x:
                    return x.status, x.read().decode()
            except urllib.error.HTTPError as e:
                with e:
                    return e.code, ""

    def test_reponses(self):
        corps = lambda *m: json.dumps({"network_interfaces": [{"link": "e", "mac": x} for x in m]}).encode()
        code, t = self.demander(corps("00:00:00:00:00:01", "BC:24:11:00:02:02"))
        self.assertEqual(code, 200)
        self.assertIn('fqdn = "pve02.duo.lan"', t)
        self.assertEqual(self.demander(corps("00:00:00:00:00:01"))[0], 404)
        self.assertEqual(self.demander(corps("bc:24:11:00:02:02"), "pib:faux")[0], 403)
        self.assertEqual(self.demander(corps("bc:24:11:00:02:02"), chemin="/")[0], 404)
        for x in (b"pas du json", b"[]", b'{"network_interfaces": 3}'):
            self.assertEqual(self.demander(x)[0], 400)

    def test_mac_obligatoire(self):
        with self.assertRaises(Erreur):
            serveur.table(exemple(1), {"pve01": ""})


class MachineVirtuelle(Cas):
    def test_commande(self):
        p = exemple(2)
        with mock.patch.object(vm.subprocess, "run"):
            c = " ".join(vm.commande(p, p["noeuds"][0], "/x.iso", self.tmp, 2222, 8006))
        self.assertIn("serial=S4EWNX0R100002", c)
        self.assertIn("mac=bc:24:11:00:00:01", c)
        self.assertIn("hostfwd=tcp:127.0.0.1:2222-192.168.10.11:22", c)
        with self.assertRaises(Erreur):
            vm.commande(exemple(4), exemple(4)["noeuds"][0], None, self.tmp, 1, 2)


class Recreer(Cas):
    def setUp(self):
        super().setUp()
        self.f = os.path.join(self.tmp, "project.toml")
        p = exemple(1)
        p["projet"]["version_pve"] = "9.2-1"
        self.nom = p["noeuds"][0]["nom"]
        modele.enregistrer(p, self.f)
        self.L = []
        for cible, nom, val in ((cli, "journal", lambda m: None), (iso, "journal", lambda m: None), (iso, "_publiees", lambda: {"8.4-1", "9.2-1", "9.3-1", "9.4-1", "10.0-1"}), (iso, "valider_reponse", lambda f: "ok"),
                                (iso, "obtenir", lambda v, s=None: v), (iso, "preparer", lambda src, s, r: self.L.append((src, os.path.basename(s))))):
            m = mock.patch.object(cible, nom, val)
            m.start()
            self.addCleanup(m.stop)

    def version(self):
        return modele.charger(self.f)["projet"]["version_pve"]

    def test_derniere_version(self):
        avant = modele.charger(self.f)
        self.assertFalse(cli.principal(["recreate", self.f, "--confirm-wipe", self.nom]))
        self.assertEqual(self.L, [("9.4-1", f"{self.nom}-pve9.4-1-EFFACE-DISQUES.iso")])
        apres = modele.charger(self.f)
        self.assertEqual(apres["projet"].pop("version_pve"), "9.4-1")
        avant["projet"].pop("version_pve")
        self.assertEqual(apres, avant)          # toutes les autres réponses sont gardées

    def test_version_choisie(self):
        cli.mode_recreer(modele.charger(self.f), self.f, "9.3-1", confirme=[self.nom])
        self.assertEqual(self.version(), "9.3-1")

    def test_echec_ne_change_rien(self):
        with mock.patch.object(iso, "preparer", side_effect=Erreur("panne")), self.assertRaisesRegex(Erreur, "panne"):
            cli.mode_recreer(modele.charger(self.f), self.f, confirme=[self.nom])
        self.assertEqual(self.version(), "9.2-1")

    def test_confirmation_exigee(self):
        with open(os.devnull) as h, mock.patch.object(cli.sys, "stdin", h), self.assertRaisesRegex(Erreur, "confirm-wipe"):
            cli.mode_recreer(modele.charger(self.f), self.f)
        self.assertEqual((self.L, self.version()), ([], "9.2-1"))

    def test_generation_inconnue_et_site_injoignable(self):
        with self.assertRaisesRegex(Erreur, "pas encore gérée"):
            cli.mode_recreer(modele.charger(self.f), self.f, "10.0-1", confirme=[self.nom])
        with mock.patch.object(iso, "_publiees", side_effect=OSError("hors ligne")), self.assertRaisesRegex(Erreur, "--version"):
            cli.mode_recreer(modele.charger(self.f), self.f, confirme=[self.nom])


if __name__ == "__main__":
    import unittest
    unittest.main()
