"""Captures J10 lot D (v0.9) : page Sites avec, dans chaque carte, la mini-courbe 24 h / 7 j du temps de réponse et la
ligne du certificat HTTPS (mode « alerte » du faux relais : orange < 14 j, rouge < 3 j / refusé ; puis mode « ok »),
survol d'une courbe, Paramètres › Alertes, en sombre et en clair, contre le faux relais.
Usage : venv/bin/python tests_appli/captures_J10_lotD.py [DOSSIER]"""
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
import faux_latence  # noqa: E402
import faux_relais  # noqa: E402
from app import config, latence  # noqa: E402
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


SORTIE = Path(sys.argv[1] if len(sys.argv) > 1 else ICI / "captures" / "J10" / "lotD")
SORTIE.mkdir(parents=True, exist_ok=True)
os.environ["MONITORING_DOSSIER"] = str(SORTIE / "_conf")
latence.PREMIERS_CERTIFICATS_MS = 50
s = socket.socket()
s.bind(("127.0.0.1", 0))
port = s.getsockname()[1]
s.close()
srv = faux_relais.demarrer(port, "ok", duree=0.9)
app = creer_application(["capt"])
for th in ("sombre", "clair"):
    for mode in ("alerte", "ok"):
        faux_latence.changer_mode(mode)
        f = Fenetre(dict(config.DEFAUTS, relais=f"http://127.0.0.1:{port}", jeton=faux_relais.JETON, theme=th))
        f.resize(1280, 900)
        f.show()
        att(6, f.a_jour)
        f.aller("sites")
        p = f.pages["sites"]
        att(6, lambda: p.latence is not None and p.certificats is not None)
        att(1.6)
        f.grab().save(str(SORTIE / f"{th}_sites_{mode}.png"))
        if mode == "ok":
            f.zone_notif.quitter_vraiment = True
            f.close()
            att(0.5)
            continue
        p.contenu.grab().save(str(SORTIE / f"{th}_sites_{mode}_page_entiere.png"))
        c = p.cartes_sites["orbit"]
        mc = c.latence.courbe
        mc._souris = QPointF(mc.width() * 0.87, mc.height() / 2)    # vers la coupure d'il y a ~3 h
        mc.update()
        att(0.4)
        c.grab().save(str(SORTIE / f"{th}_carte_orbit_survol.png"))
        mc._souris = None
        c.latence.segments.choisir(1)                                # 7 j : toutes les cartes suivent
        att(5, lambda: p.latence is not None and p.latence["h"] == 168)
        att(1.2)
        p.contenu.grab().save(str(SORTIE / f"{th}_sites_7j_page_entiere.png"))
        f.aller("parametres")
        att(1.5)
        pp = f.pages["parametres"]
        pp.ensureWidgetVisible(pp.lignes["alerte_certificat"], 0, 160)
        att(1.2)
        f.grab().save(str(SORTIE / f"{th}_parametres_alertes.png"))
        f.aller("sites")
        att(1.0)
        f.resize(1000, 700)
        att(2.0)
        f.grab().save(str(SORTIE / f"{th}_sites_1000x700.png"))
        print(th, "alertes certificats vues :", f.zone_notif.alertes.certs)
        f.zone_notif.quitter_vraiment = True
        f.close()
        f.deleteLater()
        att(0.5)
faux_latence.changer_mode("ok")
srv.shutdown()
print("captures dans", SORTIE)
