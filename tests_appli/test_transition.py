"""J8 (lot 4) : transition D « profondeur verre » (anim.ProfondeurVerre), fond réactif à la souris (widgets.Fond) et
anneau de focus sans filtre global (anim.AnneauFocus), hors écran contre le faux relais."""
import os
import socket
import sys
import time
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ICI = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ICI))
sys.path.insert(0, str(ICI / "faux_relais"))

from PySide6.QtCore import QPoint, Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

import faux_relais  # noqa: E402
from app import anim, config  # noqa: E402
from app.anim import Horloge, ProfondeurVerre  # noqa: E402
from app.fenetre import Fenetre, creer_application  # noqa: E402


def attendre(cond, max_s=6.0):
    fin = time.time() + max_s
    while time.time() < fin:
        QApplication.processEvents()
        if cond():
            return True
        time.sleep(0.005)
    return cond()


def tourner(s):
    attendre(lambda: False, s)


@pytest.fixture(scope="module")
def app():
    return creer_application(["tests"])


@pytest.fixture(scope="module")
def relais():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    serveur = faux_relais.demarrer(port, "ok")
    yield port
    serveur.shutdown()
    serveur.server_close()


@pytest.fixture
def fen(app, relais, tmp_path, monkeypatch):
    monkeypatch.setenv("MONITORING_DOSSIER", str(tmp_path))
    f = Fenetre(dict(config.DEFAUTS, relais=f"http://127.0.0.1:{relais}", jeton=faux_relais.JETON))
    f.resize(1280, 800)
    f.show()
    f.activateWindow()
    assert attendre(f.a_jour, 10)
    tourner(0.8)                                   # première transition (attente → Vue d'ensemble) finie
    yield f
    f.minuteur.stop()
    f.close()


def calques(f):
    return [w for w in f.pile.findChildren(ProfondeurVerre)]


def test_transition_profondeur_puis_page_vivante(fen):
    f = fen
    f.nav.choisir("sites")
    page = f.pages["sites"]
    assert f.pile.currentWidget() is page
    pv = f.pile._profondeur
    assert pv.isVisible() and pv.en_cours
    assert not page.updatesEnabled()               # pas redessinée sous le calque
    assert pv.avant is not None and pv.avant.width() == round(f.pile.width() * f.devicePixelRatioF())
    tourner(0.12)
    assert pv.rendu == pv.BANDES_RENDU             # image de la nouvelle page faite par bandes
    assert attendre(lambda: not pv.en_cours, 2)
    assert not pv.isVisible() and page.updatesEnabled()
    assert len(calques(f)) == 1


def test_clics_rapides_un_seul_calque(fen):
    f = fen
    for cle in ("sites", "services", "tailscale", "serveur", "journaux"):
        f.nav.choisir(cle)
        tourner(0.04)
    assert len(calques(f)) == 1                    # jamais empilés
    assert attendre(lambda: not f.pile._profondeur.en_cours, 2)
    assert f.pile.currentWidget() is f.pages["journaux"]
    assert all(p.updatesEnabled() for p in f.pages.values())   # aucune page laissée figée


def test_retour_sans_animation_arrete_le_calque(fen):
    f = fen
    f.nav.choisir("services")
    assert f.pile._profondeur.en_cours
    f._montrer_page("batterie", animer=False)
    assert not f.pile._profondeur.en_cours and not f.pile._profondeur.isVisible()
    assert f.pages["services"].updatesEnabled() and f.pages["batterie"].updatesEnabled()


def test_pilule_sans_animation_arrete_la_glissade(fen):
    """J9 C3 : une glissade de la pilule en cours, puis choisir(x, animer=False) : la pilule reste sur x."""
    nav = fen.nav
    nav.choisir("parametres")                       # glissade lancée (520 ms) depuis « ensemble »
    tourner(0.05)
    assert nav._anim is not None
    nav.choisir("sites", animer=False)
    tourner(0.6)
    cible = nav.groupes["g_sites"].geometry()         # 1.8 : la page est dans le panneau, l'entrée porte la pilule
    p = nav._pilule
    assert abs(p.x() - cible.x()) < 0.5 and abs(p.y() - cible.y()) < 0.5, (p, cible)
    assert nav.courant == "sites"


def test_carte_qui_grandit(fen):
    f = fen
    pe = f.pages["ensemble"]
    pe._aller_depuis(pe.c_sites, "sites")
    pv = f.pile._profondeur
    assert pv.en_cours and pv.source is not None and pv.source_img is not None
    assert attendre(lambda: not pv.en_cours, 2)
    assert f.pile.currentWidget() is f.pages["sites"] and f.pages["sites"].updatesEnabled()


def test_horloge_au_repos_apres_transitions(fen):
    f = fen
    for cle in ("sites", "ensemble", "services"):
        f.nav.choisir(cle)
        tourner(0.6)
    # plus rien ne tourne au repos (hors pastilles / courbes, horloge lente) : pas d'abonné fantôme de la transition
    assert attendre(lambda: f.pile._profondeur._tic not in Horloge.get()._abonnes, 1)


def test_fond_lueur_suit_la_souris_puis_s_eteint(fen):
    f = fen
    assert f._suivi is not None                    # filtre sur la QWindow, pas sur toute l'appli
    for x in range(300, 700, 25):
        QTest.mouseMove(f, QPoint(x, 420))
        tourner(0.016)
    assert f._li.cible == 1.0
    assert attendre(lambda: abs(f._lx.valeur - 675) < 3 and abs(f._ly.valeur - 420) < 3, 2)
    f._eteindre_lueur()                            # sortie de la fenêtre / fenêtre inactive
    assert attendre(lambda: f._li.valeur == 0.0, 3)
    assert attendre(lambda: f._zone_lueur is None, 1)
    # J10 lot H : la lueur bouge au tic du fond (même dessin que lui), jamais par l'Horloge à 60 i/s
    assert not any(getattr(fn, "__self__", None) is f for fn in Horloge.get()._abonnes)


def test_fond_cache_suit_les_couleurs(fen):
    f = fen
    f.repaint()
    cle = f._cache_cle
    f.repaint()
    assert f._cache_cle == cle                     # rien ne change : cache gardé
    f.basculer_theme()
    f.repaint()
    assert f._cache_cle != cle


def test_anneau_focus_clavier_seulement(fen):
    f = fen
    assert anim.QApplication.instance() is not None
    b = f.b_rafraichir
    b.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
    f.nav.b_theme.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
    f.nav.b_theme.setFocus(Qt.FocusReason.TabFocusReason)
    tourner(0.05)
    b.setFocus(Qt.FocusReason.TabFocusReason)      # focus pris sans bouton de souris : clavier
    tourner(0.05)
    assert f.anneau_focus.cible is b and f.anneau_focus.isVisible()
    QTest.mousePress(b, Qt.MouseButton.LeftButton)  # clic : anneau caché
    QTest.mouseRelease(b, Qt.MouseButton.LeftButton)
    tourner(0.05)
    assert not f.anneau_focus.isVisible()


def _anneau_sur(f, cible):
    """Pose le focus « clavier » sur cible (depuis un autre bouton de la fenêtre, sans bouton de souris)."""
    f.nav.b_theme.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
    f.nav.b_theme.setFocus(Qt.FocusReason.TabFocusReason)
    tourner(0.05)
    cible.setFocus(Qt.FocusReason.TabFocusReason)
    tourner(0.05)
    assert f.anneau_focus.cible is cible and f.anneau_focus.isVisible()


def _ecart(f, cible):
    o = cible.mapTo(f, QPoint(0, 0))
    g = f.anneau_focus.geometry()
    return max(abs(g.x() + 4 - o.x()), abs(g.y() + 4 - o.y()))


def test_anneau_focus_defilement_molette_et_clic_ailleurs(fen):
    """J8 correcteur (C3) : défilement d'un parent → anneau replacé (≤ 4 px) ; molette → caché ; clic sur une
    étiquette (zone sans focus) → caché ; anneau caché → plus de filtre d'appli (rien au repos)."""
    from PySide6.QtCore import QPointF
    from PySide6.QtGui import QWheelEvent
    from PySide6.QtWidgets import QLabel
    f = fen
    f.resize(1100, 620)
    f._montrer_page("parametres", animer=False)
    tourner(0.3)
    page = f.pages["parametres"]
    for s in page.mosaique.elements:                   # 1.6 : tuiles fermées au départ, la page ne défile plus
        s.volet.basculer(True, animer=False)
    tourner(0.2)
    barre = page.verticalScrollBar()
    assert barre.maximum() > 200                       # la page défile
    vg = list(page.vignettes.values())[0]
    _anneau_sur(f, vg)
    assert f.anneau_focus._filtre_appli
    # 1. défilement sans molette (clavier, barre) : l'anneau suit la cible
    barre.setValue(barre.value() + 120)
    tourner(0.1)
    assert f.anneau_focus.isVisible() and _ecart(f, vg) <= 4
    # 2. molette sur la page : anneau caché (ou décalé ≤ 4 px)
    vp = page.viewport()
    centre = QPointF(vp.width() / 2, vp.height() / 2)
    ev = QWheelEvent(centre, vp.mapToGlobal(centre), QPoint(0, 0), QPoint(0, -120), Qt.MouseButton.NoButton,
                     Qt.KeyboardModifier.NoModifier, Qt.ScrollPhase.NoScrollPhase, False)
    QApplication.sendEvent(vp, ev)
    tourner(0.1)
    assert not f.anneau_focus.isVisible() or _ecart(f, vg) <= 4
    assert not f.anneau_focus.isVisible()
    assert not f.anneau_focus._filtre_appli          # caché : filtre d'appli retiré
    # 3. clic sur une étiquette (aucun focus pris) : anneau caché
    barre.setValue(0)
    tourner(0.1)
    _anneau_sur(f, vg)
    etiquette = next(w for w in page.findChildren(QLabel) if w.isVisible() and w.text())
    QTest.mouseClick(etiquette, Qt.MouseButton.LeftButton)
    tourner(0.1)
    assert not f.anneau_focus.isVisible() and f.anneau_focus.cible is None


def test_chiffre_roulant_mots_differents_en_fondu(app):
    """J8 correcteur (C7, texte fantôme de la pilule « En direct ») : « à l'instant » → « il y a 2 s » = fondu du
    texte entier (plus de lettres de l'ancien posées aux places du nouveau) ; « il y a 2 s » → « il y a 7 s » roule."""
    from PySide6.QtWidgets import QWidget
    hote = QWidget()
    lab = anim.ChiffreRoulant("à l'instant", hote)
    lab.resize(160, 24)
    hote.show()
    tourner(0.05)
    lab.setText("il y a 2 s")
    assert lab._ancien == "à l'instant" and lab._entier
    lab.grab()                                           # dessin en cours d'animation : pas d'erreur
    assert attendre(lambda: lab._ancien is None, 3)
    lab.setText("il y a 7 s")
    assert lab._ancien == "il y a 2 s" and not lab._entier
    lab.grab()
    assert attendre(lambda: lab._ancien is None, 3)
    hote.close()
