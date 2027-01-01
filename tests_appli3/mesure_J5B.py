"""Coût de l'appli au repos sur les onglets Bloc-notes et Réglages (J5 lot B), comparé à la Vue d'ensemble : CPU du
processus (tous fils, time.process_time) et octets reçus sur N s, dans la vraie boucle Qt, fenêtre 1366×768 hors
écran (ordre de grandeur, comme mesure_J3P.py). Flux : banc (relais d'essai 127.0.0.1:8515) ; notes : faux relais
des notes 127.0.0.1:8516 (notes fictives de captures_J5B.py). Jeton de TEST. Tout est arrêté à la fin.

    QT_QPA_PLATFORM=offscreen venv/bin/python tests_appli3/mesure_J5B.py [secondes=60]
Sortie : tests_appli3/mesure_J5B.json
"""
import json
import os
import sys
import tempfile
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["MONITORING_DOSSIER"] = tempfile.mkdtemp(prefix="monitoring3_mes5b_")
sys.dont_write_bytecode = True
ICI = Path(__file__).resolve().parent
sys.path[:0] = [str(ICI.parent), str(ICI), str(ICI.parent / "faux_relais")]

from PySide6.QtCore import QEventLoop, QTimer  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from app3 import page_blocnotes as B  # noqa: E402
from app3.fenetre import Fenetre  # noqa: E402
from app3.requetes import Acces  # noqa: E402
from app3.ui import theme as theme_ui  # noqa: E402
from banc import Banc  # noqa: E402
from captures_J5B import JETON, preparer_notes, tourner  # noqa: E402


def mesurer(f, acces_notes, duree):
    o0 = f.connexion.octets_recus + acces_notes.octets + f.acces.octets
    c0, t0 = time.process_time(), time.monotonic()
    boucle = QEventLoop()
    QTimer.singleShot(int(duree * 1000), boucle.quit)
    boucle.exec()
    dt = time.monotonic() - t0
    octets = f.connexion.octets_recus + acces_notes.octets + f.acces.octets - o0
    return {"cpu_pct_un_coeur": round(100 * (time.process_time() - c0) / dt, 2),
            "ko_par_heure": round(octets / 1024 * 3600 / dt, 1), "duree_s": round(dt, 1)}


def main():
    duree = float(sys.argv[1]) if len(sys.argv) > 1 else 60.0
    dossier = Path(tempfile.mkdtemp(prefix="mes5b_"))
    banc = Banc(dossier / "banc", port=8515, duree_vivant=int(duree * 4 + 300))
    notes = None
    res = {}
    try:
        banc.lancer_vivant()
        banc.lancer_relais()
        notes = preparer_notes(dossier)
        app = QApplication.instance() or QApplication([])
        theme_ui.appliquer(app, "pale")
        f = Fenetre({"relais": banc.url, "jeton": banc.jeton, "theme": "pale"})
        pn = f.pages["notes"]
        pn.acces = Acces(lambda: ("http://127.0.0.1:8516", JETON), pn)
        pn.carnet = B.Carnet(dossier / "carnet.json")
        f.resize(1366, 768)
        f.show()
        f.demarrer_connexion()
        fin = time.monotonic() + 20
        while time.monotonic() < fin and not f.a_jour():
            tourner(app, .1)
        for onglet in ("vue", "notes", "reglages"):
            f.aller(onglet, anime=False)
            tourner(app, 3)
            if onglet == "notes":
                pn.choisir_note("n3-fictive0000")
                tourner(app, 1)
            res[onglet] = mesurer(f, pn.acces, duree)
            print(onglet, res[onglet], flush=True)
        f.arreter_connexion()
        f.acces.arreter()
        pn.acces.arreter()
        f.close()
    finally:
        if notes is not None:
            notes.shutdown()
            notes.server_close()
        banc.arreter()
    (ICI / "mesure_J5B.json").write_text(json.dumps(res, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
