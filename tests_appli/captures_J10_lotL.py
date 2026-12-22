"""Captures J10 lot L : dodécaèdre « cristal » dans le fond. Pour Nuit sombre, Lavande claire, Sauge sombre : planche
de la VRAIE Vue d'ensemble (1600 × 900, vignettes ÷ 2) avec 6 instants de la forme (rotation, dérive, respiration ;
0 → 20 s) puis 3 positions du curseur (suivi : glisse + inclinaison, lueur). Plus Paramètres › Apparence & thème
(case « Forme 3D (dodécaèdre) »). Tic du fond arrêté, instants posés à la main (même code que le tic :
Fond._etat_forme / _poser_forme), capture_calme.
Usage : venv/bin/python tests_appli/captures_J10_lotL.py [DOSSIER]   (défaut : working/captures/J10/lotL)"""
import os
import socket
import sys
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ICI = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ICI), str(ICI / "faux_relais"), str(Path(__file__).resolve().parent)]
from PySide6.QtCore import QPoint, QPointF, Qt  # noqa: E402
from PySide6.QtGui import QColor, QCursor, QFont, QImage, QPainter, QPen  # noqa: E402
from PySide6.QtWidgets import QApplication, QScrollArea  # noqa: E402
import faux_relais  # noqa: E402
from app import config, theme  # noqa: E402
from app.fenetre import Fenetre, creer_application  # noqa: E402
from app.widgets import Fond  # noqa: E402
import capture_calme  # noqa: E402,F401


def att(s, c=None):
    fin = time.time() + s
    while time.time() < fin:
        QApplication.processEvents()
        if c is not None and c():
            return True
        time.sleep(0.01)
    return c() if c else True


LARGEUR, HAUTEUR = 1600, 900
INSTANTS = [0, 4, 8, 12, 16, 20]
CURSEURS = [("curseur haut gauche", (260, 170)), ("curseur au centre", (800, 450)), ("curseur bas droite", (1450, 800))]
THEMES = [("nuit", "sombre", "Nuit sombre"), ("lavande", "clair", "Lavande claire"), ("sauge", "sombre", "Sauge sombre")]

SORTIE = Path(sys.argv[1] if len(sys.argv) > 1 else ICI / "captures" / "J10" / "lotL")
SORTIE.mkdir(parents=True, exist_ok=True)
os.environ["MONITORING_DOSSIER"] = str(SORTIE / "_conf")
s = socket.socket()
s.bind(("127.0.0.1", 0))
port = s.getsockname()[1]
s.close()
srv = faux_relais.demarrer(port, "ok")
app = creer_application(["captures"])
QCursor.setPos(QPoint(-500, -500))
f = Fenetre(dict(config.DEFAUTS, relais=f"http://127.0.0.1:{port}", jeton=faux_relais.JETON))
f.resize(LARGEUR, HAUTEUR)
f.show()
f.activateWindow()
att(15, f.a_jour)
att(1.5)
f._t_fond.timeout.disconnect()                 # tic arrêté : instants posés à la main
f._t_fond.stop()


def poser(t, curseur=None):
    f.poser_fond(4.0 + t)                      # fond figé à l'instant (dérive du lot H)
    f.poser_temps_forme(float(t))
    ux = uy = 0.0
    if curseur is not None:                    # ressort arrivé au repos : direction du curseur vue de la forme
        x, y = curseur
        ux = max(-1.0, min(1.0, (x - LARGEUR * .5) / (LARGEUR * .5)))     # lot M : repère = centre de la fenêtre
        uy = max(-1.0, min(1.0, (y - HAUTEUR * .5) / (HAUTEUR * .5)))
        sx = (x / LARGEUR - .5) * 2
        f.poser_fond(4.0 + t, sx * Fond.PARALLAXE, sx * Fond.PARALLAXE * .6)
        f._lueur_aff = (float(x), float(y), 1.0, x / LARGEUR)
        f._zone_lueur = f._zone_de(x, y)
    else:
        f._lueur_aff = f._zone_lueur = None
    f._fux.poser(ux)
    f._fuy.poser(uy)
    f._poser_forme(f._etat_forme(), theme.courant())


def vignette(t, curseur=None):
    poser(t, curseur)
    f.repaint()
    im = f.grab().toImage()
    if curseur is not None:                    # curseur dessiné (la capture hors écran ne le montre pas)
        p = QPainter(im)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        x, y = curseur
        p.setPen(QPen(QColor(255, 255, 255, 230), 2))
        p.setBrush(QColor(0, 0, 0, 120))
        p.drawEllipse(QPointF(x, y), 9, 9)
        p.end()
    return im


def titre(p, x, y, texte, px=22, gras=False, couleur="#dfe6ff"):
    fo = QFont("DejaVu Sans")
    fo.setPixelSize(px)
    fo.setBold(gras)
    p.setFont(fo)
    p.setPen(QColor(couleur))
    p.drawText(QPointF(x, y), texte)


def planche(cle, mode, nom):
    f.conf["palette"], f.conf["theme"] = cle, mode
    f._appliquer_theme(animer=False)
    att(1.2)
    temps = [vignette(t) for t in INSTANTS]
    souris = [vignette(8, pos) for _, pos in CURSEURS]
    temps[0].save(str(SORTIE / f"plein_{cle}_{mode}.png"))
    vw, vh = LARGEUR // 2, HAUTEUR // 2
    entete, leg = 70, 34
    H = entete + 3 * (vh + leg) + 20
    im = QImage(3 * vw, H, QImage.Format.Format_RGB32)
    im.fill(QColor("#050816"))
    p = QPainter(im)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
    titre(p, 20, 44, f"J10 lot L · dodécaèdre « cristal » dans le fond · {nom}", 30, True)
    for i, (img, t) in enumerate(zip(temps, INSTANTS)):
        x, yy = (i % 3) * vw, entete + (i // 3) * (vh + leg)
        p.drawImage(x, yy, img.scaled(vw, vh, Qt.AspectRatioMode.IgnoreAspectRatio,
                                      Qt.TransformationMode.SmoothTransformation))
        titre(p, x + 14, yy + vh + 24, f"t = {t} s (rotation, dérive, respiration)", 18, couleur="#aab6d8")
    yy = entete + 2 * (vh + leg)
    for i, (img, (n, _)) in enumerate(zip(souris, CURSEURS)):
        x = i * vw
        p.drawImage(x, yy, img.scaled(vw, vh, Qt.AspectRatioMode.IgnoreAspectRatio,
                                      Qt.TransformationMode.SmoothTransformation))
        titre(p, x + 14, yy + vh + 24, f"suivi de la souris : {n}", 18, couleur="#ffb3cf")
    p.setPen(QPen(QColor("#050816"), 4))
    for i in (1, 2):
        p.drawLine(i * vw, entete, i * vw, H)
    p.end()
    sortie = SORTIE / f"planche_{cle}_{mode}.png"
    im.save(str(sortie))
    print(sortie, flush=True)


for cle, mode, nom in THEMES:
    planche(cle, mode, nom)

# Paramètres › Apparence & thème : la case « Forme 3D (dodécaèdre) »
for cle, mode in (("nuit", "sombre"), ("nuit", "clair")):
    f.conf["palette"], f.conf["theme"] = cle, mode
    f._appliquer_theme(animer=False)
    f.aller("parametres")
    att(1.5)
    pg = f.pages["parametres"]
    lg = pg.lignes["forme_3d"]
    zone = lg.parentWidget()
    while zone is not None and not isinstance(zone, QScrollArea):
        zone = zone.parentWidget()
    if zone is not None:
        zone.ensureWidgetVisible(lg, 0, 300)
    att(1.0)
    f.grab().save(str(SORTIE / f"parametres_forme_{mode}.png"))
    print(SORTIE / f"parametres_forme_{mode}.png", flush=True)
f.minuteur.stop()
f.close()
srv.shutdown()
sys.stdout.flush()
os._exit(0)
