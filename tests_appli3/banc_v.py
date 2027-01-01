"""Banc du J3 lot V (Vue d'ensemble + Batterie) : relais d'essai de ~/essais/mv3s (copie du relais en service),
faux relevé (tests_serveur/banc_v3.py vivant), et FAUSSE base historique de 31 jours écrite ici, réaliste pour la
batterie : décharges (~3 W) jusqu'à la coupure « batterie vide » (événement arret_pc, trou de 1 à 3 h), recharges
(sans watts de batterie), longues périodes sur secteur ; RAPL toujours mesuré ; quelques pics.

- Jeton de TEST tiré au hasard (banc.Banc) ; port libre 8490-8499 ; tout est lancé sous `timeout` et arrêté par PID.
- Faux relevé : banc_v3.py, l'heure de début des processus fixe (vivant_debut_fixe).
- RELAIS_ARRET_ESSAI=sleep : seul un `sleep` lancé par le test est arrêtable (jamais un vrai processus).

    python banc_v.py <dossier> <secondes>      (lance, affiche url + port, attend, arrête)
"""
import json
import os
import random
import sqlite3
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ICI = Path(__file__).resolve().parent
sys.path.insert(0, str(ICI))
import banc as _banc  # noqa: E402

MV3S = Path.home() / "essais" / "mv3s"
SCHEMA = """
CREATE TABLE IF NOT EXISTS meta(cle TEXT PRIMARY KEY, valeur TEXT);
CREATE TABLE IF NOT EXISTS minute(t INTEGER PRIMARY KEY, cpu REAL, cpu_max REAL, charge REAL, ram_mo REAL,
  conso_w REAL, batterie_pct REAL, batterie_etat TEXT, temp_c REAL, rapl_w REAL);
CREATE TABLE IF NOT EXISTS minute_groupe(t INTEGER, groupe_id TEXT, type TEXT, cpu REAL, ram_mo REAL);
CREATE TABLE IF NOT EXISTS evenement(t REAL, type TEXT, sujet TEXT, detail_json TEXT);
CREATE INDEX IF NOT EXISTS evenement_t ON evenement(t);
CREATE INDEX IF NOT EXISTS minute_groupe_t ON minute_groupe(groupe_id, t);
"""
GROUPES = [("devis.service", "site"), ("orbit.service", "site"), ("session-c17.scope", "claude"),
           ("relais.service", "service"), ("nginx.service", "systeme")]


def creer_base(chemin, jours=31, fin=None, graine=3):
    """Écrit la fausse base ; rend un résumé (minutes sur batterie, coupures) pour vérifier les statistiques."""
    fin = int(time.time() // 60 * 60) if fin is None else fin
    t = fin - jours * 86400
    r = random.Random(graine)
    con = sqlite3.connect(str(chemin))
    con.execute("PRAGMA journal_mode=WAL")
    con.executescript(SCHEMA)
    con.execute("INSERT OR REPLACE INTO meta VALUES ('schema_version', '1')")
    lignes, lg, ev = [], [], []
    pct, etat = 100.0, "pleine"
    resume = {"minutes_batterie": 0, "minutes_mesurees": 0, "coupures": 0}
    phase_fin = t + r.randint(2, 6) * 3600
    boot = 0
    while t < fin:
        if t >= phase_fin:                         # changement de phase
            if etat in ("pleine", "secteur"):
                etat, phase_fin = "decharge", t + 10 ** 9
            elif etat == "charge":
                etat, phase_fin = "pleine", t + r.randint(3, 14) * 3600
        cpu = max(2.0, min(100.0, 18 + 12 * r.random() + (60 if r.random() < 0.004 else 0)))
        if etat == "decharge":
            w = round(2.6 + cpu / 60 + r.random() * 0.3, 2)
            pct -= w / 53.3 * 100 / 60
            if pct <= 3:                             # coupure voulue : batterie vide, PC éteint 1 à 3 h
                eteint = r.randint(60, 180) * 60
                ev.append((t, "arret_pc", f"boot{boot}", json.dumps(
                    {"boot": f"boot{boot}", "duree_s": 30000, "eteint_s": eteint, "cause": "batterie_vide"})))
                resume["coupures"] += 1
                boot += 1
                t += eteint
                ev.append((t, "demarrage_pc", f"boot{boot}", json.dumps({"boot": f"boot{boot}"})))
                pct, etat, phase_fin = 3.0, "charge", 10 ** 12
                continue
        else:
            w = None
            if etat == "charge":
                pct = min(100.0, pct + 0.8)
                if pct >= 100:
                    phase_fin = t
        p_aff = round(pct)
        lignes.append((t, round(cpu, 1), round(min(100, cpu + 9), 1), round(cpu / 50, 2), 1900.0 + r.randint(-40, 40),
                       w, p_aff, etat, 48.0 + r.random() * 4, round(2.2 + cpu / 35, 2)))
        resume["minutes_mesurees"] += 1
        if w is not None:
            resume["minutes_batterie"] += 1
        for i, (gid, ty) in enumerate(GROUPES):
            lg.append((t, gid, ty, round(max(0.1, cpu / (i + 2) * r.random()), 1), 60.0 + 20 * i))
        if cpu > 75 and r.random() < 0.3:
            ev.append((t + 20, "pic", "chromium", json.dumps(          # forme du relevé (releve/evenements.py)
                {"debut": t + 20, "fin": t + 60, "duree_s": 40, "cpu_moy": round(cpu - 3, 1),
                 "cpu_max": round(min(100, cpu + 9), 1),
                 "coupables": [{"pid": 5000 + len(ev), "nom": "chromium", "unite": "session-c17.scope",
                                "groupe": "claude", "part_pct": 60, "cpu_s": round(cpu * .24, 1)}]})))
        t += 60
    con.executemany("INSERT OR REPLACE INTO minute VALUES (?,?,?,?,?,?,?,?,?,?)", lignes)
    con.executemany("INSERT INTO minute_groupe VALUES (?,?,?,?,?)", lg)
    con.executemany("INSERT INTO evenement VALUES (?,?,?,?)", ev)
    con.commit()
    con.close()
    return resume


def vivant_debut_fixe(chemin, duree):
    """Faux relevé de banc_v3.py, mais l'heure de début d'un processus reste fixe (comme le vrai relevé : c'est
    l'heure de démarrage lue dans /proc). banc_v3 la fait dériver avec l'heure, ce qui ferait croire à l'appli
    qu'un nouveau processus a pris la place (lignes du top 5 entièrement repeintes toutes les 2 s)."""
    sys.path.insert(0, str(_banc.BANC_V3.parent))
    import banc_v3
    debuts = {}
    proc_avant = banc_v3.Faux._proc

    def _proc(self, t):
        d = proc_avant(self, t)
        for p in d["top"]:
            p["debut"] = debuts.setdefault(p["pid"], p["debut"])
        return d
    banc_v3.Faux._proc = _proc
    banc_v3.boucle_vivant(chemin, duree)


class BancV(_banc.Banc):
    """Banc du lot V : code du relais ~/essais/mv3s/tension_servs, fausse base de 31 jours, arrêt de `sleep`."""

    def __init__(self, dossier, port=None, duree_vivant=1800):
        from conftest import exiger_code_serveur
        exiger_code_serveur(MV3S)
        super().__init__(dossier, port, duree_vivant)
        self.db = self.dossier / "historique.db"
        self.resume_base = None

    def preparer_base(self):
        if not self.db.exists():
            self.resume_base = creer_base(self.db)
        (self.dossier / "resume_base.json").write_text(json.dumps(self.resume_base), encoding="utf-8")

    def lancer_relais(self, attente_s=20):
        env = dict(os.environ, RELAIS_JETON_ESSAI=self.jeton, RELAIS_JOURNAL_ESSAI=str(self.journal),
                   RELAIS_VIVANT_ESSAI=str(self.vivant), RELAIS_HISTORIQUE_DB_ESSAI=str(self.db),
                   RELAIS_ARRET_ESSAI="sleep", PYTHONDONTWRITEBYTECODE="1")
        self.p_relais = subprocess.Popen(
            ["timeout", "60m", _banc.PYTHON_SERVEUR, "-B", "relais.py", "--essai", f"127.0.0.1:{self.port}"],
            cwd=str(MV3S / "tension_servs"), env=env, stdout=subprocess.DEVNULL,
            stderr=open(self.dossier / "relais.err", "ab"))
        fin = time.monotonic() + attente_s
        while time.monotonic() < fin:
            if self.p_relais.poll() is not None:
                raise RuntimeError(f"relais d'essai arrêté au démarrage (voir {self.dossier / 'relais.err'})")
            try:
                req = urllib.request.Request(self.url + "/v3/instantane",
                                             headers={"Authorization": "Bearer " + self.jeton})
                with urllib.request.urlopen(req, timeout=3) as rep:
                    if rep.status == 200 and json.loads(rep.read()).get("v") == 3:
                        return
            except OSError:
                pass
            time.sleep(0.3)
        raise RuntimeError("relais d'essai injoignable après le démarrage")

    def lancer_vivant(self):
        self.p_vivant = subprocess.Popen(
            ["timeout", f"{self.duree_vivant + 60}s", _banc.PYTHON_SERVEUR, "-B", str(Path(__file__).resolve()),
             "vivant", str(self.vivant), str(self.duree_vivant)],
            stdout=subprocess.DEVNULL, stderr=open(self.dossier / "vivant.err", "ab"))
        fin = time.monotonic() + 15
        while not self.vivant.exists() and time.monotonic() < fin:
            time.sleep(0.1)
        assert self.vivant.exists(), "le faux relevé n'écrit pas etat_vivant.json"

    def lancer(self):
        self.preparer_base()
        self.lancer_vivant()
        self.lancer_relais()


if __name__ == "__main__" and len(sys.argv) == 4 and sys.argv[1] == "vivant":
    vivant_debut_fixe(sys.argv[2], float(sys.argv[3]))
elif __name__ == "__main__":
    b = BancV(sys.argv[1], duree_vivant=int(sys.argv[2]) + 30)
    try:
        b.lancer()
        print(json.dumps({"url": b.url, "port": b.port}), flush=True)
        time.sleep(int(sys.argv[2]))
    finally:
        b.arreter()
