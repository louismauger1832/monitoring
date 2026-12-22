"""Captures J10 lot H (v0.9.1) : fond animé bien visible + lueur. Pour chaque (palette, mode), Vue d'ensemble en
Full HD : 8 instants espacés de 2 s (0 → 14 s), puis 3 positions du curseur (lueur + parallaxe) ; et une planche
« écart ×1 » (différence NON amplifiée entre t = 0 et t = 4 / 8 / 12 s, fond seul et fenêtre) qui montre l'ampleur
du mouvement. Plus Paramètres › Apparence & thème (réglage « Intensité du mouvement »), sombre et clair.
Contre le faux relais ; tic du fond arrêté, instants posés à la main (Fond.poser_fond), capture_calme.
Usage : venv/bin/python tests_appli/captures_J10_lotH.py [DOSSIER]   (défaut : working/captures/J10/lotH)"""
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


SORTIE = Path(sys.argv[1] if len(sys.argv) > 1 else ICI / "captures" / "J10" / "lotH")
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

INSTANTS = [2.0 * i for i in range(8)]
CURSEURS = [("curseur haut gauche", (330, 220), -1), ("curseur au centre", (960, 540), 0),
            ("curseur bas droite", (1600, 880), 1)]
VIGNETTE = (480, 270)


def poser_lueur(pos):
    if pos is None:
        f._lueur_aff = f._zone_lueur = None
    else:
        x, y = pos
        f._lueur_aff = (float(x), float(y), 1.0, x / f.width())
        f._zone_lueur = f._zone_de(x, y)


def image(tau, sx=0, pos=None, fond_seul=False):
    f.poser_fond(tau, sx * Fond.PARALLAXE, sx * Fond.PARALLAXE * .6)
    poser_lueur(pos)
    f.repaint()
    im = f._cache.toImage() if fond_seul else f.grab().toImage()
    return im.scaled(*VIGNETTE, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)


def ecart(a, b):
    """|a - b| ×1 (non amplifié), en gris sur noir, et l'écart moyen (niveaux)."""
    a = a.convertToFormat(QImage.Format.Format_RGB32)
    b = b.convertToFormat(QImage.Format.Format_RGB32)
    d = QImage(a.size(), QImage.Format.Format_RGB32)
    tot = 0
    for y in range(a.height()):
        for x in range(a.width()):
            ca, cb = a.pixelColor(x, y), b.pixelColor(x, y)
            v = max(abs(ca.red() - cb.red()), abs(ca.green() - cb.green()), abs(ca.blue() - cb.blue()))
            tot += v
            d.setPixelColor(x, y, QColor(v, v, v))
    return d, tot / (a.width() * a.height())


def dessiner_planche(nom, titre, cases, colonnes):
    """cases : [(légende, QImage)] posées en grille de `colonnes`."""
    lw, lh = VIGNETTE
    marge, haut = 12, 50
    lignes = (len(cases) + colonnes - 1) // colonnes
    pm = QPixmap(colonnes * (lw + marge) + marge, haut + lignes * (lh + 30 + marge))
    pm.fill(QColor("#202020"))
    p = QPainter(pm)
    p.setPen(QColor("white"))
    p.setFont(QFont("DejaVu Sans", 14, QFont.Weight.Bold))
    p.drawText(12, 32, titre)
    p.setFont(QFont("DejaVu Sans", 10))
    for k, (leg, im) in enumerate(cases):
        x = marge + (k % colonnes) * (lw + marge)
        y = haut + (k // colonnes) * (lh + 30 + marge)
        p.drawText(x, y + 18, leg)
        p.drawImage(QRect(x, y + 26, lw, lh), im)
    p.end()
    pm.save(str(SORTIE / nom))
    print("écrit", SORTIE / nom, flush=True)


for palette in ("nuit", "lavande"):
    for mode in ("sombre", "clair"):
        f.conf["palette"], f.conf["theme"] = palette, mode
        f._appliquer_theme(animer=False)
        f.aller("ensemble")
        att(1.5)
        nomp = theme.nom_palette(palette)
        cases = [(f"t = {t:.0f} s", image(t)) for t in INSTANTS]
        cases += [(f"{lib} (t = 6 s)", image(6.0, sx, pos)) for (lib, pos, sx) in CURSEURS]
        a0 = image(0.0, fond_seul=True)
        d8, m8 = ecart(a0, image(8.0, fond_seul=True))
        cases.append((f"écart ×1 du fond : 0 / 8 s (moy. {m8:.0f} niv.)", d8))
        dessiner_planche(f"planche_{palette}_{mode}.png", f"Fond animé (Normal) · {nomp} · {mode} · Vue d'ensemble "
                         "1920×1080 · 8 images espacées de 2 s + 3 positions du curseur", cases, 4)
        # écart ×1 : ampleur du mouvement (fond seul et fenêtre entière)
        cases = []
        f0 = image(0.0)
        for t in (4.0, 8.0, 12.0):
            d, m = ecart(a0, image(t, fond_seul=True))
            cases.append((f"fond seul : t = 0 / {t:.0f} s · écart moyen {m:.1f} niveaux", d))
        for t in (4.0, 8.0, 12.0):
            d, m = ecart(f0, image(t))
            cases.append((f"fenêtre : t = 0 / {t:.0f} s · écart moyen {m:.1f} niveaux", d))
        dessiner_planche(f"ecart_x1_{palette}_{mode}.png", f"Écart ×1 (non amplifié) · {nomp} · {mode} : où et "
                         "combien le fond a bougé", cases, 3)
        # pleine taille (t = 6 s, curseur au centre) pour juger le rendu de près
        f.poser_fond(6.0, 0, 0)
        poser_lueur((960, 540))
        f.repaint()
        f.grab().save(str(SORTIE / f"plein_{palette}_{mode}.png"))
f.poser_fond(0.0, 0, 0)
poser_lueur(None)
# Paramètres › Apparence & thème : cases du fond + « Intensité du mouvement », sombre et clair
for mode in ("sombre", "clair"):
    f.conf["palette"], f.conf["theme"] = "nuit", mode
    f._appliquer_theme(animer=False)
    f.aller("parametres")
    att(1.5)
    pg = f.pages["parametres"]
    for sa in pg.findChildren(QScrollArea):
        sa.ensureWidgetVisible(pg.ligne_intensite, 50, 300)
    w = pg
    while w is not None:
        if isinstance(w, QScrollArea):
            w.ensureWidgetVisible(pg.ligne_intensite, 50, 300)
        w = w.parentWidget()
    att(0.8)
    f.grab().save(str(SORTIE / f"parametres_fond_{mode}.png"))
    print("écrit parametres", mode, flush=True)
srv.shutdown()
sys.stdout.flush()
os._exit(0)
