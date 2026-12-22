"""Captures J10 lot K (v0.9.2) : onglet « Monitoring » (agents en toile), panneau d'un agent ouvert, survol, petite
fenêtre 1000 × 700, Admin sans segment « Agents » ; sombre et clair, contre le faux relais (14 agents factices).
Usage : venv/bin/python tests_appli/captures_J10_lotK.py [DOSSIER]   (défaut : working/captures/J10/lotK)"""
import os
import socket
import sys
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ICI = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ICI), str(ICI / "faux_relais"), str(Path(__file__).resolve().parent)]
from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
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


SORTIE = Path(sys.argv[1] if len(sys.argv) > 1 else ICI / "captures" / "J10" / "lotK")
SORTIE.mkdir(parents=True, exist_ok=True)
os.environ["MONITORING_DOSSIER"] = str(SORTIE / "_conf")
s = socket.socket()
s.bind(("127.0.0.1", 0))
port = s.getsockname()[1]
s.close()
srv = faux_relais.demarrer(port, "ok")
URL = f"http://127.0.0.1:{port}"
app = creer_application(["capt"])


def ouvrir(th, taille=(1280, 860), palette="nuit"):
    f = Fenetre(dict(config.DEFAUTS, relais=URL, jeton=faux_relais.JETON, theme=th, palette=palette))
    f.resize(*taille)
    f.show()
    att(6, f.a_jour)
    f.aller("monitoring")
    p = f.pages["monitoring"]
    att(8, lambda: p.donnees is not None)
    p.seg.choisir(2)
    att(1.2)                                   # transition + apparition
    p.toile.stabiliser()
    att(0.3)
    return f, p


def cliquer(p, ident):
    t = p.toile
    n = t.noeuds[ident]
    QTest.mouseClick(t, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, t.ecran(n.x, n.y).toPoint())
    att(0.9)


for th in ("sombre", "clair"):
    f, p = ouvrir(th)
    f.grab().save(str(SORTIE / f"toile_{th}.png"))
    cliquer(p, "a044ac34")
    f.grab().save(str(SORTIE / f"panneau_{th}.png"))
    p.fermer_panneau()
    att(0.4)                                   # la toile reprend sa largeur et se recadre
    t = p.toile
    n = t.noeuds["a044ac34"]
    QTest.mouseMove(t, t.ecran(n.x, n.y).toPoint())
    att(0.6)
    f.grab().save(str(SORTIE / f"survol_{th}.png"))
    QTest.mouseMove(t, t.rect().bottomRight() - t.rect().center() / 4)
    p.seg.choisir(0)
    p.toile.stabiliser()
    att(0.4)
    f.grab().save(str(SORTIE / f"en_cours_{th}.png"))
    f.aller("admin")
    att(1.0)
    f.grab().save(str(SORTIE / f"admin_sans_agents_{th}.png"))
    f.close()
    att(0.2)

f, p = ouvrir("sombre", (1000, 700))
cliquer(p, "af27961a")
f.grab().save(str(SORTIE / "petite_1000x700_sombre.png"))
f.close()
f, p = ouvrir("clair", (1280, 860), "lavande")
cliquer(p, "a3698b13")
f.grab().save(str(SORTIE / "panneau_lavande_clair.png"))
f.close()
srv.shutdown()
print("captures dans", SORTIE)
