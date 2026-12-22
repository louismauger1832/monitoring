"""Captures J8 lot 1 (v0.7) : page Historique (tout + filtre Claude), carte Test de vitesse (page Tailscale, après un
test), carte Sauvegardes (page Serveur, normale puis « site familial trop vieille »), en sombre et en clair, contre le
faux relais. Usage : venv/bin/python tests_appli/captures_J8_lot1.py [DOSSIER]"""
import os
import socket
import sys
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ICI = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ICI), str(ICI / "faux_relais")]
from PySide6.QtWidgets import QApplication  # noqa: E402
import faux_relais  # noqa: E402
from app import config  # noqa: E402
from app.fenetre import Fenetre, creer_application  # noqa: E402
import capture_calme  # noqa: E402,F401  J8 correcteur : grab() après la fin des fondus de texte


def att(s, c=None):
    fin = time.time() + s
    while time.time() < fin:
        QApplication.processEvents()
        if c is not None and c():
            return True
        time.sleep(0.01)
    return c() if c else True


SORTIE = Path(sys.argv[1] if len(sys.argv) > 1 else ICI / "captures" / "J8" / "lot1")
SORTIE.mkdir(parents=True, exist_ok=True)
os.environ["MONITORING_DOSSIER"] = str(SORTIE / "_conf")
s = socket.socket()
s.bind(("127.0.0.1", 0))
port = s.getsockname()[1]
s.close()
srv = faux_relais.demarrer(port, "ok", duree=0.9)
app = creer_application(["capt"])
for th in ("sombre", "clair"):
    faux_relais.SAUVEGARDE_FAMILLE_VIEILLE = False
    f = Fenetre(dict(config.DEFAUTS, relais=f"http://127.0.0.1:{port}", jeton=faux_relais.JETON, theme=th))
    f.resize(1280, 800)
    f.show()
    att(6, f.a_jour)
    f.aller("historique")
    p = f.pages["historique"]
    att(5, lambda: p.donnees is not None)
    att(1.5)
    f.grab().save(str(SORTIE / f"{th}_historique.png"))
    p.seg_qui.choisir(2)
    att(1.2)
    f.grab().save(str(SORTIE / f"{th}_historique_claude.png"))
    p.seg_qui.choisir(0)
    # vitesse
    f.aller("tailscale")
    att(1.0)
    cv = f.pages["tailscale"].vitesse
    for _ in range(3):
        cv.bouton.click()
        att(15, lambda: not cv.en_cours)
    pt = f.pages["tailscale"]
    pt.ensureWidgetVisible(cv, 0, 30)
    att(1.2)
    f.grab().save(str(SORTIE / f"{th}_tailscale_vitesse.png"))
    cv.grab().save(str(SORTIE / f"{th}_carte_vitesse.png"))
    # sauvegardes
    f.suivi_sauvegardes.lire()
    ps = f.pages["serveur"]
    att(5, lambda: ps.c_sauv2.donnees is not None)
    f.aller("serveur")
    att(1.0)
    ps.ensureWidgetVisible(ps.c_sauv2, 0, 30)
    att(1.2)
    f.grab().save(str(SORTIE / f"{th}_serveur_sauvegardes.png"))
    faux_relais.SAUVEGARDE_FAMILLE_VIEILLE = True
    f.suivi_sauvegardes.lire()
    att(4, lambda: ps.c_sauv2.donnees["elements"][1]["etat"] == "vieille")
    att(1.0)
    ps.c_sauv2.grab().save(str(SORTIE / f"{th}_carte_sauvegardes_vieille.png"))
    f.minuteur.stop()
    f.zone_notif.quitter_vraiment = True
    f.close()
faux_relais.SAUVEGARDE_FAMILLE_VIEILLE = False
print("captures dans", SORTIE)
