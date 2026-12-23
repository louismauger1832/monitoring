"""Captures du bandeau « Relais injoignable » (icône tailscale_off, 23/12/2026), sombre et clair.

    cd ~/Projet/monitoring/working
    QT_QPA_PLATFORM=offscreen venv/bin/python tests_appli/captures_tailscale_off.py avant|apres

Écrit dans captures/tailscale_off/ : <suffixe>_<theme>_fenetre.png (fenêtre 1280×800, relais muet avec données),
<suffixe>_<theme>_bandeau.png (bandeau seul, agrandi ×2) et <suffixe>_icone_x4.png (icône seule, les deux thèmes).
"""
import os
import sys
import tempfile
import time
from pathlib import Path

ICI = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ICI))
sys.path.insert(0, str(ICI / "faux_relais"))
sys.path.insert(0, str(ICI / "tests_appli"))

os.environ["MONITORING_DOSSIER"] = tempfile.mkdtemp(prefix="monitoring_conf_")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import capture_calme  # noqa: E402,F401  (avant tout grab)
import urllib.request  # noqa: E402

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

import faux_relais  # noqa: E402
from app import config, theme  # noqa: E402
from app.fenetre import Fenetre, creer_application  # noqa: E402

PORT = int(os.environ.get("MONITORING_PORT_FAUX", "8497"))
SORTIE = ICI / "captures" / "tailscale_off"


def attendre(cond, max_s=10.0):
    fin = time.time() + max_s
    while time.time() < fin:
        QApplication.processEvents()
        if cond():
            return True
        time.sleep(0.015)
    QApplication.processEvents()
    return cond()


def variante(nom):
    req = urllib.request.Request(f"http://127.0.0.1:{PORT}/_variante/{nom}", method="POST", data=b"")
    urllib.request.urlopen(req, timeout=3).read()


def main():
    suffixe = sys.argv[1] if len(sys.argv) > 1 else "apres"
    SORTIE.mkdir(parents=True, exist_ok=True)
    creer_application(["captures"])
    serveur = faux_relais.demarrer(PORT, "ok")
    try:
        for th in ("sombre", "clair"):
            variante("ok")
            c = dict(config.DEFAUTS, relais=f"http://127.0.0.1:{PORT}", jeton="jeton-de-test", theme=th)
            config.ecrire(c)
            f = Fenetre(c)
            f.resize(1280, 800)
            f.show()
            assert attendre(f.a_jour, 15), "pas de données du faux relais"
            attendre(lambda: False, 1.0)
            variante("muet")
            f.sonder()
            assert attendre(lambda: f.erreur is not None and f.bandeau.isVisible(), 15), "bandeau absent"
            attendre(lambda: False, 1.2)
            f.grab().save(str(SORTIE / f"{suffixe}_{th}_fenetre.png"))
            pm = f.bandeau.grab()
            pm.scaled(pm.width() * 2, pm.height() * 2, Qt.AspectRatioMode.KeepAspectRatio,
                      Qt.TransformationMode.SmoothTransformation).save(str(SORTIE / f"{suffixe}_{th}_bandeau.png"))
            ic = f.bandeau.ic.grab()
            ic.scaled(ic.width() * 4, ic.height() * 4, Qt.AspectRatioMode.KeepAspectRatio,
                      Qt.TransformationMode.SmoothTransformation).save(str(SORTIE / f"{suffixe}_{th}_icone_x4.png"))
            print("  ", suffixe, th, "ok")
            f.close()
            f.deleteLater()
            attendre(lambda: False, 0.3)
    finally:
        variante("ok")
        serveur.shutdown()


if __name__ == "__main__":
    main()
