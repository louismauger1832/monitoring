"""Coût de l'appli au repos sur les onglets Processus et Claude (J3 lot P) : CPU du processus (tous fils compris,
time.process_time) et octets reçus (flux + demandes de la page) sur N s, après une mise en route, contre le banc J3.
Fenêtre 1366×768, hors écran (sans composition de l'écran : ordre de grandeur, comme mesure_J2.py).

    QT_QPA_PLATFORM=offscreen venv/bin/python tests_appli3/mesure_J3P.py [secondes=60] [onglets=vue,processus,claude]
Référence : la Vue d'ensemble du J2 mesurée de la même façon dans la même fenêtre.
Sortie : tests_appli3/mesure_J3P.json
"""
import json
import os
import sys
import tempfile
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["MONITORING_DOSSIER"] = tempfile.mkdtemp(prefix="monitoring3_mes_")
sys.dont_write_bytecode = True
ICI = Path(__file__).resolve().parent
sys.path[:0] = [str(ICI.parent), str(ICI)]

from PySide6.QtCore import QEventLoop, QTimer  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from app3.fenetre import Fenetre  # noqa: E402
from app3.ui import theme as theme_ui  # noqa: E402
from banc_j3 import BancJ3  # noqa: E402


def tourner(app, s):
    fin = time.monotonic() + s
    while time.monotonic() < fin:
        app.processEvents()
        time.sleep(0.005)


def mesurer(app, f, dem, duree):
    o0 = (dem.octets if dem else 0) + f.connexion.octets_recus
    c0, t0 = time.process_time(), time.monotonic()
    boucle = QEventLoop()                 # la vraie boucle Qt (comme app.exec), arrêtée par un minuteur
    QTimer.singleShot(int(duree * 1000), boucle.quit)
    boucle.exec()
    c1, t1 = time.process_time(), time.monotonic()
    o1 = (dem.octets if dem else 0) + f.connexion.octets_recus
    return {"cpu_pct_un_coeur": round(100 * (c1 - c0) / (t1 - t0), 2),
            "mo_par_heure": round((o1 - o0) / (t1 - t0) * 3600 / 1e6, 2),
            "page_mo_par_heure": None}


def main():
    duree = int(sys.argv[1]) if len(sys.argv) > 1 else 60
    onglets = sys.argv[2].split(",") if len(sys.argv) > 2 else ("vue", "processus", "claude")
    app = QApplication.instance() or QApplication([])
    banc = BancJ3(Path(tempfile.mkdtemp(prefix="banc3p_mes_")), duree_vivant=4 * duree + 200)
    res = {"duree_s": duree}
    try:
        banc.tout_lancer()
        banc.attendre_claude_complet()
        for theme in ("pale", "vif"):
            theme_ui.appliquer(app, theme)
            f = Fenetre({"relais": banc.url, "jeton": banc.jeton, "theme": theme})
            f.resize(1366, 768)
            f.show()
            f.demarrer_connexion()
            tourner(app, 3)
            for cle in onglets:
                if cle != "vue":
                    f.aller(cle, anime=False)
                page = f.pages[cle]
                tourner(app, 15)
                if cle == "processus":
                    page.choisir(page.tableau.lignes[0]["cle"])
                    tourner(app, 3)
                dem = f.acces                  # le client commun : seul l'onglet affiché demande quelque chose
                po0 = dem.octets if dem else 0
                r = mesurer(app, f, dem, duree)
                r["page_mo_par_heure"] = round(((dem.octets if dem else 0) - po0) / duree * 3600 / 1e6, 2)
                res[f"{theme}_{cle}"] = r
                print(theme, cle, r, flush=True)
            f.arreter_connexion()
            f.close()
            f.deleteLater()
            tourner(app, .3)
    finally:
        banc.arreter()
    if len(sys.argv) <= 2:
        (ICI / "mesure_J3P.json").write_text(json.dumps(res, indent=1, ensure_ascii=False))
    print(json.dumps(res, ensure_ascii=False))


if __name__ == "__main__":
    main()
