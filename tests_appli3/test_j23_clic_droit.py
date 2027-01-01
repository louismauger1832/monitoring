"""J23 lot A (01/01/2027, demande de Louis) : dans le Terminal, clic droit = copier s'il y a une sélection (puis elle
s'efface), sinon coller directement (comme le terminal de Windows) ; Maj + clic droit = le menu ; un double clic droit
= UN geste. Aide mise à jour.

Fausse session (aucun réseau, aucun tmux) : un QObject avec un vrai écran pyte. Les tests de geste échouent sur
l'ancien code (archive/j23_lotA_20270101/terminal/vue.py) : le clic droit ouvrait toujours le menu."""
import pytest
from PySide6.QtCore import QEvent, QObject, QPointF, Qt, Signal
from PySide6.QtGui import QGuiApplication, QMouseEvent
from PySide6.QtWidgets import QApplication

from conftest import attendre
from app3 import page_terminal as PT
from app3.terminal import vue as V
from app3.terminal.ecran import Ecran, Flux


class FausseSession(QObject):
    change = Signal()
    ecran_change = Signal()

    def __init__(self):
        super().__init__()
        self.ecran = Ecran(80, 24)
        self.flux = Flux(self.ecran)
        self.ouverte, self.occupee, self.taille = True, False, (80, 24)
        self.envois = []

    def envoyer(self, d):
        self.envois.append(bytes(d))

    def redimensionner(self, c, l):
        self.taille = (c, l)

    def ecrire(self, b):
        self.flux.feed(b)
        self.ecran_change.emit()


@pytest.fixture
def vue(qapp):
    v = V.Vue()
    s = FausseSession()
    s.ecrire(b"louis@serveur:~$ echo bonjour\r\nbonjour\r\n")
    v.resize(900, 500)
    v.show()
    v.afficher(s)
    qapp.processEvents()
    v.menus = []
    v._menu = lambda pos: v.menus.append(pos)          # le vrai menu bloquerait (exec) : on note l'appel
    QGuiApplication.clipboard().setText("texte-colle")
    yield v, s
    v.hide()
    v.deleteLater()
    qapp.processEvents()
    QGuiApplication.clipboard().clear()


def droit(v, t_ms, genre=QEvent.Type.MouseButtonPress, maj=False, pos=QPointF(200, 60)):
    ev = QMouseEvent(genre, pos, v.mapToGlobal(pos), Qt.MouseButton.RightButton,
                     Qt.MouseButton.NoButton if genre == QEvent.Type.MouseButtonRelease else Qt.MouseButton.RightButton,
                     Qt.KeyboardModifier.ShiftModifier if maj else Qt.KeyboardModifier.NoModifier)
    ev.setTimestamp(int(t_ms))
    QApplication.sendEvent(v, ev)


def selectionner(v):
    v.selection = ((len(v._ecran().historique) + 1, 0), (len(v._ecran().historique) + 1, 6))
    v.update()


def test_clic_droit_sans_selection_colle_comme_ctrl_v(vue):
    v, s = vue
    droit(v, 1000)
    droit(v, 1040, QEvent.Type.MouseButtonRelease)
    assert s.envois == [b"texte-colle"] and v.menus == []


def test_clic_droit_colle_encadre_et_sans_marques(vue, qapp):
    """Même chemin que Ctrl+V : collage encadré si le shell l'a demandé, marques retirées du texte."""
    v, s = vue
    s.ecrire(b"\x1b[?2004h")
    QGuiApplication.clipboard().setText("a\x1b[201~echo X\nb")
    droit(v, 1000)
    assert s.envois == [b"\x1b[200~aecho X\rb\x1b[201~"]


def test_clic_droit_avec_selection_copie_puis_efface(vue):
    v, s = vue
    selectionner(v)
    droit(v, 1000)
    droit(v, 1040, QEvent.Type.MouseButtonRelease)
    assert QGuiApplication.clipboard().text() == "bonjour"
    assert v.selection is None and s.envois == [] and v.menus == []


def test_double_clic_droit_un_seul_geste(vue, qapp):
    """press, release, 120 ms, press, dblclick, release : avec sélection, une copie et AUCUN collage ; sans
    sélection, UN collage."""
    v, s = vue
    selectionner(v)
    for t, g in ((1000, QEvent.Type.MouseButtonPress), (1040, QEvent.Type.MouseButtonRelease)):
        droit(v, t, g)
    attendre(qapp, lambda: False, .12)
    for t, g in ((1160, QEvent.Type.MouseButtonPress), (1160, QEvent.Type.MouseButtonDblClick),
                 (1200, QEvent.Type.MouseButtonRelease)):
        droit(v, t, g)
    assert QGuiApplication.clipboard().text() == "bonjour" and s.envois == [] and v.selection is None
    # sans sélection : un seul collage
    for t, g in ((5000, QEvent.Type.MouseButtonPress), (5040, QEvent.Type.MouseButtonRelease),
                 (5160, QEvent.Type.MouseButtonPress), (5160, QEvent.Type.MouseButtonDblClick),
                 (5200, QEvent.Type.MouseButtonRelease)):
        droit(v, t, g)
    assert s.envois == [b"bonjour"]
    # deux clics droits lents : deux collages (ce n'est pas un double-clic)
    droit(v, 9000)
    droit(v, 9000 + QGuiApplication.styleHints().mouseDoubleClickInterval() + 50)
    assert len(s.envois) == 3


def test_double_clic_droit_ne_selectionne_pas_de_mot(vue):
    v, s = vue
    droit(v, 1000, QEvent.Type.MouseButtonDblClick)
    assert v.selection is None


def test_maj_clic_droit_ouvre_le_menu(vue):
    v, s = vue
    selectionner(v)
    droit(v, 1000, maj=True)
    assert len(v.menus) == 1 and s.envois == [] and v.selection is not None


def test_clic_droit_session_fermee_rien(vue):
    v, s = vue
    s.ouverte = False
    droit(v, 1000)
    assert s.envois == [] and v.menus == []


def test_menu_coller_marche(qapp):
    """Le « Coller » du menu (Maj + clic droit) colle vraiment (le signal triggered(bool) ne doit pas arriver dans
    coller(txt))."""
    v = V.Vue()
    s = FausseSession()
    v.afficher(s)
    QGuiApplication.clipboard().setText("du-menu")
    m = v.menu()
    ouvert = [[x for x in m.actions() if x.text() == "Coller"][0].trigger()]
    assert ouvert and s.envois == [b"du-menu"]
    v.deleteLater()
    QGuiApplication.clipboard().clear()


def test_aide_dit_le_nouveau_geste():
    assert "Clic droit : copie la sélection, sinon colle" in PT.AIDE and "Maj+clic droit : menu" in PT.AIDE
