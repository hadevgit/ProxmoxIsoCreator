"""Journal d'exécution, à l'écran et dans <projet>/journaux/. Aucun secret n'y est écrit."""
import datetime
import os
import re

_fichier = None
SECRETS = re.compile(r"\$(?:y|6|5|2[aby])\$\S+|pve\d+[a-z]-[0-9a-f]{10}")


def ouvrir(fichier_projet, action):
    global _fichier
    d = os.path.join(os.path.dirname(fichier_projet), "journaux")
    os.makedirs(d, mode=0o700, exist_ok=True)
    _fichier = os.path.join(d, f"{datetime.datetime.now():%Y%m%d-%H%M%S}-{action}.log")
    journal(f"début : {action}", ecran=False)
    return _fichier


def journal(texte, ecran=True):
    texte = SECRETS.sub("<masqué>", texte)
    if ecran:
        print(texte, flush=True)
    if _fichier:
        with open(os.open(_fichier, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600), "a", encoding="utf-8") as f:
            f.write(f"{datetime.datetime.now():%F %T} {texte}\n")
