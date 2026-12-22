"""Mesure B6 (correcteur J2) : luminance relative du texte d'un bouton actif / désactivé, rendu hors écran sur le fond
du thème. « texte » = pixel le plus éloigné du fond du bouton ; « écart » = |texte - fond|. Lancement :
  cd ~/Projet/monitoring/working && QT_QPA_PLATFORM=offscreen venv/bin/python -B tests_appli/mesure_B6_boutons.py
"""
import sys
sys.path.insert(0, "/home/louis/Projet/monitoring/working")
from PySide6.QtCore import QPoint
from PySide6.QtGui import QColor, QImage, QPainter, QRegion
from PySide6.QtWidgets import QWidget
from app.fenetre import creer_application
creer_application(["t"])
from app import theme
from app.widgets import Bouton


def lum(c):
    def lin(v):
        v /= 255
        return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4
    return 0.2126 * lin(c.red()) + 0.7152 * lin(c.green()) + 0.0722 * lin(c.blue())


def rendu(genre, actif, nom):
    theme.choisir(nom)
    b = Bouton("Relancer", genre, icone="rafraichir")
    b.resize(160, 44)
    b.setEnabled(actif)
    img = QImage(b.size(), QImage.Format.Format_ARGB32)
    img.fill(theme.courant()["fond"])
    b.render(img, QPoint(), QRegion(), QWidget.RenderFlag.DrawChildren)
    # fond du bouton : pixel au centre-gauche ; texte : pixel le plus éloigné en luminance de ce fond
    fond = lum(QColor(img.pixel(14, 22)))
    ls = [lum(QColor(img.pixel(x, y))) for x in range(30, 130) for y in range(10, 34)]
    texte = max(ls, key=lambda v: abs(v - fond))
    return fond, texte, max(ls)


for nom in ("sombre", "clair"):
    for genre in ("normal", "principal", "danger"):
        fa, ta, ma = rendu(genre, True, nom)
        fd, td, md = rendu(genre, False, nom)
        print(f"{nom:6} {genre:9} actif : fond {fa:.3f} texte {ta:.3f} max {ma:.3f} | désactivé : fond {fd:.3f} "
              f"texte {td:.3f} max {md:.3f} | max dés./act. = {md / ma:.0%} | écart dés./act. = "
              f"{abs(td - fd) / abs(ta - fa):.0%}")
