"""Première apparition de la fenêtre 3.0 sans « grisaillement » (bloc-notes de Louis, 19/12 puis 31/12/2026 : « un petit
moment de grisillement chelou quand l'appli devrait apparaître »).

Règles toujours vraies :
  1. Louis ne voit jamais la fenêtre avant son premier dessin (pas de fond gris de Windows, pas de cadre vide).
  2. La barre de titre a déjà la couleur du thème quand la fenêtre se montre, et la suit quand le thème change.
  3. Le lancement n'est pas rallongé : le fondu part dès le premier dessin (160 ms).

Architecture (celle de la 2.0, vérifiée sur les deux PC le 19/12) : la fenêtre est montrée à opacité 0, puis passe à 1
en fondu juste après son premier Paint. La barre de titre (Windows 11, DWM) est réglée AVANT show() (winId() crée la
fenêtre Windows sans la montrer). Rien n'est lu dans le dessin de la fenêtre (aucun grab avant le premier dessin).
Secours : si aucun Paint n'arrivait (cas jamais vu), la fenêtre devient visible au bout de 1,5 s : elle ne peut pas
rester invisible. Lancement réduit (--cache) : pas de secours tant qu'elle est réduite (il la rendrait visible avant son
dessin) ; il est armé quand elle quitte l'état réduit, en plus du premier Paint qui arrive alors.
"""
import os

from PySide6.QtCore import QEasingCurve, QEvent, QObject, Qt, QTimer, QVariantAnimation
from PySide6.QtWidgets import QApplication

from .ui import theme

DUREE_MS = 160
SECOURS_MS = 1500


def barre_titre(fenetre, sombre=None):
    """Windows 11 : barre de titre sombre (thème vif) ou claire (pâle). Sans effet ailleurs."""
    if os.name != "nt":
        return
    if sombre is None:
        sombre = theme.est_vif()
    try:
        import ctypes
        valeur = ctypes.c_int(1 if sombre else 0)
        ctypes.windll.dwmapi.DwmSetWindowAttribute(int(fenetre.winId()), 20, ctypes.byref(valeur),
                                                   ctypes.sizeof(valeur))
    except Exception:
        pass


def _barres_apres_bascule():
    app = QApplication.instance()
    if app is None:
        return
    for w in app.topLevelWidgets():
        if w.isWindow() and w.testAttribute(Qt.WidgetAttribute.WA_WState_Created):   # jamais créer une fenêtre ici
            barre_titre(w)


theme.APRES_BASCULE.append(_barres_apres_bascule)


class ApparitionDouce(QObject):
    def __init__(self, fen, secours=True):
        super().__init__(fen)
        self.fen = fen
        self.fait = False
        self.anim = None
        fen.setWindowOpacity(0.0)
        fen.installEventFilter(self)
        self.secours_arme = False
        if secours:
            self._armer_secours()

    def eventFilter(self, objet, ev):
        if not self.fait and objet is self.fen:
            if ev.type() == QEvent.Type.Paint:
                QTimer.singleShot(0, self.montrer)      # juste après la fin de ce premier dessin
            elif ev.type() == QEvent.Type.WindowStateChange and not self.secours_arme and not self.fen.isMinimized():
                self._armer_secours()                   # lancée réduite puis rouverte : même filet qu'au lancement
        return False

    def _armer_secours(self):
        self.secours_arme = True
        QTimer.singleShot(SECOURS_MS, self.montrer)

    def montrer(self):
        if self.fait:
            return
        self.fait = True
        self.fen.removeEventFilter(self)
        a = QVariantAnimation(self)
        a.setStartValue(0.0)
        a.setEndValue(1.0)
        a.setDuration(DUREE_MS)
        a.setEasingCurve(QEasingCurve.Type.OutCubic)
        a.valueChanged.connect(lambda v: self.fen.setWindowOpacity(float(v)))
        a.finished.connect(lambda: self.fen.setWindowOpacity(1.0))
        self.anim = a
        a.start()


def montrer(fen, reduite=False):
    """Seul endroit qui montre la fenêtre principale la première fois."""
    barre_titre(fen)
    fen._apparition = ApparitionDouce(fen, secours=not reduite)
    if reduite:
        fen.showMinimized()
    else:
        fen.show()
