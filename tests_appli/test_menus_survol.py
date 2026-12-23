"""23/12/2026 (Louis) : un menu ouvert par survol, sans clic, se replie dès que la souris passe à une autre entrée, en
descendant comme en remontant ; ce que l'on vise ne bouge jamais sous la souris."""
import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest

from test_tuiles_16 import app, attendre, fen  # noqa: F401  (mêmes fenêtre et faux relais)


def pause(ms):
    import time
    fin = time.time() + ms / 1000
    attendre(lambda: time.time() >= fin, ms / 1000 + 1)


class Souris:
    def __init__(self, fen):
        self.fen, self.nav = fen, fen.nav
        self.x = self.nav.mapTo(fen, QPoint(0, 0)).x() + 90

    def en(self, y, x=None):
        """Souris à la hauteur y de la barre."""
        self.y = y
        haut = self.nav.mapTo(self.fen, QPoint(0, 0)).y()
        QTest.mouseMove(self.fen.windowHandle(), QPoint(self.x if x is None else x, haut + round(y)))

    def sur(self, el):
        self.en(el.geometry().center().y())

    def dehors(self):
        self.en(self.nav.height() / 2, self.fen.width() - 200)

    def clic(self):
        haut = self.nav.mapTo(self.fen, QPoint(0, 0)).y()
        QTest.mouseClick(self.fen.windowHandle(), Qt.MouseButton.LeftButton, pos=QPoint(self.x, haut + round(self.y)))


@pytest.fixture(params=[(1440, 900), (960, 640)])
def barre(fen, request):  # noqa: F811
    fen.resize(*request.param)
    s = Souris(fen)
    s.dehors()
    fen.aller("ensemble")
    s.nav.repos = None
    s.nav.refermer()
    pause(700)
    assert s.nav.ouverts == set()
    yield s
    s.dehors()
    pause(500)
    fen.resize(1440, 900)


def ordre(nav):
    return list(nav.groupes)


def tient(nav):
    """La barre est assez haute pour tous les menus. Sinon (fenêtre très basse), un menu qui devrait sauter sous la souris
    pour s'ouvrir ne s'ouvre qu'au clic : règle de la 1.6, gardée."""
    return nav._total(nav.groupes) <= nav.zone.height()


def test_descendre_ne_laisse_qu_un_menu(barre):
    nav, vus = barre.nav, []
    for g in ordre(nav):
        barre.sur(nav.groupes[g])
        y = nav.groupes[g].y()
        for _ in range(12):
            pause(40)
            assert abs(nav.groupes[g].y() - y) <= 1, g          # l'entrée visée ne bouge pas, même pendant l'animation
        assert nav.ouverts == {g} or not tient(nav) and g == "g_outils", g
        assert nav._total(nav.ouverts) <= nav.zone.height()
        vus.append(nav.elements[nav.pages_de[g][-1]].geometry().bottom() <= nav.zone.geometry().bottom() + 1)
    assert all(vus)                                             # dernière page toujours dans la barre
    for g in reversed(ordre(nav)):
        barre.sur(nav.groupes[g])
        pause(500)
        assert nav.ouverts == {g} or not tient(nav) and not nav.ouverts, g


def test_descente_continue_du_haut_vers_le_bas(barre):
    """Le geste de Louis : la souris descend lentement, sans s'arrêter ni cliquer."""
    nav, maxi, suite = barre.nav, 0, []
    y = nav.zone.geometry().top() + 4.0
    while y < nav.zone.geometry().bottom():
        barre.en(y)
        pause(16)
        maxi = max(maxi, len(nav.ouverts))
        for g in nav.ouverts:
            if not suite or suite[-1] != g:
                suite.append(g)
        y += 1.6
    assert maxi == 1
    assert suite == ordre(nav)[:len(suite)] and (len(suite) == 4 or not tient(nav))                                  # chaque menu une fois, dans l'ordre, sans va-et-vient


def test_vers_vue_d_ensemble_ou_dehors_tout_se_replie(barre):
    nav = barre.nav
    g = ordre(nav)[1]
    barre.sur(nav.groupes[g])
    pause(500)
    assert nav.ouverts == {g}
    barre.sur(nav.elements["ensemble"])
    pause(500)
    assert nav.ouverts == set()
    barre.sur(nav.groupes[g])
    pause(500)
    barre.dehors()
    pause(900)
    assert nav.ouverts == set() and nav._r_dec.valeur == 0      # et la barre reprend sa place


def test_clic_garde_ouvert(barre):
    nav = barre.nav
    a, b = ordre(nav)[0], ordre(nav)[2]
    barre.sur(nav.groupes[a])
    pause(400)
    barre.clic()
    pause(300)
    assert nav.repos == a and nav.ouverts == {a}
    barre.sur(nav.groupes[b])
    pause(500)
    assert b in nav.ouverts
    if barre.fen.height() >= 900:
        assert nav.ouverts == {a, b}                            # cliqué : il reste pendant qu'on regarde ailleurs
    barre.dehors()
    pause(900)
    assert nav.ouverts == {a}
    barre.sur(nav.groupes[a])
    pause(300)
    barre.clic()
    pause(500)
    assert nav.ouverts == set()                                 # deuxième clic : replié, le survol ne le rouvre pas


def test_page_choisie_dans_un_menu_survole(barre):
    nav = barre.nav
    g = ordre(nav)[1]
    barre.sur(nav.groupes[g])
    pause(500)
    page = nav.pages_de[g][1]
    barre.sur(nav.elements[page])
    pause(300)
    assert nav.ouverts == {g}
    y = nav.elements[page].y()
    barre.clic()
    pause(600)
    assert nav.courant == page and nav.repos == g and abs(nav.elements[page].y() - y) <= 1
    barre.dehors()
    pause(700)
    assert nav.ouverts == {g}


def test_rien_ne_se_redessine_au_repos(barre):
    nav = barre.nav
    barre.sur(nav.groupes[ordre(nav)[0]])
    pause(400)
    barre.dehors()
    pause(400)
    assert attendre(lambda: not any(r._actif for r in (*nav._r_ouv.values(), nav._r_dec)), 4) and nav._reste == 0


def test_arret_entre_deux_entrees_ne_replie_rien(barre):
    nav, g = barre.nav, "g_serveur"
    barre.sur(nav.groupes[g])
    pause(500)
    suite = [nav.groupes[g], *(nav.elements[c] for c in nav.pages_de[g])]
    for a, b in zip(suite, suite[1:]):
        barre.sur(a)
        pause(160)
        assert b.geometry().top() - a.geometry().bottom() > 1
        barre.en(a.geometry().bottom() + 1)
        pause(900)
        assert nav.ouverts == {g}, a.cle
    barre.en(nav.zone.geometry().bottom() - 2)                  # sous la dernière entrée : tout se replie
    pause(900)
    assert nav.ouverts == set()


def test_sortie_ratee_par_qt_puis_retour(barre):
    nav, g = barre.nav, "g_serveur"
    barre.sur(nav.groupes[g])
    pause(500)
    nav._filet.desarmer()                                       # il s'arrête en se déclenchant
    nav.refermer()                                              # ce que fait le filet de sécurité
    pause(500)
    assert nav.ouverts == set()
    barre.en(nav.groupes[g].geometry().center().y() + 3)
    pause(400)
    assert nav.ouverts == {g}
    assert nav._filet.t.isActive()                              # une 2e sortie ratée sera rattrapée aussi


def test_clic_tres_rapide_ne_laisse_rien_d_autre(barre):
    nav = barre.nav
    a, b = ordre(nav)[0], ordre(nav)[1]
    barre.sur(nav.groupes[a])
    pause(300)
    barre.clic()
    barre.sur(nav.groupes[b])
    pause(500)
    barre.sur(nav.groupes[a])
    barre.clic()
    pause(500)
    assert nav.repos is None and nav.ouverts == set()


def test_geste_vif_la_cible_ne_bouge_pas(barre):
    """Un geste rapide vise l'endroit vu au départ : l'entrée doit y être encore à l'arrivée."""
    nav = barre.nav
    barre.sur(nav.groupes["g_sites"])
    pause(500)
    barre.sur(nav.groupes["g_serveur"])
    pause(700)
    cible = nav.groupes["g_activite"]
    y0, but = cible.y(), cible.geometry().center().y()
    while barre.y < but:
        barre.en(min(but, barre.y + 22))
        pause(8)
    assert abs(cible.y() - y0) <= 2
    pause(400)
    assert nav.ouverts == {"g_activite"}
