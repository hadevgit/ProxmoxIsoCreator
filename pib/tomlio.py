"""Lecture et écriture TOML (l'écriture n'existe pas dans la bibliothèque standard)."""
import json
import os
import re
import tempfile

try:
    import tomllib
except ModuleNotFoundError:          # Python < 3.11 (Debian 11, Ubuntu 22.04)
    import tomli as tomllib          # paquet python3-tomli


class Erreur(Exception):
    """Erreur prévue, affichée à l'utilisateur sans trace Python."""


def _cle(k):
    return k if re.fullmatch(r"[A-Za-z0-9_-]+", k) else json.dumps(k, ensure_ascii=False)


def _valeur(v):
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return repr(v)
    if isinstance(v, str):
        return json.dumps(v, ensure_ascii=False).replace("\x7f", "\\u007f")
    if isinstance(v, (list, tuple)):
        return "[" + ", ".join(_valeur(x) for x in v) + "]"
    if isinstance(v, dict):
        return "{ " + ", ".join(f"{_cle(k)} = {_valeur(x)}" for k, x in v.items()) + " }" if v else "{}"
    raise Erreur(f"type non géré en TOML : {type(v).__name__}")


def ecrire(d, chemin=()):
    """Dictionnaire -> texte TOML. Les listes de dictionnaires deviennent des [[tableaux]]."""
    simples, tables = [], []
    for k, v in d.items():
        if v is None:
            continue
        if isinstance(v, dict):
            tables.append((k, v))
        elif isinstance(v, list) and v and all(isinstance(x, dict) for x in v):
            tables.append((k, v))
        else:
            simples.append(f"{_cle(k)} = {_valeur(v)}")
    out = "\n".join(simples) + ("\n" if simples else "")
    for k, v in tables:
        nom = ".".join(_cle(x) for x in (*chemin, k))
        for t in (v if isinstance(v, list) else [v]):
            titre = f"[[{nom}]]" if isinstance(v, list) else f"[{nom}]"
            out += f"\n{titre}\n{ecrire(t, (*chemin, k))}"
    return out


def charger(fichier):
    try:
        with open(fichier, "rb") as f:
            return tomllib.load(f)
    except FileNotFoundError:
        raise Erreur(f"fichier introuvable : {fichier}")
    except (tomllib.TOMLDecodeError, UnicodeDecodeError) as e:
        raise Erreur(f"{fichier} : TOML invalide ({e})")


def ecrire_fichier(fichier, texte, mode=0o600):
    """Écriture atomique : une coupure ne laisse jamais un fichier à moitié écrit."""
    dossier = os.path.dirname(os.path.abspath(fichier))
    os.makedirs(dossier, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=dossier)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(texte)
        os.chmod(tmp, mode)
        os.replace(tmp, fichier)
    except BaseException:
        os.unlink(tmp)
        raise
