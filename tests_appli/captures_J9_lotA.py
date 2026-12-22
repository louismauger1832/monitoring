"""Captures J9 lot A (v0.8) : page Système (normale, alertes, relevé root non installé), section Alertes des Paramètres,
fenêtre 1000×700 (13 onglets), en sombre et en clair, contre le faux relais.
Usage : venv/bin/python tests_appli/captures_J9_lotA.py [DOSSIER]"""
import os
import socket
import sys
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ICI = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ICI), str(ICI / "faux_relais"), str(ICI / "tests_appli")]
from PySide6.QtWidgets import QApplication  # noqa: E402
import faux_relais  # noqa: E402
import faux_systeme_v08 as FS  # noqa: E402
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


SORTIE = Path(sys.argv[1] if len(sys.argv) > 1 else ICI / "captures" / "J9" / "lotA")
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
    f.resize(1280, 860)
    f.show()
    att(8, f.a_jour)
    f.aller("systeme")
    p = f.pages["systeme"]
    for mode in ("ok", "alerte", "non_installe"):
        FS.changer_mode(mode)
        att(10, lambda: not p.suivi.en_cours)
        p.actualiser()
        att(10, lambda: p.b_actualiser.isEnabled() and not p.suivi.en_cours)
        att(1.6)
        f.grab().save(str(SORTIE / f"{th}_systeme_{mode}.png"))
        p.contenu.grab().save(str(SORTIE / f"{th}_systeme_{mode}_page_entiere.png"))
    FS.changer_mode("ok")
    f.aller("parametres")
    att(1.5)
    pp = f.pages["parametres"]
    ligne = pp.lignes["alerte_ssh"]
    pp.ensureWidgetVisible(ligne, 0, 220)
    att(1.2)
    f.grab().save(str(SORTIE / f"{th}_parametres_alertes.png"))
    f.aller("systeme")
    att(1.5)                     # pilule de la barre arrivée (choisir(animer=False) n'arrête pas son animation)
    f.resize(1000, 700)
    att(2.0)
    f.grab().save(str(SORTIE / f"{th}_systeme_1000x700.png"))
    f.zone_notif.quitter_vraiment = True
    f.close()
    att(0.5)
srv.shutdown()
print("captures :", SORTIE)
