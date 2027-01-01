"""Coût de l'appli au repos sur l'onglet Sites (J4 lot A1) : CPU du processus (tous fils compris, time.process_time)
et octets reçus (flux + demandes de la page) sur N s, après une mise en route, contre le banc J4 (banc_j4.py).
Fenêtre 1366×768, hors écran (sans composition de l'écran : ordre de grandeur, comme mesure_J3P.py). Référence : la
Vue d'ensemble mesurée de la même façon dans la même fenêtre.

    QT_QPA_PLATFORM=offscreen venv/bin/python tests_appli3/mesure_J4A1.py [secondes=60]
Sortie : tests_appli3/mesure_J4A1.json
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
from banc_j4 import BancJ4  # noqa: E402


def tourner(app, s):
    fin = time.monotonic() + s
    while time.monotonic() < fin:
        app.processEvents()
        time.sleep(0.005)


def mesurer(f, duree):
    o0 = f.acces.octets + f.connexion.octets_recus
    c0, t0 = time.process_time(), time.monotonic()
    boucle = QEventLoop()                 # la vraie boucle Qt (comme app.exec), arrêtée par un minuteur
    QTimer.singleShot(int(duree * 1000), boucle.quit)
    boucle.exec()
    c1, t1 = time.process_time(), time.monotonic()
    o1 = f.acces.octets + f.connexion.octets_recus
    return {"cpu_pct_un_coeur": round(100 * (c1 - c0) / (t1 - t0), 2),
            "mo_par_heure": round((o1 - o0) / (t1 - t0) * 3600 / 1e6, 2)}


def main():
    duree = int(sys.argv[1]) if len(sys.argv) > 1 else 60
    app = QApplication.instance() or QApplication([])
    banc = BancJ4(Path(tempfile.mkdtemp(prefix="bj4mes_")), duree_s=10 * duree + 300)
    res = {"duree_s": duree, "fenetre": "1366x768"}
    try:
        banc.tout_lancer()
        for theme in ("pale", "vif"):
            theme_ui.appliquer(app, theme)
            f = Fenetre({"relais": banc.url, "jeton": banc.jeton, "theme": theme})
            f.resize(1366, 768)
            f.show()
            f.demarrer_connexion()
            fin = time.monotonic() + 20
            while time.monotonic() < fin and not f.a_jour():
                app.processEvents()
                time.sleep(0.02)
            ps = f.pages["sites"]
            for nom, aller in (("vue", lambda: f.aller("vue", anime=False)),
                               ("sites", lambda: (f.aller("sites", anime=False), ps.sous.choisir("etat"))),
                               ("sites_logs", lambda: (f.aller("sites", anime=False), ps.sous.choisir("logs")))):
                aller()
                tourner(app, 5)
                n0 = ps.nb_majs_etat
                r = mesurer(f, duree)
                r["majs_etat"] = ps.nb_majs_etat - n0
                res[f"{theme}_{nom}"] = r
                print(theme, nom, r, flush=True)
            ps.sous.choisir("etat")
            f.close()
            tourner(app, .5)
    finally:
        banc.arreter()
    (ICI / "mesure_J4A1.json").write_text(json.dumps(res, indent=1, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    main()
