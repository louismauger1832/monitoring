"""Banc de la carte Charge (J16 lot A, 30/12/2026) : tout est local, jamais la vraie prise.

  faux Shelly (working/charge/faux_shelly.py, 127.0.0.1:PORT_FAUX)
  service de charge RÉEL en essai (working/charge/charge.py --essai : refuse la vraie prise et le vrai dossier)
  relais d'essai J16 (COPIE ~/Projet/tension_servs/work/j16/tension_servs, --essai, jeton de TEST tiré ici) avec
     RELAIS_CHARGE_* (faux dossier, fausse batterie, faux Shelly) et RELAIS_VIVANT_ESSAI (flux de l'appli)
  faux relevé (tests_serveur/banc_v3.py vivant) pour que la fenêtre soit « en ligne ».
Chaque processus est lancé sous `timeout` et arrêté par son PID exact (arreter()).
Ports : 8551 (faux Shelly), 8552 (relais) ; 8553 / 8554 pour le 2e banc (relais J6 j16b) ; ceux du banc du lot S (8531 / 8496) ne sont jamais pris.
"""
import json
import os
import secrets
import socket
import subprocess
import time
import urllib.request
from pathlib import Path

ICI = Path(__file__).resolve().parent
WORKING = ICI.parent
CHARGE_DIR = Path(os.environ.get("CHARGE_CODE_DIR") or WORKING / "charge")
RELAIS_DIR = Path(os.environ.get("RELAIS_CODE") or Path.home() / "Projet" / "tension_servs" / "work" / "j16" /
                  "tension_servs")
BANC_V3 = WORKING / "tests_serveur" / "banc_v3.py"
PY = "/usr/bin/python3"
PORT_FAUX, PORT_RELAIS = 8551, 8552


def libre(port):
    with socket.socket() as s:
        return s.connect_ex(("127.0.0.1", port)) != 0


def _attendre(cond, limite, pas=0.1):
    fin = time.monotonic() + limite
    while time.monotonic() < fin:
        if cond():
            return True
        time.sleep(pas)
    return bool(cond())


class BancCharge:
    def __init__(self, dossier, lecture=0.5, toggle=6, renouvellement=2, duree_s=1800, relais_dir=None,
                 port_faux=PORT_FAUX, port_relais=PORT_RELAIS):
        self.relais_dir = Path(relais_dir) if relais_dir else RELAIS_DIR
        from conftest import exiger_code_serveur
        exiger_code_serveur(self.relais_dir)
        self.port_faux, self.port_relais = port_faux, port_relais
        self.dossier = Path(dossier)
        self.donnees = self.dossier / "donnees"
        self.batterie = self.dossier / "bat"
        self.donnees.mkdir(parents=True, exist_ok=True)
        self.batterie.mkdir(parents=True, exist_ok=True)
        self.vivant = self.dossier / "etat_vivant.json"
        self.jeton = secrets.token_urlsafe(24)            # jeton de TEST, jamais le vrai
        self.lecture, self.toggle, self.renouvellement = lecture, toggle, renouvellement
        self.duree_s = duree_s
        self.p = {}
        self.niveau(50)

    url = property(lambda s: f"http://127.0.0.1:{s.port_relais}")
    faux_url = property(lambda s: f"http://127.0.0.1:{s.port_faux}")

    # ---- fausse batterie (capacity / status), lue par le service et par le relais
    def niveau(self, pct, statut="Discharging"):
        for nom, val in (("capacity", str(pct)), ("status", statut)):
            tmp = self.batterie / (nom + ".tmp")
            tmp.write_text(val + "\n")
            os.replace(tmp, self.batterie / nom)

    def faux(self, cmd):
        with urllib.request.urlopen(f"{self.faux_url}/_faux/{cmd}", timeout=5) as r:
            return json.loads(r.read())

    def sortie(self):
        return self.faux("etat")["statut"]["output"]

    def ecrire_intention(self, mode="auto", seuils=None):
        d = {"v": 1, "rev": 0, "mode": mode, "seuils": seuils or {"bas": 5, "haut": 95}, "t": time.time(), "vus": []}
        tmp = self.donnees / "intention.json.banc.tmp"
        tmp.write_text(json.dumps(d))
        os.replace(tmp, self.donnees / "intention.json")

    def intention(self):
        try:
            return json.loads((self.donnees / "intention.json").read_text())
        except (OSError, ValueError):
            return {}

    def journal(self):
        try:
            return [json.loads(l) for l in (self.donnees / "journal.jsonl").read_text().splitlines() if l.strip()]
        except OSError:
            return []

    def sets(self):
        return [e for e in self.faux("journal")["journal"] if e.get("methode") == "Switch.Set"]

    # ---- processus
    def _lancer(self, nom, cmd, **kw):
        err = open(self.dossier / f"{nom}.err", "ab")
        self.p[nom] = subprocess.Popen(["timeout", f"{self.duree_s + 120}s"] + cmd, stdout=subprocess.DEVNULL,
                                       stderr=err, **kw)
        return self.p[nom]

    def lancer(self, service=True):
        if not (libre(self.port_faux) and libre(self.port_relais)):
            raise RuntimeError(f"ports {self.port_faux} / {self.port_relais} occupés")
        self._lancer("vivant", [PY, "-B", str(BANC_V3), "vivant", str(self.vivant), "--duree", str(self.duree_s)])
        self._lancer("faux", [PY, "-B", str(CHARGE_DIR / "faux_shelly.py"), "--port", str(self.port_faux)])
        assert _attendre(lambda: not libre(self.port_faux), 10), "faux Shelly non démarré"
        assert _attendre(self.vivant.exists, 15), "faux relevé muet"
        env = dict(os.environ, RELAIS_JETON_ESSAI=self.jeton, RELAIS_JOURNAL_ESSAI=str(self.dossier / "relais.log"),
                   RELAIS_VIVANT_ESSAI=str(self.vivant), RELAIS_CHARGE_ESSAI=str(self.donnees),
                   RELAIS_CHARGE_PRISE_ESSAI=self.faux_url, RELAIS_CHARGE_BATTERIE_ESSAI=str(self.batterie),
                   RELAIS_CHARGE_CODE=str(CHARGE_DIR / "charge.py"), PYTHONDONTWRITEBYTECODE="1")
        pr = self._lancer("relais", [PY, "-B", "relais.py", "--essai", f"127.0.0.1:{self.port_relais}"],
                          cwd=str(self.relais_dir), env=env)
        ok = _attendre(lambda: pr.poll() is not None or self._get_ok(), 60, 0.3)
        if not ok or pr.poll() is not None:
            raise RuntimeError(f"relais d'essai non démarré (voir {self.dossier / 'relais.err'})")
        if service:
            self.lancer_service()

    def _get_ok(self):
        try:
            req = urllib.request.Request(self.url + "/v3/charge", headers={"Authorization": "Bearer " + self.jeton})
            with urllib.request.urlopen(req, timeout=3) as r:
                return r.status == 200
        except OSError:
            return False

    def get(self):
        req = urllib.request.Request(self.url + "/v3/charge", headers={"Authorization": "Bearer " + self.jeton})
        with urllib.request.urlopen(req, timeout=5) as r:
            return json.loads(r.read())

    def lancer_service(self):
        p = self._lancer("service", [PY, "-B", str(CHARGE_DIR / "charge.py"), "--essai", "--donnees",
                                     str(self.donnees), "--prise", self.faux_url, "--batterie", str(self.batterie),
                                     "--vivant", "", "--lecture", str(self.lecture), "--toggle", str(self.toggle),
                                     "--renouvellement", str(self.renouvellement)])
        assert _attendre(lambda: self._etat_pid() is not None, 10), "le service n'écrit pas etat.json"
        return p

    def _etat_pid(self):
        try:
            return json.loads((self.donnees / "etat.json").read_text()).get("pid")
        except (OSError, ValueError, AttributeError):
            return None

    def arreter_un(self, nom):
        p = self.p.pop(nom, None)
        if p is not None and p.poll() is None:
            p.terminate()                       # `timeout` transmet SIGTERM au processus qu'il porte
            try:
                p.wait(10)
            except subprocess.TimeoutExpired:
                p.kill()
                p.wait(5)

    def arreter(self):
        for nom in ("service", "relais", "faux", "vivant"):
            self.arreter_un(nom)
