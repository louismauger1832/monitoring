"""Captures lot O (v0.9.7) : bouton « Mettre à jour (x · à construire) » de l'en-tête, puis « Construction en
cours… », et la ligne « Mise à jour » des Paramètres ; en sombre et en clair, contre le faux relais. Usage :
venv/bin/python tests_appli/captures_lotO.py [DOSSIER]"""
import os
import socket
import sys
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ICI = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ICI), str(ICI / "faux_relais"), str(ICI / "tests_appli")]
SORTIE = Path(sys.argv[1] if len(sys.argv) > 1 else ICI / "captures" / "J10" / "lotO")
SORTIE.mkdir(parents=True, exist_ok=True)
os.environ["MONITORING_DOSSIER"] = str(SORTIE / "_conf")
from PySide6.QtCore import QRect  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402
import faux_relais  # noqa: E402
from app import config  # noqa: E402
from app.fenetre import Fenetre, creer_application  # noqa: E402
import capture_calme  # noqa: E402,F401  grab() après la fin des fondus de texte


def att(s, c=None):
    fin = time.time() + s
    while time.time() < fin:
        QApplication.processEvents()
        if c is not None and c():
            return True
        time.sleep(0.01)
    return c() if c else True


s = socket.socket()
s.bind(("127.0.0.1", 0))
port = s.getsockname()[1]
s.close()
srv = faux_relais.demarrer(port, "ok", duree=0.9)
app = creer_application(["capt"])
for th in ("sombre", "clair"):
    f = Fenetre(dict(config.DEFAUTS, relais=f"http://127.0.0.1:{port}", jeton=faux_relais.JETON, theme=th))
    f.resize(1280, 800)
    f.show()
    att(6, f.a_jour)
    f.zone_notif.quitter = lambda: None
    f.maj_auto.version, f.maj_auto.a_construire = "0.9.8 (J10)", True
    f._version_disponible("0.9.8 (J10)")
    att(1.0)
    f.grab().save(str(SORTIE / f"{th}_fenetre_a_construire.png"))
    f.grab(QRect(0, 0, 1280, 110)).save(str(SORTIE / f"{th}_entete_a_construire.png"))
    f.maj_auto.installer = lambda: True
    f._mettre_a_jour()
    att(1.0, lambda: f.b_maj.text() == "Construction en cours…")
    att(0.5)
    f.grab(QRect(0, 0, 1280, 110)).save(str(SORTIE / f"{th}_entete_construction.png"))
    f.aller("parametres")
    att(1.5)
    p = f.pages["parametres"]
    ligne = p.lignes["maj_auto"]
    p.ensureWidgetVisible(ligne) if hasattr(p, "ensureWidgetVisible") else None
    ligne.grab().save(str(SORTIE / f"{th}_parametres_ligne_maj.png"))
    f.hide()
    f.deleteLater()
    att(0.3)
srv.shutdown()
print("captures :", SORTIE)
