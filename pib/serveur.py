"""Serveur de réponses : une seule ISO pour tous les serveurs, chacun reçoit sa configuration selon son adresse MAC.
Protocole : https://pve.proxmox.com/wiki/Automated_Installation#Answer_Fetched_via_HTTP"""
import hmac
import http.server
import json
import os
import secrets
import ssl
import subprocess

from . import modele, tomlio
from .journal import journal
from .tomlio import Erreur


def certificat(dossier, adresse):
    """Certificat autosigné, épinglé dans l'ISO par son empreinte SHA-256."""
    c, k = os.path.join(dossier, "serveur.crt"), os.path.join(dossier, "serveur.key")
    if not os.path.exists(c):
        os.makedirs(dossier, mode=0o700, exist_ok=True)
        r = subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:3072", "-nodes", "-days", "825", "-subj", "/CN=proxmox-iso-builder",
                            "-addext", f"subjectAltName=IP:{adresse}", "-keyout", k, "-out", c], capture_output=True, text=True, umask=0o077)
        if r.returncode:
            raise Erreur("création du certificat impossible : " + r.stderr[-300:])
    r = subprocess.run(["openssl", "x509", "-in", c, "-noout", "-fingerprint", "-sha256"], capture_output=True, text=True, check=True)
    return c, k, r.stdout.strip().split("=")[1]


def jeton(dossier):
    f = os.path.join(dossier, "jeton")
    if not os.path.exists(f):
        tomlio.ecrire_fichier(f, "pib:" + secrets.token_urlsafe(24))
    with open(f) as h:
        return h.read().strip()


def table(p, reponses):
    """MAC -> (nœud, texte de answer.toml)."""
    T = {}
    for n in p["noeuds"]:
        macs = [m for m in n["cartes"] + n["cartes2"] if modele.MAC.fullmatch(m)]
        if not macs:
            raise Erreur(f"{n['nom']} : une ISO commune demande une adresse MAC par serveur, pour les reconnaître")
        for m in macs:
            T[m] = (n["nom"], reponses[n["nom"]])
    return T


def creer(T, adresse, port, cert, cle, secret):
    class H(http.server.BaseHTTPRequestHandler):
        timeout = 20

        def _rendre(self, code, texte=""):
            b = texte.encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/toml")
            self.send_header("Content-Length", str(len(b)))
            self.end_headers()
            self.wfile.write(b)

        def do_POST(self):
            if self.path != "/answer":
                return self._rendre(404)
            if not hmac.compare_digest(self.headers.get("Authorization", "").encode(), f"Bearer {secret}".encode()):
                journal(f"refus : {self.client_address[0]} sans jeton valide")
                return self._rendre(403)
            try:
                nb = int(self.headers.get("Content-Length", 0))
                if not 0 < nb < 1 << 20:
                    return self._rendre(400)
                macs = [str(c.get("mac", "")).lower() for c in json.loads(self.rfile.read(nb)).get("network_interfaces", [])]
            except (ValueError, AttributeError, TypeError):
                return self._rendre(400)
            for m in macs:
                if m in T:
                    journal(f"{self.client_address[0]} ({m}) reçoit la configuration de {T[m][0]}")
                    return self._rendre(200, T[m][1])
            journal(f"{self.client_address[0]} : serveur inconnu, cartes {', '.join(macs)}")
            self._rendre(404)

        def log_message(self, *a):
            pass

    s = http.server.ThreadingHTTPServer((adresse, port), H)
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(cert, cle)
    s.socket = ctx.wrap_socket(s.socket, server_side=True, do_handshake_on_connect=False)
    return s
