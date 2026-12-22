"""Captures J10 lot G (v0.9) : fond animé. Pour chaque (palette, mode) : planche de la Vue d'ensemble en Full HD à
4 instants du cycle de dérive (0, 1/4, 1/2, 3/4 de Fond.CYCLE) × 3 positions du curseur (haut gauche, hors fenêtre,
bas droite : parallaxe au repos du ressort), plus une colonne « écart ×6 » (différence amplifiée entre l'instant 0
et l'instant 1/2, curseur hors fenêtre) qui montre où le fond bouge. Fond seul aussi (sans les pages), même grille.
Contre le faux relais ; animations du fond arrêtées et posées à la main (Fond.poser_fond), capture_calme.
Usage : venv/bin/python tests_appli/captures_J10_lotG.py [DOSSIER]   (défaut : working/captures/J10/lotG)"""
import os
import socket
import sys
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ICI = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ICI), str(ICI / "faux_relais"), str(Path(__file__).resolve().parent)]
from PySide6.QtCore import QPoint, QRect, Qt  # noqa: E402
from PySide6.QtGui import QColor, QCursor, QFont, QImage, QPainter, QPixmap  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402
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


SORTIE = Path(sys.argv[1] if len(sys.argv) > 1 else ICI / "captures" / "J10" / "lotG")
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
f.resize(1920, 1080)
f.show()
f.activateWindow()
att(15, f.a_jour)
att(1.5)
f._t_fond.timeout.disconnect()                 # le fond ne bouge plus tout seul : instants posés à la main
f._t_fond.stop()

INSTANTS = [0.0, .25, .5, .75]
CURSEURS = [("curseur haut gauche", -1, -1), ("curseur hors fenêtre", 0, 0), ("curseur bas droite", 1, 1)]
VIGNETTE = (480, 270)


def ecart(a, b):
    """Différence |a - b| ×6 (gris sur noir) : où le fond a bougé."""
    a = a.convertToFormat(QImage.Format.Format_RGB32)
    b = b.convertToFormat(QImage.Format.Format_RGB32)
    d = QImage(a.size(), QImage.Format.Format_RGB32)
    for y in range(0, a.height()):
        for x in range(0, a.width()):
            ca, cb = a.pixelColor(x, y), b.pixelColor(x, y)
            v = min(255, 6 * max(abs(ca.red() - cb.red()), abs(ca.green() - cb.green()), abs(ca.blue() - cb.blue())))
            d.setPixelColor(x, y, QColor(v, v, v))
    return d


def planche(nom, titre, grilles, diff):
    lw, lh = VIGNETTE
    marge, haut_titre, gauche = 10, 54, 150
    W = gauche + 5 * (lw + marge)
    H = haut_titre + 30 + 3 * (lh + marge)
    pm = QPixmap(W, H)
    pm.fill(QColor("#202020"))
    p = QPainter(pm)
    p.setPen(QColor("white"))
    p.setFont(QFont("DejaVu Sans", 14, QFont.Weight.Bold))
    p.drawText(10, 30, titre)
    p.setFont(QFont("DejaVu Sans", 10))
    for j, k in enumerate(INSTANTS):
        p.drawText(gauche + j * (lw + marge), haut_titre + 18, f"t = {k * Fond.CYCLE:.1f} s ({int(k * 100)} % du cycle)")
    p.drawText(gauche + 4 * (lw + marge), haut_titre + 18, "écart ×6 : t = 0 / t = 1/2 cycle")
    for i, (lib, _, _) in enumerate(CURSEURS):
        y = haut_titre + 30 + i * (lh + marge)
        p.drawText(QRect(4, y, gauche - 8, lh), Qt.AlignmentFlag.AlignVCenter | Qt.TextFlag.TextWordWrap, lib)
        for j in range(len(INSTANTS)):
            p.drawImage(QRect(gauche + j * (lw + marge), y, lw, lh), grilles[i][j])
    p.drawImage(QRect(gauche + 4 * (lw + marge), haut_titre + 30 + (lh + marge), lw, lh), diff)
    p.end()
    pm.save(str(SORTIE / nom))
    print("écrit", SORTIE / nom, flush=True)


for palette in (() if os.environ.get("SEULEMENT_PARAMETRES") else ("nuit", "lavande")):
    for mode in ("sombre", "clair"):
        f.conf["palette"], f.conf["theme"] = palette, mode
        f._appliquer_theme(animer=False)
        f.aller("ensemble")
        att(1.5)
        pour = {"page": [], "fond": []}
        for (_, sx, sy) in CURSEURS:
            ligne_p, ligne_f = [], []
            for k in INSTANTS:
                f.poser_fond(k * Fond.CYCLE, sx * Fond.PARALLAXE, sy * Fond.PARALLAXE)
                f.repaint()
                ligne_p.append(f.grab().toImage().scaled(*VIGNETTE, Qt.AspectRatioMode.IgnoreAspectRatio,
                                                         Qt.TransformationMode.SmoothTransformation))
                ligne_f.append(f._cache.toImage().scaled(*VIGNETTE, Qt.AspectRatioMode.IgnoreAspectRatio,
                                                         Qt.TransformationMode.SmoothTransformation))
            pour["page"].append(ligne_p)
            pour["fond"].append(ligne_f)
        f.poser_fond(0.0, 0, 0)
        f.repaint()
        a = f._cache.toImage()
        f.poser_fond(.5 * Fond.CYCLE, 0, 0)
        f.repaint()
        b = f._cache.toImage()
        d = ecart(a.scaled(*VIGNETTE), b.scaled(*VIGNETTE))
        nomp = theme.nom_palette(palette)
        planche(f"planche_{palette}_{mode}.png", f"Fond animé · {nomp} · {mode} · Vue d'ensemble 1920×1080", pour["page"], d)
        planche(f"fond_seul_{palette}_{mode}.png", f"Fond seul · {nomp} · {mode}", pour["fond"], d)
        # une capture pleine taille (instant 1/4, curseur bas droite) pour juger le rendu de près
        f.poser_fond(.25 * Fond.CYCLE, Fond.PARALLAXE, Fond.PARALLAXE)
        f.repaint()
        f.grab().save(str(SORTIE / f"plein_{palette}_{mode}.png"))
f.poser_fond(0.0, 0, 0)
# Paramètres › Apparence & thème : les deux nouvelles cases, sombre et clair
from PySide6.QtWidgets import QScrollArea  # noqa: E402
for mode in ("sombre", "clair"):
    f.conf["palette"], f.conf["theme"] = "nuit", mode
    f._appliquer_theme(animer=False)
    f.aller("parametres")
    att(1.5)
    pg = f.pages["parametres"]
    w = pg
    while w is not None:                       # la page (ou un parent) peut être elle-même la zone qui défile
        if isinstance(w, QScrollArea):
            w.ensureWidgetVisible(pg.lignes["fond_souris"], 50, 260)
        w = w.parentWidget()
    for sa in pg.findChildren(QScrollArea):
        sa.ensureWidgetVisible(pg.lignes["fond_souris"], 50, 260)
    att(0.8)
    f.grab().save(str(SORTIE / f"parametres_fond_{mode}.png"))
    print("écrit parametres", mode, flush=True)
srv.shutdown()
sys.stdout.flush()
os._exit(0)
