"""Captures J9 lot B (v0.8) : page Serveur avec les cartes « Gourmands du moment » et « Réseau du serveur » (période
6 h puis 24 h, survol de la courbe), en sombre et en clair, contre le faux relais.
Usage : venv/bin/python tests_appli/captures_J9_lotB.py [DOSSIER]"""
import os
import socket
import sys
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ICI = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ICI), str(ICI / "faux_relais"), str(Path(__file__).resolve().parent)]
from PySide6.QtCore import QPointF  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402
import faux_relais  # noqa: E402
from app import config  # noqa: E402
from app.fenetre import Fenetre, creer_application  # noqa: E402
import capture_calme  # noqa: E402,F401


def att(s, c=None):
    fin = time.time() + s
    while time.time() < fin:
        QApplication.processEvents()
        if c is not None and c():
            return True
        time.sleep(0.01)
    return c() if c else True


SORTIE = Path(sys.argv[1] if len(sys.argv) > 1 else ICI / "captures" / "J9" / "lotB")
SORTIE.mkdir(parents=True, exist_ok=True)
os.environ["MONITORING_DOSSIER"] = str(SORTIE / "_conf")
s = socket.socket()
s.bind(("127.0.0.1", 0))
port = s.getsockname()[1]
s.close()
srv = faux_relais.demarrer(port, "ok", duree=0.9)
app = creer_application(["capt"])
for th in ("sombre", "clair"):
    f = Fenetre(dict(config.DEFAUTS, relais=f"http://127.0.0.1:{port}", jeton=faux_relais.JETON, theme=th))
    f.resize(1280, 900)
    f.show()
    att(6, f.a_jour)
    f.aller("serveur")
    p = f.pages["serveur"]
    att(6, lambda: p.c_gourmands.donnees is not None and p.c_reseau.donnees is not None)
    att(1.5)
    p.ensureWidgetVisible(p.c_reseau, 0, 0)
    p.verticalScrollBar().setValue(p.c_gourmands.y() - 10)
    att(1.2)
    f.grab().save(str(SORTIE / f"{th}_serveur_ressources.png"))
    p.c_gourmands.grab().save(str(SORTIE / f"{th}_carte_gourmands.png"))
    # survol de la courbe (bulle), puis 24 h
    c = p.c_reseau.courbe
    c._souris = QPointF(c.width() * 0.62, c.height() / 2)
    c.update()
    att(0.5)
    p.c_reseau.grab().save(str(SORTIE / f"{th}_carte_reseau_6h_survol.png"))
    c._souris = None
    p.c_reseau.segments.choisir(2)
    att(4, lambda: p.c_reseau.donnees is not None and p.c_reseau.donnees["h"] == 24)
    att(1.0)
    p.c_reseau.grab().save(str(SORTIE / f"{th}_carte_reseau_24h.png"))
    # page cachée : plus aucune lecture
    f.aller("ensemble")
    att(1.0)
    print(th, "suivi actif après départ de la page :", p.suivi_ressources.actif())
    f.close()
    f.deleteLater()
    att(0.5)
srv.shutdown()
print("captures dans", SORTIE)
