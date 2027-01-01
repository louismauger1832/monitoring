"""Mesures du J3 lot V : CPU de l'appli au repos, Vue d'ensemble affichée (flux 0,7 s + courbe 12 h relue chaque
minute), en pâle puis en vif ; même protocole que mesure_J2.py (`python -m app3` hors écran, temps CPU du processus
sur 60 s après 20 s de mise en route), contre le banc du lot V. Plus : octets par heure des relectures de
l'historique (3 séries, morceau d'une minute, gzip), mesurés sur le banc.
Depuis la correction J3 v2 : aussi Vue d'ensemble ET aperçu Batterie (et Statistiques), pâle et vif, 2 passages,
dans le processus (méthode de la remesure du relecteur : temps CPU du processus sur `duree` s après 15 s).

    venv/bin/python -B tests_appli3/mesure_J3V.py [duree_s]   -> tests_appli3/mesure_J3V.json
"""
import gzip
import json
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

ICI = Path(__file__).resolve().parent
sys.path.insert(0, str(ICI))
from banc_v import BancV  # noqa: E402
from mesure_J2 import arreter, cpu_s, lancer_appli  # noqa: E402


def octets_morceau(banc):
    """Octets d'une relecture d'une minute des 3 séries de la courbe 12 h (corps gzip + ~300 o d'en-têtes)."""
    total = 0
    de = int(time.time()) - 120
    for serie in ("cpu", "batterie", "conso"):
        req = urllib.request.Request(f"{banc.url}/v3/historique?serie={serie}&de={de}&pas=60",
                                     headers={"Authorization": "Bearer " + banc.jeton, "Accept-Encoding": "gzip"})
        with urllib.request.urlopen(req, timeout=10) as r:
            corps = r.read()
            json.loads(gzip.decompress(corps) if r.headers.get("Content-Encoding") == "gzip" else corps)
            total += len(corps) + 300
    return total


def mesurer_pages(banc, duree):
    """{pale_vue: [p1, p2], pale_batterie: [...], ...} : appli dans ce processus, onglet affiché, au repos."""
    import os
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    sys.path.insert(0, str(ICI.parent))
    from PySide6.QtCore import QEventLoop, QTimer
    from PySide6.QtWidgets import QApplication
    from app3.fenetre import Fenetre
    from app3.ui import theme as theme_ui
    app = QApplication.instance() or QApplication([])

    def tourner(s):
        fin = time.monotonic() + s
        while time.monotonic() < fin:
            app.processEvents()
            time.sleep(0.005)

    def cpu(s):
        c0, t0 = time.process_time(), time.monotonic()
        b = QEventLoop()
        QTimer.singleShot(int(s * 1000), b.quit)
        b.exec()
        return round(100 * (time.process_time() - c0) / (time.monotonic() - t0), 2)

    res = {}
    for th in ("pale", "vif"):
        theme_ui.appliquer(app, th)
        f = Fenetre({"relais": banc.url, "jeton": banc.jeton, "theme": th})
        f.resize(1366, 768)
        f.show()
        f.demarrer_connexion()
        tourner(3)
        for passage in (1, 2):
            for cle, filtre in (("vue", None), ("batterie", {"vue": "apercu"}), ("batterie", {"vue": "stats"})):
                f.aller(cle, anime=False)
                if filtre:
                    f.pages[cle].filtrer(filtre)
                tourner(15)
                k = f"{th}_{cle}" + ("_stats" if filtre and filtre["vue"] == "stats" else "")
                res.setdefault(k, []).append(cpu(duree))
                print(k, passage, res[k][-1], flush=True)
        f.arreter_connexion()
        f.close()
        f.deleteLater()
        tourner(.3)
    return res


def main():
    duree = int(sys.argv[1]) if len(sys.argv) > 1 else 60
    base = Path(tempfile.mkdtemp(prefix="mesure3v_"))
    banc = BancV(base / "banc", duree_vivant=400 + 2 * 2 * 3 * (duree + 15) + 60)
    res = {"protocole": "python -m app3 hors écran, Vue d'ensemble affichée, CPU sur 60 s après 20 s"}
    try:
        banc.lancer()
        for theme in ("pale", "vif"):
            p, pid = lancer_appli(banc, base / f"conf_{theme}", 150, theme)
            time.sleep(20)
            c0, t0 = cpu_s(pid), time.monotonic()
            time.sleep(60)
            res[f"cpu_repos_60s_pct_d_un_coeur_{theme}"] = round(100 * (cpu_s(pid) - c0) / (time.monotonic() - t0), 2)
            arreter(p)
            time.sleep(2)
        res["pages_en_processus_pct"] = mesurer_pages(banc, duree)
        res["protocole_pages"] = (f"dans le processus, 1366×768, CPU sur {duree} s après 15 s, 2 passages "
                                  "(Vue, aperçu Batterie, Statistiques)")
        m = octets_morceau(banc)
        res["historique_octets_par_minute"] = m
        res["historique_mo_par_heure"] = round(m * 60 / 1e6, 3)
    finally:
        banc.arreter()
    (ICI / "mesure_J3V.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(res, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
