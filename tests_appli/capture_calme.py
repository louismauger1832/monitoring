"""J8 correcteur : captures sans animation en cours. Importé par les scripts captures_J8_lot*.py : avant chaque
QWidget.grab(), attend (1,5 s au plus) que les textes qui roulent (anim.ChiffreRoulant, ex. la pilule « En direct »
qui passe de « à l'instant » à « il y a 2 s » chaque seconde) aient fini leur fondu. Sans ça, une capture prise
pendant ces ~0,4 s montre les deux textes superposés (« texte fantôme » des captures lot 1 et lot 2)."""
import time

from PySide6.QtWidgets import QApplication, QWidget

from app.anim import ChiffreRoulant

_grab = QWidget.grab


def _bougent(w):
    return [c for c in w.window().findChildren(ChiffreRoulant) if c._ancien is not None]


def grab_calme(self, *args):
    fin = time.time() + 1.5
    while _bougent(self) and time.time() < fin:
        QApplication.processEvents()
        time.sleep(0.01)
    return _grab(self, *args)


QWidget.grab = grab_calme
