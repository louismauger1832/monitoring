"""Banc des onglets Processus et Claude (J3 lot P, 24/12/2026) : le banc J2 (banc.Banc : faux relevé, jeton de TEST,
port 8490-8499) avec le relais d'essai de ~/essais/mv3s (il sert /v3/claude), plus :
  - une FAUSSE base d'historique (tests_serveur/banc_v3.creer_historique : 2 jours de minutes, ~50 événements) ;
  - de faux journaux Claude (tests_serveur/banc_claude.py, secrets factices) ;
  - une CIBLE d'arrêt : copie de /bin/sleep nommée « cible_essai » (seul nom de RELAIS_ARRET_ESSAI), lancée sous
    `timeout` ; rattachée à la discussion S1 du faux banc Claude. Rien d'autre n'est arrêtable sur ce relais.
Tout processus lancé est arrêté par son PID exact (arreter()). Jamais le vrai relais, jamais le vrai jeton.

    python banc_j3.py <dossier> <secondes>      lance, écrit url/port dans <dossier>/banc.json (sans le jeton), attend
"""
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import banc as banc_j2

ICI = Path(__file__).resolve().parent
SERVEUR = ICI.parent / "tests_serveur"
CODE_RELAIS = Path.home() / "essais" / "mv3s" / "tension_servs"
NOM_CIBLE = "cible_essai"


class BancJ3(banc_j2.Banc):
    def __init__(self, dossier, port=None, duree_vivant=1800):
        from conftest import exiger_code_serveur
        exiger_code_serveur(CODE_RELAIS, SERVEUR)
        super().__init__(dossier, port, duree_vivant)
        self.db = self.dossier / "historique.db"
        self.bc = self.dossier / "bc"
        self.cibles = []

    def lancer_cible(self, duree_s=900):
        """Un processus « cible_essai » (copie de sleep) ; rend son PID."""
        exe = self.dossier / NOM_CIBLE
        if not exe.exists():
            shutil.copy2(shutil.which("sleep") or "/bin/sleep", exe)
        p = subprocess.Popen(["timeout", f"{duree_s + 30}s", str(exe), str(duree_s)], stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL)
        self.cibles.append(p)
        fin = time.monotonic() + 5
        pid = None
        while time.monotonic() < fin and pid is None:
            for d in os.listdir("/proc"):
                if not d.isdigit():
                    continue
                try:
                    st = open(f"/proc/{d}/stat").read()
                except OSError:
                    continue
                if f"({NOM_CIBLE})" in st and int(st[st.rfind(")") + 2:].split()[1]) == p.pid:
                    pid = int(d)
                    break
            time.sleep(0.05)
        assert pid, "cible_essai introuvable dans /proc"
        return pid

    def preparer(self):
        sys.path.insert(0, str(SERVEUR))
        import banc_v3        # noqa: E402  fausse base
        if not self.db.exists():
            banc_v3.creer_historique(str(self.db))
        cible = self.lancer_cible()
        subprocess.run(["/usr/bin/python3", "-B", str(SERVEUR / "banc_claude.py"), str(self.bc), "--pid", str(cible)],
                       stdout=subprocess.DEVNULL, check=True, timeout=60)
        self.cible = cible
        return cible

    def lancer_relais(self, attente_s=25):
        env = dict(os.environ, RELAIS_JETON_ESSAI=self.jeton, RELAIS_JOURNAL_ESSAI=str(self.journal),
                   RELAIS_VIVANT_ESSAI=str(self.vivant), RELAIS_HISTORIQUE_DB_ESSAI=str(self.db),
                   RELAIS_ARRET_ESSAI=NOM_CIBLE, RELAIS_AGENTS_ESSAI=str(self.bc / "claude"),
                   RELAIS_CLAUDE_SESSIONS_ESSAI=str(self.bc / "sessions"),
                   RELAIS_CLAUDE_PROJET_ESSAI=str(self.bc / "Projet"), PYTHONDONTWRITEBYTECODE="1")
        self.p_relais = subprocess.Popen(
            ["timeout", "60m", banc_j2.PYTHON_SERVEUR, "-B", "relais.py", "--essai", f"127.0.0.1:{self.port}"],
            cwd=str(CODE_RELAIS), env=env, stdout=subprocess.DEVNULL, stderr=open(self.dossier / "relais.err", "ab"))
        fin = time.monotonic() + attente_s
        while time.monotonic() < fin:
            if self.p_relais.poll() is not None:
                raise RuntimeError(f"relais d'essai arrêté au démarrage (voir {self.dossier / 'relais.err'})")
            try:
                with urllib.request.urlopen(self.requete("/v3/instantane"), timeout=3) as r:
                    if r.status == 200 and json.loads(r.read()).get("v") == 3:
                        return
            except OSError:
                pass
            time.sleep(0.3)
        raise RuntimeError("relais d'essai injoignable après le démarrage")

    def requete(self, chemin):
        return urllib.request.Request(self.url + chemin, headers={"Authorization": "Bearer " + self.jeton})

    def lire(self, chemin, delai=10):
        with urllib.request.urlopen(self.requete(chemin), timeout=delai) as r:
            return json.loads(r.read())

    def attendre_claude_complet(self, delai_s=40):
        """/v3/claude lu en entier (lecture.partiel faux), attente bornée. Rend la dernière réponse."""
        fin = time.monotonic() + delai_s
        d = None
        while time.monotonic() < fin:
            d = self.lire("/v3/claude")
            if not (d.get("lecture") or {}).get("partiel"):
                return d
            time.sleep(1)
        return d

    def tout_lancer(self):
        self.preparer()
        self.lancer_vivant()
        self.lancer_relais()

    def arreter(self):
        super().arreter()
        for p in self.cibles:
            if p.poll() is None:
                p.terminate()
                try:
                    p.wait(5)
                except subprocess.TimeoutExpired:
                    p.kill()
                    p.wait(5)
        self.cibles = []


if __name__ == "__main__":
    b = BancJ3(sys.argv[1], duree_vivant=int(sys.argv[2]) + 30)
    try:
        b.tout_lancer()
        (Path(sys.argv[1]) / "banc.json").write_text(json.dumps({"url": b.url, "port": b.port, "cible": b.cible}))
        print(json.dumps({"url": b.url, "port": b.port}), flush=True)
        time.sleep(int(sys.argv[2]))
    finally:
        b.arreter()
