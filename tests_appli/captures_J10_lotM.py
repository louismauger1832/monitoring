"""Captures J10 lot M : lueur plus petite (125 px au lieu de 210), dodécaèdre moitié moins opaque, qui pivote plus vite
et SE DÉPLACE (forme3d.Trajet : segments droits et paraboliques alternés, gauche ↔ droite) avec un décalage vers le
curseur. Pour Nuit sombre, Nuit claire, Lavande claire, Sauge sombre : planche de la VRAIE Vue d'ensemble
(1600 × 900, vignettes ÷ 2) avec 9 instants (0 → 24 s, trajet dessiné en pointillés, centre marqué) puis 3 positions
du curseur au même instant (parallaxe + inclinaison + lueur). Plus une planche avant / après (lueur 210 → 125 px,
opacité × 0,5) en sombre et en clair, et une suite d'images pleines (film_*.png, toutes les 0,5 s sur 12 s).
Tic du fond arrêté, instants posés à la main (même code que le tic : Fond._etat_forme / _poser_forme), capture_calme.
Usage : venv/bin/python tests_appli/captures_J10_lotM.py [DOSSIER]   (défaut : working/captures/J10/lotM)"""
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
from app import config, forme3d, theme  # noqa: E402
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
INSTANTS = [0, 3, 6, 9, 12, 15, 18, 21, 24]
CURSEURS = [("curseur haut gauche", (260, 170)), ("curseur au centre", (800, 450)), ("curseur bas droite", (1450, 800))]
THEMES = [("nuit", "sombre", "Nuit sombre"), ("nuit", "clair", "Nuit claire"), ("lavande", "clair", "Lavande claire"),
          ("sauge", "sombre", "Sauge sombre")]

SORTIE = Path(sys.argv[1] if len(sys.argv) > 1 else ICI / "captures" / "J10" / "lotM")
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
        ux = max(-1.0, min(1.0, (x - LARGEUR * .5) / (LARGEUR * .5)))     # lot M : par rapport au centre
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


def trajet_px(t0, t1, pas=.1):
    """Centres de base (sans souris) de t0 à t1, en px logiques."""
    cote = max(40, round(HAUTEUR * Fond.FORME_TAILLE))
    pts = []
    t = t0
    while t <= t1 + 1e-9:
        pts.append(f._base_forme(t, float(LARGEUR), float(HAUTEUR), cote))
        t += pas
    return pts


def vignette(t, curseur=None, trace=False):
    poser(t, curseur)
    f.repaint()
    im = f.grab().toImage()
    if trace:                                  # trajet 0 → 24 s en pointillés, place du moment en rond plein
        p = QPainter(im)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(QPen(QColor(255, 210, 120, 170), 3, Qt.PenStyle.DotLine))
        pts = trajet_px(0, INSTANTS[-1])
        for a, b in zip(pts, pts[1:]):
            p.drawLine(QPointF(*a), QPointF(*b))
        p.setPen(QPen(QColor(255, 210, 120, 230), 2))
        p.setBrush(QColor(255, 210, 120, 200))
        p.drawEllipse(QPointF(*f._base_forme(t, float(LARGEUR), float(HAUTEUR), max(40, round(HAUTEUR * Fond.FORME_TAILLE)))), 7, 7)
        p.end()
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
    temps = [vignette(t, trace=True) for t in INSTANTS]
    souris = [vignette(9, pos) for _, pos in CURSEURS]
    vignette(0).save(str(SORTIE / f"plein_{cle}_{mode}.png"))
    vw, vh = LARGEUR // 2, HAUTEUR // 2
    entete, leg = 70, 34
    H = entete + 4 * (vh + leg) + 20
    im = QImage(3 * vw, H, QImage.Format.Format_RGB32)
    im.fill(QColor("#050816"))
    p = QPainter(im)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
    titre(p, 20, 44, f"J10 lot M · dodécaèdre mobile (trajet droit / parabole) · {nom}", 30, True)
    for i, (img, t) in enumerate(zip(temps, INSTANTS)):
        x, yy = (i % 3) * vw, entete + (i // 3) * (vh + leg)
        p.drawImage(x, yy, img.scaled(vw, vh, Qt.AspectRatioMode.IgnoreAspectRatio,
                                      Qt.TransformationMode.SmoothTransformation))
        i_seg, _, _, droit = f._trajet.segment(t)
        titre(p, x + 14, yy + vh + 24, f"t = {t} s · segment {i_seg} ({'droit' if droit else 'parabole'})", 18,
              couleur="#aab6d8")
    yy = entete + 3 * (vh + leg)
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


def avant_apres(cle, mode, nom):
    """Même instant, même curseur : lueur 210 px + forme opacité 1 (avant, lot L) contre 125 px + 0,5 (lot M)."""
    f.conf["palette"], f.conf["theme"] = cle, mode
    f._appliquer_theme(animer=False)
    att(1.2)
    imgs = []
    for rayon, opa in ((210.0, 1.0), (Fond.RAYON_LUEUR, forme3d.OPACITE)):
        f.RAYON_LUEUR = rayon
        f._lueurs = {}
        ancien = forme3d.OPACITE
        forme3d.OPACITE = opa
        f._forme = None
        imgs.append(vignette(6, (700, 380)))
        forme3d.OPACITE = ancien
    del f.RAYON_LUEUR
    f._lueurs = {}
    f._forme = None
    vw, vh = LARGEUR // 2, HAUTEUR // 2
    im = QImage(2 * vw, 70 + vh + 34, QImage.Format.Format_RGB32)
    im.fill(QColor("#050816"))
    p = QPainter(im)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    titre(p, 20, 44, f"J10 lot M · avant (lot L) / après · {nom}", 30, True)
    for i, (img, leg) in enumerate(zip(imgs, ("avant : lueur 210 px, forme opacité 1", "après : lueur 125 px, forme opacité 0,5"))):
        p.drawImage(i * vw, 70, img.scaled(vw, vh, Qt.AspectRatioMode.IgnoreAspectRatio,
                                           Qt.TransformationMode.SmoothTransformation))
        titre(p, i * vw + 14, 70 + vh + 24, leg, 18, couleur="#aab6d8")
    p.end()
    sortie = SORTIE / f"avant_apres_{cle}_{mode}.png"
    im.save(str(sortie))
    print(sortie, flush=True)


for cle, mode, nom in THEMES:
    planche(cle, mode, nom)
for cle, mode, nom in (("nuit", "sombre", "Nuit sombre"), ("nuit", "clair", "Nuit claire")):
    avant_apres(cle, mode, nom)

# suite d'images : le dodécaèdre se déplace (Nuit sombre, une image toutes les 0,5 s sur 12 s, ÷ 2)
f.conf["palette"], f.conf["theme"] = "nuit", "sombre"
f._appliquer_theme(animer=False)
att(1.2)
(SORTIE / "film").mkdir(exist_ok=True)
for k in range(25):
    img = vignette(k * .5, trace=True).scaled(LARGEUR // 2, HAUTEUR // 2, Qt.AspectRatioMode.IgnoreAspectRatio,
                                              Qt.TransformationMode.SmoothTransformation)
    img.save(str(SORTIE / "film" / f"film_{k:02d}.png"))
# planche du film : 25 vignettes ÷ 4 en 5 × 5
vw, vh = LARGEUR // 4, HAUTEUR // 4
im = QImage(5 * vw, 60 + 5 * (vh + 26), QImage.Format.Format_RGB32)
im.fill(QColor("#050816"))
p = QPainter(im)
titre(p, 16, 40, "J10 lot M · le dodécaèdre se déplace (Nuit sombre, une image toutes les 0,5 s)", 24, True)
for k in range(25):
    x, y = (k % 5) * vw, 60 + (k // 5) * (vh + 26)
    p.drawImage(x, y, QImage(str(SORTIE / "film" / f"film_{k:02d}.png")).scaled(vw, vh))
    titre(p, x + 8, y + vh + 18, f"t = {k * .5:.1f} s", 14, couleur="#aab6d8")
p.end()
im.save(str(SORTIE / "planche_film.png"))
print(SORTIE / "planche_film.png", flush=True)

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
