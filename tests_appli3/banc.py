"""Banc des tests de l'appli 3.0 (J2 lot A) : relais d'essai v3 (copie ~/essais/mv3b/tension_servs) + FAUX relevé.

- Jeton de TEST tiré au hasard (jamais le vrai) passé par RELAIS_JETON_ESSAI.
- Faux relevé : ~/Projet/monitoring/working/tests_serveur/banc_v3.py vivant <fichier> (forme exacte du contrat J1),
  réécrit toutes les 0,7 s, s'arrête seul au bout de `duree_vivant` s.
- Port libre pris dans 8490-8499 (8496 / 8497 / 8498 évités : bancs de la skill relais-banc-essai).
- Tout processus lancé est précédé de `timeout` (garde-fou) et arrêté par son PID exact dans arreter().

Utilisable en script pour les mesures : python banc.py <dossier> <secondes> (lance, attend, arrête).
"""
import json
import os
import secrets
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

MV3B = Path.home() / "essais" / "mv3b"
CODE_RELAIS = MV3B / "tension_servs"
BANC_V3 = Path(__file__).resolve().parent.parent / "tests_serveur" / "banc_v3.py"
PORTS = (8493, 8494, 8495, 8492, 8491, 8490, 8499)
PYTHON_SERVEUR = "/usr/bin/python3"


def port_libre(ports=PORTS):
    for p in ports:
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            if s.connect_ex(("127.0.0.1", p)) != 0:
                return p
        finally:
            s.close()
    raise RuntimeError("aucun port libre entre 8490 et 8499")


class Banc:
    def __init__(self, dossier, port=None, duree_vivant=1800):
        from conftest import exiger_code_serveur
        exiger_code_serveur(CODE_RELAIS, BANC_V3)
        self.dossier = Path(dossier)
        self.dossier.mkdir(parents=True, exist_ok=True)
        self.port = port or port_libre()
        self.jeton = secrets.token_urlsafe(24)      # jeton de TEST
        self.vivant = self.dossier / "etat_vivant.json"
        self.journal = self.dossier / "relais_essai.log"
        self.duree_vivant = duree_vivant
        self.p_vivant = None
        self.p_relais = None

    @property
    def url(self):
        return f"http://127.0.0.1:{self.port}"

    def lancer_vivant(self):
        self.p_vivant = subprocess.Popen(
            ["timeout", f"{self.duree_vivant + 60}s", PYTHON_SERVEUR, "-B", str(BANC_V3), "vivant", str(self.vivant),
             "--duree", str(self.duree_vivant)],
            stdout=subprocess.DEVNULL, stderr=open(self.dossier / "vivant.err", "ab"))
        fin = time.monotonic() + 15
        while not self.vivant.exists() and time.monotonic() < fin:
            time.sleep(0.1)
        assert self.vivant.exists(), "le faux relevé n'écrit pas etat_vivant.json"

    def lancer_relais(self, attente_s=20):
        env = dict(os.environ, RELAIS_JETON_ESSAI=self.jeton, RELAIS_JOURNAL_ESSAI=str(self.journal),
                   RELAIS_VIVANT_ESSAI=str(self.vivant), PYTHONDONTWRITEBYTECODE="1")
        self.p_relais = subprocess.Popen(
            ["timeout", "60m", PYTHON_SERVEUR, "-B", "relais.py", "--essai", f"127.0.0.1:{self.port}"],
            cwd=str(CODE_RELAIS), env=env, stdout=subprocess.DEVNULL, stderr=open(self.dossier / "relais.err", "ab"))
        fin = time.monotonic() + attente_s
        while time.monotonic() < fin:
            if self.p_relais.poll() is not None:
                raise RuntimeError(f"relais d'essai arrêté au démarrage (voir {self.dossier / 'relais.err'})")
            try:
                req = urllib.request.Request(self.url + "/v3/instantane",
                                             headers={"Authorization": "Bearer " + self.jeton})
                with urllib.request.urlopen(req, timeout=3) as r:
                    if r.status == 200 and json.loads(r.read()).get("v") == 3:
                        return
            except OSError:
                pass
            time.sleep(0.3)
        raise RuntimeError("relais d'essai injoignable après le démarrage")

    def arreter_relais(self):
        """Coupure franche du relais (PID exact du `timeout` qui le porte ; il transmet le signal)."""
        p, self.p_relais = self.p_relais, None
        if p is not None and p.poll() is None:
            p.terminate()
            try:
                p.wait(10)
            except subprocess.TimeoutExpired:
                p.kill()
                p.wait(5)

    def arreter(self):
        self.arreter_relais()
        p, self.p_vivant = self.p_vivant, None
        if p is not None and p.poll() is None:
            p.terminate()
            try:
                p.wait(10)
            except subprocess.TimeoutExpired:
                p.kill()
                p.wait(5)

    def octets_flux_journal(self):
        """Octets envoyés par le relais sur les flux terminés (lu dans son journal : « flux v3 fini … N octets »)."""
        total = 0
        try:
            for ligne in self.journal.read_text(encoding="utf-8", errors="replace").splitlines():
                if "flux v3 fini" in ligne and " octets" in ligne:
                    morceau = ligne.split(" octets")[0].rsplit(" ", 1)[-1]
                    if morceau.isdigit():
                        total += int(morceau)
        except OSError:
            pass
        return total


if __name__ == "__main__":
    b = Banc(sys.argv[1], duree_vivant=int(sys.argv[2]) + 30)
    try:
        b.lancer_vivant()
        b.lancer_relais()
        print(json.dumps({"url": b.url, "port": b.port}), flush=True)
        time.sleep(int(sys.argv[2]))
    finally:
        b.arreter()
