"""1.6 (22/12/2026) : tuiles presque carrées et sans vide, panneaux, barre à menus déroulants."""
import os
import sys
import time
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ICI = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ICI))
sys.path.insert(0, str(ICI / "faux_relais"))

import faux_relais  # noqa: E402
from PySide6.QtWidgets import QApplication, QVBoxLayout, QWidget  # noqa: E402

from app import config  # noqa: E402
from app.depliant import Mosaique, rendre_repliable  # noqa: E402
from app.fenetre import GROUPES, PAGES, Fenetre, creer_application  # noqa: E402
from app.widgets import Verre, texte  # noqa: E402

PAGES_TUILES = ("sites", "services", "tailscale", "serveur", "systeme", "parametres")


def attendre(cond, s=8):
    fin = time.time() + s
    while time.time() < fin:
        QApplication.processEvents()
        if cond():
            return True
        time.sleep(.01)
    return False


@pytest.fixture(scope="module")
def app():
    return creer_application(["t"])


@pytest.fixture(scope="module")
def fen(app, tmp_path_factory):
    import socket
    os.environ["MONITORING_DOSSIER"] = str(tmp_path_factory.mktemp("conf"))
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    srv = faux_relais.demarrer(port, "ok")
    f = Fenetre(dict(config.DEFAUTS, relais=f"http://127.0.0.1:{port}", jeton=faux_relais.JETON))
    f.resize(1440, 900)
    f.show()
    assert attendre(f.a_jour, 10)
    yield f
    f.zone_notif.quitter_vraiment = True
    f.close()
    srv.shutdown()


def _tuiles(p):
    return [t for t in p.cartes() if hasattr(t, "chiffre")]


def carte(titre):
    c = Verre()
    QVBoxLayout(c).addWidget(texte("détail " + titre))
    rendre_repliable(c, titre, "sites")
    return c


@pytest.mark.parametrize("taille", [(960, 640), (1440, 900), (1920, 1080)])
def test_tuiles_presque_carrees_et_remplies(fen, taille):
    fen.resize(*taille)
    for cle in PAGES_TUILES:
        fen.aller(cle)
        attendre(lambda: False, .35)
        p = fen.pages[cle]
        tuiles = _tuiles(p)
        assert len(tuiles) >= 2, cle
        for t in tuiles:
            corps = t.corps()
            assert .8 <= corps.width() / corps.height() <= 1.95, (cle, t.titre.text(), corps)
            m = t.layout()
            besoin = m.totalHeightForWidth(t.width()) if m.hasHeightForWidth() else m.totalSizeHint().height()
            assert 0 <= t.height() - besoin <= 26, (cle, t.titre.text(), t.height(), besoin)   # une ligne au plus
        assert p.contenu.width() <= p.viewport().width() + 1, (cle, taille)
    fen.resize(1440, 900)


def test_hauteur_suit_le_contenu_meme_page_cachee(app):
    hote = QWidget()
    v = QVBoxLayout(hote)
    m = Mosaique()
    a, b = carte("a"), carte("b")
    m.ajouter(a, b)
    v.addWidget(m)
    hote.resize(900, 600)
    hote.show()
    attendre(lambda: False, .1)
    avant = a.volet.entete.height()
    hote.hide()
    a.volet.entete.set_resume("x  ·  y  ·  z", None, "12 ms")
    hote.show()
    attendre(lambda: False, .1)
    assert a.volet.entete.height() == b.volet.entete.height() > avant + 50
    assert a.volet.entete.resume.text() == "x  ·  y  ·  z" and a.volet.entete.chiffre.text() == "12 ms"


def test_un_seul_panneau_par_rangee_et_montrer(app):
    m = Mosaique()
    cartes = [carte(x) for x in "abc"]
    m.ajouter(*cartes)
    m.resize(1000, 600)
    m.show()
    attendre(lambda: False, .1)
    va, vb, vc = (c.volet for c in cartes)
    va.clic()
    assert va.ouvert and cartes[0].isVisible()
    vb.clic()
    assert vb.ouvert and not va.ouvert and not cartes[0].isVisible()
    vb.clic()
    assert not vb.ouvert
    vc.montrer(False)
    assert len(m.tuiles()) == 2 and vc.entete.isHidden()
    vc.montrer(True)
    assert len(m.tuiles()) == 3


def test_probleme_ouvre_puis_referme_sauf_si_louis_y_touche(app):
    m = Mosaique()
    a = carte("a")
    m.ajouter(a)
    v = a.volet
    v.signaler(True)
    assert v.ouvert and v.auto
    v.signaler(False)
    assert not v.ouvert
    v.signaler(True)
    v.clic()                       # Louis ferme
    assert not v.ouvert
    v.clic()                       # Louis rouvre : elle reste ouverte à la fin du problème
    v.signaler(False)
    assert v.ouvert
    v.par_defaut()                 # nouvelle arrivée sur la page
    assert not v.ouvert


def test_panneau_anime_puis_forme_finale(fen):
    fen.aller("serveur")
    p = fen.pages["serveur"]
    attendre(lambda: False, .6)
    t = p.c_res.volet.entete
    t.click()
    assert p.c_res.volet.ouvert
    assert attendre(lambda: not p.calque.isVisible(), 4)
    assert p.c_res.isVisible() and p.c_res.y() > t.y()
    t.click()
    assert attendre(lambda: not p.calque.isVisible(), 4) and not p.c_res.isVisible()


def test_barre_groupes(fen):
    nav = fen.nav
    assert len(GROUPES) == 5 and set(nav.elements) == {c for c, _, _ in PAGES}
    fen.aller("batterie")
    assert "g_serveur" in nav.ouverts or nav.groupe_de["batterie"] in nav.ouverts
    nav.refermer()
    assert nav.ouverts == {nav.groupe_de["batterie"]}      # au repos : un seul menu
    fen.aller("ensemble")
    nav.refermer()
    assert nav.ouverts == set()
    for g, el in nav.groupes.items():                       # libellé jamais coupé
        place = nav.zone.width() - 46 - 28
        assert el.fontMetrics().horizontalAdvance(el.text()) <= place, (g, place)


def test_probleme_signale_avant_que_la_tuile_existe(app):
    m = Mosaique()
    a, b = carte("a"), carte("b")
    a.volet.montrer(False)
    m.ajouter(a, b)
    a.volet.signaler(True)
    assert not a.volet.ouvert
    a.volet.montrer(True)
    assert a.volet.ouvert and not a.isHidden()
    a.volet.signaler(False)
    assert not a.volet.ouvert


def test_fenetre_basse_le_survol_ne_deplace_pas_le_menu_vise(fen):
    nav = fen.nav
    fen.resize(960, 640)
    attendre(lambda: False, .4)
    ordre = list(nav.groupes)
    for repos in ordre:
        for vise in ordre:
            nav.repos = repos
            nav._ouvrir({repos}, animer=False)
            y = nav.groupes[vise].y()
            nav._vise = vise
            nav._survoler()
            nav._ouvrir(nav.ouverts, animer=False)
            assert nav.groupes[vise].y() == y, (repos, vise)
            assert nav._total(nav.ouverts) <= nav.zone.height()
    fen.resize(1440, 900)


def test_vue_d_ensemble_jamais_plus_large_que_la_fenetre(fen):
    fen.aller("ensemble")
    p = fen.pages["ensemble"]
    vus = set()
    for largeur in range(960, 1441, 20):
        fen.resize(largeur, 760)
        attendre(lambda: False, .05)
        assert attendre(lambda: p.contenu.width() <= p.viewport().width(), 1), largeur
        assert p.resume.fontMetrics().horizontalAdvance(p.resume.text()) <= p.resume.width(), largeur
        vus.add((p.w_puces.isVisible(), p.p_conso.isVisible()))
    assert (True, True) in vus and (False, False) in vus
    fen.resize(1440, 900)


@pytest.mark.parametrize("cle,taille", [("systeme", (1440, 900)), ("serveur", (1100, 700)), ("sites", (1100, 700)),
                                        ("parametres", (960, 640))])
def test_double_clic_en_boucle_rien_ne_disparait(fen, cle, taille):
    """1.7 (Louis, 23/12/2026). Lit les pixels vraiment affichés à chaque image, pas un redessin."""
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QTest
    fen.resize(*taille)
    fen.aller(cle)
    attendre(lambda: False, 1.0)
    p = fen.pages[cle]
    ecran = fen.windowHandle().screen()
    t = _tuiles(p)[0]
    o = t.mapTo(fen, QPoint(0, 0))

    def clairs():
        im = ecran.grabWindow(fen.winId()).toImage()
        n = 0
        for y in range(max(100, o.y()), o.y() + t.height(), 3):
            for x in range(o.x(), o.x() + t.width(), 3):
                v = im.pixel(x, y)
                n += (v >> 16 & 255) + (v >> 8 & 255) + (v & 255) > 420
        return n
    ref, mini, barres = clairs(), 10 ** 6, set()
    assert ref > 10
    for k in range(10):
        for dbl in (False, True):
            (QTest.mouseDClick if dbl else QTest.mouseClick)(t, Qt.MouseButton.LeftButton)
            fin = time.time() + (.07, .14, .03)[k % 3]
            while time.time() < fin:
                QApplication.processEvents()
                barres.add(p.verticalScrollBar().maximum() > 0)
                if p.verticalScrollBar().value() == 0 and p.calque.s < 1:      # tuile à sa place : comparable
                    mini = min(mini, clairs())
                assert p.calque.genre is None or p.calque.image is not None
    assert mini > ref * .6, (mini, ref)
    assert attendre(lambda: not p.calque.isVisible(), 3) and p.contenu.updatesEnabled()
    if cle == "systeme":
        assert barres == {True, False}                      # le cas du défaut est bien passé
    fen.resize(1440, 900)
