"""Captures J10 lot F (v0.9) : bloc « Supervision des gardiens » (Admin › Actions) en modes relance / suspendu /
relais ancien, case « Relances automatiques des gardiens » (Paramètres › Alertes), Historique avec qui = Relais ;
sombre et clair, contre le faux relais (rien d'exécuté).
Usage : venv/bin/python tests_appli/captures_J10_lotF.py [DOSSIER]   (défaut : working/captures/J10/lotF)"""
import os
import socket
import sys
import time
import urllib.request
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ICI = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ICI), str(ICI / "faux_relais"), str(Path(__file__).resolve().parent)]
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


SORTIE = Path(sys.argv[1] if len(sys.argv) > 1 else ICI / "captures" / "J10" / "lotF")
SORTIE.mkdir(parents=True, exist_ok=True)
os.environ["MONITORING_DOSSIER"] = str(SORTIE / "_conf")
s = socket.socket()
s.bind(("127.0.0.1", 0))
port = s.getsockname()[1]
s.close()
srv = faux_relais.demarrer(port, "ok")
URL = f"http://127.0.0.1:{port}"


def mode(m):
    urllib.request.urlopen(urllib.request.Request(URL + f"/_supervision/{m}", data=b"", method="POST"), timeout=5)


app = creer_application(["capt"])
for th in ("sombre", "clair"):
    mode("relance")
    f = Fenetre(dict(config.DEFAUTS, relais=URL, jeton=faux_relais.JETON, theme=th))
    f.resize(1280, 900)
    f.show()
    att(6, f.a_jour)
    f.aller("admin")
    p = f.pages["admin"]
    p.segments.choisir(3)
    b = p.c_rapides.supervision
    att(8, lambda: b.donnees is not None)
    att(1.0)
    p.verticalScrollBar().setValue(b.mapTo(p.widget(), b.rect().topLeft()).y() - 120)
    att(1.0)
    f.grab().save(str(SORTIE / f"{th}_admin_supervision_relance.png"))
    p.c_rapides.grab().save(str(SORTIE / f"{th}_carte_supervision_relance.png"))
    mode("suspendu")
    b.suivi.lire()
    att(6, lambda: b.lignes["famille-gardien"].pastille.ton == "panne")
    att(1.0)
    p.c_rapides.grab().save(str(SORTIE / f"{th}_carte_supervision_suspendu.png"))
    mode("ancien")
    b.suivi.lire()
    att(6, lambda: b.l_etat.text() == "relais pas encore à jour")
    att(1.0)
    p.c_rapides.grab().save(str(SORTIE / f"{th}_carte_supervision_ancien.png"))
    f.resize(1000, 700)
    mode("relance")
    b.suivi.lire()
    att(2.0)
    p.verticalScrollBar().setValue(b.mapTo(p.widget(), b.rect().topLeft()).y() - 60)
    att(1.0)
    f.grab().save(str(SORTIE / f"{th}_admin_supervision_1000x700.png"))
    f.resize(1280, 900)
    f.aller("parametres")
    pp = f.pages["parametres"]
    att(1.5)
    l = pp.lignes["alerte_supervision"]
    pp.verticalScrollBar().setValue(l.mapTo(pp.widget(), l.rect().topLeft()).y() - 400)
    att(1.0)
    f.grab().save(str(SORTIE / f"{th}_parametres_alertes.png"))
    f.close()
mode("normal")
print("captures dans", SORTIE)
