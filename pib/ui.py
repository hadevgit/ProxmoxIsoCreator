"""Interface : fenêtres whiptail, ou questions en texte simple (--text, ou whiptail absent).
Toutes les méthodes renvoient None quand l'utilisateur veut revenir en arrière."""
import getpass
import os
import shutil
import subprocess
import sys


class Quitter(Exception):
    pass


class Base:
    def ouinon(self, titre, texte, defaut=True):
        r = self.menu(titre, texte, [("oui", "Oui"), ("non", "Non")], "oui" if defaut else "non")
        return None if r is None else r == "oui"


class Texte(Base):
    def _lire(self, invite):
        try:
            return input(invite).strip()
        except EOFError:
            raise Quitter()

    def _tete(self, titre, texte):
        print(f"\n=== {titre} ===\n{texte}")

    def message(self, titre, texte):
        self._tete(titre, texte)

    def menu(self, titre, texte, options, defaut=None):
        self._tete(titre, texte)
        for i, (t, l) in enumerate(options, 1):
            print(f"  {i}. {l}{'  [défaut]' if t == defaut else ''}")
        while True:
            r = self._lire("Choix (numéro, Entrée = défaut, r = retour) : ")
            if r == "r":
                return None
            if not r and defaut in [t for t, _ in options]:
                return defaut
            if r.isdigit() and 1 <= int(r) <= len(options):
                return options[int(r) - 1][0]
            print("Réponse non reconnue.")

    def cases(self, titre, texte, options, coches=()):
        self._tete(titre, texte)
        for i, (t, l) in enumerate(options, 1):
            print(f"  {i}. [{'x' if t in coches else ' '}] {l}")
        while True:
            r = self._lire("Numéros séparés par des espaces (Entrée = cochés, 0 = aucun, r = retour) : ")
            if r == "r":
                return None
            if not r:
                return [t for t, _ in options if t in coches]
            if r == "0":
                return []
            m = r.replace(",", " ").split()
            if all(x.isdigit() and 1 <= int(x) <= len(options) for x in m):
                return [options[int(x) - 1][0] for x in dict.fromkeys(m)]
            print("Réponse non reconnue.")

    def saisie(self, titre, texte, defaut="", verif=None):
        self._tete(titre, texte)
        while True:
            r = self._lire(f"Valeur [{defaut}] (r = retour, - = vide) : ")
            if r == "r":
                return None
            r = "" if r == "-" else (r or str(defaut))
            e = verif(r) if verif else None
            if not e:
                return r
            print(f"!! {e}")

    def secret(self, titre, texte):
        self._tete(titre, texte)
        return (getpass.getpass("Saisie masquée (vide = retour) : ") if sys.stdin.isatty() else self._lire("")) or None


class Whiptail(Base):
    def _taille(self, texte, lignes=0):
        c, h = shutil.get_terminal_size((80, 24))
        larg = max(60, min(c - 4, 96))
        nb = sum(1 + len(l) // (larg - 6) for l in texte.split("\n"))
        return max(10, min(h - 2, nb + lignes + 8)), larg, max(2, min(lignes, h - nb - 9))

    def _appel(self, titre, *args):
        env = dict(os.environ)
        if "utf" not in (env.get("LC_ALL") or env.get("LC_CTYPE") or env.get("LANG") or "").lower():
            env["LC_ALL"] = "C.UTF-8"
        r = subprocess.run(["whiptail", "--backtitle", "Proxmox ISO Builder    [Tab] boutons   [Espace] cocher   [Échap] retour",
                            "--title", titre, "--ok-button", "Suivant", "--cancel-button", "Retour", *args],
                           stderr=subprocess.PIPE, env=env)
        if r.returncode not in (0, 1, 255):
            raise RuntimeError(r.stderr.decode(errors="replace"))
        return r.stderr.decode() if r.returncode == 0 else None

    def message(self, titre, texte):
        h, l, _ = self._taille(texte)
        lignes = sum(max(1, -(-len(x) // (l - 4))) for x in texte.split("\n"))
        # la zone défilante prend le clavier (il faut alors Tab avant Entrée) : seulement si le texte dépasse
        self._appel(titre, *(["--scrolltext"] if lignes > h - 7 else []), "--msgbox", texte, str(h), str(l))

    def menu(self, titre, texte, options, defaut=None):
        h, l, n = self._taille(texte, len(options))
        # numéros plutôt qu'identifiants internes ; la valeur choisie est retrouvée par sa position
        plat = [x for i, (_, lib) in enumerate(options, 1) for x in (str(i), lib)]
        tags = [t for t, _ in options]
        d = ["--default-item", str(tags.index(defaut) + 1)] if defaut in tags else []
        r = self._appel(titre, *d, "--menu", texte, str(h), str(l), str(n), *plat)
        return None if r is None else tags[int(r) - 1]

    def cases(self, titre, texte, options, coches=()):
        h, l, n = self._taille(texte, len(options))
        plat = [x for i, (t, lib) in enumerate(options, 1) for x in (str(i), lib, "ON" if t in coches else "OFF")]
        r = self._appel(titre, "--separate-output", "--checklist", texte, str(h), str(l), str(n), *plat)
        return None if r is None else [options[int(x) - 1][0] for x in r.split()]

    def saisie(self, titre, texte, defaut="", verif=None):
        while True:
            h, l, _ = self._taille(texte)
            r = self._appel(titre, "--inputbox", texte, str(h), str(l), "--", str(defaut))
            if r is None:
                return None
            r = r.strip()
            e = verif(r) if verif else None
            if not e:
                return r
            self.message("À corriger", e)
            defaut = r

    def secret(self, titre, texte):
        h, l, _ = self._taille(texte)
        return self._appel(titre, "--passwordbox", texte, str(h), str(l)) or None


def choisir(texte=False):
    if texte or not shutil.which("whiptail") or not (sys.stdin.isatty() and sys.stdout.isatty()):
        return Texte()
    return Whiptail()
