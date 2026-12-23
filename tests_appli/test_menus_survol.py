"""1.8 (Louis, 23/12/2026) : les 5 entrées ont une place fixe, les pages d'un menu s'ouvrent dans UN panneau à droite."""
import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest

from test_tuiles_16 import app, attendre, fen  # noqa: F401  (mêmes fenêtre et faux relais)


def pause(ms):
    import time
    fin = time.time() + ms / 1000
    attendre(lambda: time.time() >= fin, ms / 1000 + 1)


class Souris:
    """Vraie souris simulée, en coordonnées de la fenêtre."""

    def __init__(self, fen):
        self.fen, self.nav, self.p = fen, fen.nav, QPoint(0, 0)

    def centre(self, el, dx=0):
        return el.mapTo(self.fen, QPoint(min(90, el.width() // 2) + dx, el.height() // 2))

    def en(self, p):
        self.p = QPoint(p)
        QTest.mouseMove(self.fen.windowHandle(), self.p)

    def sur(self, el):
        self.en(self.centre(el))

    def glisser(self, but, ms, pas=12):
        a = QPoint(self.p)
        for i in range(1, round(ms / pas) + 1):
            k = i * pas / ms
            self.en(QPoint(round(a.x() + (but.x() - a.x()) * k), round(a.y() + (but.y() - a.y()) * k)))
            pause(pas)

    def dehors(self):
        self.en(QPoint(self.fen.width() // 2, 30))                    # titre de la page : un clic n'y fait rien

    def clic(self):
        QTest.mouseClick(self.fen.windowHandle(), Qt.MouseButton.LeftButton, pos=self.p)


@pytest.fixture(params=[(1440, 900), (960, 640)], ids=["grande", "petite"])
def barre(fen, request):  # noqa: F811
    fen.resize(*request.param)
    s = Souris(fen)
    s.dehors()
    fen.aller("ensemble")
    pause(600)
    assert s.nav.ouvert is None and not s.nav.panneau.isVisible()
    yield s
    s.nav.ouvrir(None)
    s.dehors()
    pause(400)
    fen.resize(1440, 900)


def places(nav):
    return [nav.elements["ensemble"].geometry(), *(e.geometry() for e in nav.groupes.values())]


def visibles(nav):
    return {c for c in nav.groupe_de if nav.elements[c].isVisible()}


def test_descendre_et_remonter_rien_ne_bouge_un_seul_menu(barre):
    """Le geste de Louis : tout parcourir, puis remonter. Chaque menu remplace le précédent, aucune entrée ne bouge."""
    nav, p0 = barre.nav, places(barre.nav)
    for g in (*nav.groupes, *reversed(list(nav.groupes))):
        barre.sur(nav.groupes[g])
        for _ in range(10):
            pause(35)
            assert places(nav) == p0
        assert nav.ouvert == g and visibles(nav) == set(nav.pages_de[g])
        assert barre.fen.rect().contains(nav.panneau.geometry())
        tete, page = nav.groupes[g], nav.elements[nav.pages_de[g][0]]
        assert abs(barre.centre(tete).y() - barre.centre(page).y()) <= 1                   # en face de son entrée
    barre.sur(nav.elements["ensemble"])
    pause(500)
    assert nav.ouvert is None and attendre(lambda: not nav.panneau.isVisible(), 3) and places(nav) == p0


def test_balayage_sans_arret(barre):
    nav, p0, suite = barre.nav, places(barre.nav), []
    x = barre.centre(nav.groupes["g_sites"]).x()
    ys = list(range(barre.centre(nav.elements["ensemble"]).y(), barre.centre(nav.groupes["g_outils"]).y() + 1, 3))
    for y in ys + ys[::-1]:
        barre.en(QPoint(x, y))
        pause(14)
        assert places(nav) == p0
        if nav.ouvert and (not suite or suite[-1] != nav.ouvert):
            suite.append(nav.ouvert)
    o = list(nav.groupes)
    assert suite == o + o[-2::-1]


@pytest.mark.parametrize("ms", [150, 300, 500, 800, 1200, 1600])
def test_aller_en_biais_vers_la_derniere_page(barre, ms):
    """En ligne droite, à toutes les vitesses, la souris frôle les entrées du dessous : le menu d'origine reste."""
    nav = barre.nav
    for g, pages in nav.pages_de.items():
        barre.sur(nav.groupes[g])
        pause(350)
        barre.glisser(barre.centre(nav.elements[pages[-1]]), ms)
        assert nav.ouvert == g, g
        pause(250)
        assert nav.ouvert == g and nav.panneau.isVisible(), g


def test_gel_de_l_appli_pendant_un_biais(barre):
    """L'appli se fige 0,3 s alors que la souris frôle une autre entrée : le menu d'origine reste."""
    import time
    nav = barre.nav
    barre.sur(nav.groupes["g_serveur"])
    pause(400)
    but = barre.centre(nav.elements["batterie"])
    a = QPoint(barre.p)
    for i in range(1, 41):
        barre.en(a + (but - a) * i / 40)
        if nav._vise == "g_activite" and i % 4 == 0:
            time.sleep(.3)
        pause(12)
        assert nav.ouvert == "g_serveur", i
    pause(300)
    assert nav.ouvert == "g_serveur"


def test_choisir_en_biais(barre):
    nav = barre.nav
    barre.sur(nav.groupes["g_serveur"])
    pause(400)
    barre.glisser(barre.centre(nav.elements["batterie"]), 600)
    barre.clic()
    pause(600)
    assert nav.courant == "batterie" and nav.ouvert is None and attendre(lambda: not nav.panneau.isVisible(), 3)
    assert nav.groupes["g_serveur"].isChecked()


def test_arret_en_biais_ouvre_l_entree_visee(barre):
    nav = barre.nav
    barre.sur(nav.groupes["g_serveur"])
    pause(400)
    barre.glisser(barre.centre(nav.groupes["g_activite"], 40), 300)
    pause(300)
    assert nav.ouvert == "g_activite"


def test_pas_de_vide_entre_l_entree_et_le_panneau(barre):
    nav = barre.nav
    barre.sur(nav.groupes["g_activite"])
    pause(500)
    barre.glisser(barre.centre(nav.elements["journaux"]), 1500, 30)                        # très lentement
    assert nav.ouvert == "g_activite"
    pause(700)
    assert nav.ouvert == "g_activite"                           # souris immobile dans le panneau


@pytest.mark.parametrize("depuis_panneau", [False, True])
def test_quitter_referme(barre, depuis_panneau):
    nav = barre.nav
    barre.sur(nav.groupes["g_outils"])
    pause(500)
    if depuis_panneau:
        barre.sur(nav.elements["cloud"])
        pause(300)
    barre.dehors()
    pause(1000)
    assert nav.ouvert is None and attendre(lambda: not nav.panneau.isVisible(), 3)


def test_fermer_aussi_vite_que_changer(barre):
    """1.9 (Louis) : « les menus restent ouverts un peu trop longtemps quand je mets le curseur en dehors »."""
    import time
    nav = barre.nav

    def duree(geste, fait):
        ms = []
        for _ in range(3):
            barre.sur(nav.groupes["g_serveur"])
            pause(400)
            barre.sur(nav.elements["tailscale"] if geste == barre.dehors else nav.groupes["g_serveur"])
            pause(300)
            t = time.perf_counter()
            geste()
            assert attendre(fait, 2)
            ms.append((time.perf_counter() - t) * 1000)
        return sorted(ms)[0]
    changer = duree(lambda: barre.sur(nav.groupes["g_activite"]), lambda: nav.ouvert == "g_activite")
    fermer = duree(barre.dehors, lambda: nav.ouvert is None)
    assert fermer <= changer + 60, (fermer, changer)


@pytest.mark.parametrize("cote", ["droite", "bas"])
def test_ombre_autour_du_panneau_compte_comme_dehors(barre, cote):
    nav, pan = barre.nav, barre.nav.panneau
    barre.sur(nav.groupes["g_serveur"])
    pause(400)
    barre.sur(nav.elements["tailscale"])
    pause(300)
    c = pan.carte().toRect()
    p = QPoint(c.right() + 8, c.center().y()) if cote == "droite" else QPoint(c.center().x(), c.bottom() + 8)
    assert pan.rect().contains(p)
    barre.en(pan.mapTo(barre.fen, p))                           # posée là, sans bouger
    assert attendre(lambda: nav.ouvert is None, .4)


def test_vide_sous_outils_gel_puis_arret(barre):
    """En biais dans le vide sous « Outils » : un gel de l'appli ne ferme pas, un arrêt de la souris ferme."""
    import time
    nav = barre.nav
    for gel in (True, False):
        barre.dehors()
        pause(500)
        barre.sur(nav.groupes["g_outils"])
        pause(400)
        a, but, vide = QPoint(barre.p), barre.centre(nav.elements["admin"]), False
        for i in range(1, 41):
            barre.en(a + (but - a) * i / 40)
            if nav.zone.geometry().top() + 5 * (nav.H_ENTREE + nav.ECART) + 8 < nav.mapFrom(barre.fen, barre.p).y() \
                    and not vide and not nav.panneau.geometry().contains(barre.p):
                vide = True
                if not gel:
                    break
                time.sleep(.3)
            pause(12)
        assert vide
        if gel:
            pause(300)
            assert nav.ouvert == "g_outils"
        else:
            assert attendre(lambda: nav.ouvert is None, .5)


def test_clic_garde_ouvert_puis_se_ferme(barre):
    nav, f = barre.nav, barre.fen
    tete = nav.groupes["g_serveur"]

    def cliquer():
        barre.sur(tete)
        pause(300)
        barre.clic()
        pause(300)
    cliquer()
    barre.dehors()
    pause(1000)
    assert nav.ouvert == "g_serveur" and nav.epingle            # cliqué : il reste
    barre.clic()                                                # clic ailleurs
    pause(400)
    assert nav.ouvert is None
    cliquer()
    barre.clic()                                                # deuxième clic
    pause(500)
    assert nav.ouvert is None
    barre.dehors()
    pause(400)
    cliquer()
    QTest.keyClick(f, Qt.Key.Key_Escape)
    pause(400)
    assert nav.ouvert is None and not nav.epingle
    assert nav.elements["ensemble"].isChecked() and not tete.isChecked()
    barre.dehors()
    pause(400)
    cliquer()
    barre.sur(nav.groupes["g_sites"])                           # un autre menu survolé prend la place
    pause(400)
    assert nav.ouvert == "g_sites" and not nav.epingle


@pytest.mark.parametrize("attente", [0, 1000])
def test_clavier(barre, attente):
    nav = barre.nav
    tete = nav.groupes["g_activite"]
    barre.sur(tete)                                             # souris posée dessus : le clavier marche pareil
    pause(attente)                                              # panneau pas encore ouvert, ou déjà ouvert
    tete.setFocus()
    QTest.keyClick(tete, Qt.Key.Key_Space)
    pause(400)
    assert nav.ouvert == "g_activite" and nav.elements["journaux"].hasFocus()
    barre.dehors()
    QTest.keyClick(nav.elements["journaux"], Qt.Key.Key_Space)
    pause(500)
    assert nav.courant == "journaux" and nav.ouvert is None and tete.hasFocus()
    QTest.keyClick(tete, Qt.Key.Key_Space)
    pause(300)
    assert nav.epingle
    nav.b_theme.setFocus()                                      # encore dans la barre : reste ouvert
    assert nav.ouvert == "g_activite"
    barre.fen.pages["journaux"].setFocusPolicy(Qt.FocusPolicy.StrongFocus)
    barre.fen.pages["journaux"].setFocus()                      # sorti du menu : fermé
    pause(300)
    assert nav.ouvert is None


@pytest.mark.parametrize("epingle", [False, True])
def test_jamais_de_panneau_oublie(barre, epingle):
    nav, f = barre.nav, barre.fen
    nav.ouvrir("g_serveur", animer=False, epingle=epingle)
    f.aller("sites")
    pause(500)
    assert nav.ouvert is None and attendre(lambda: not nav.panneau.isVisible(), 3)
    nav.ouvrir("g_serveur", animer=False, epingle=epingle)
    f.basculer_theme()
    pause(900)
    assert nav.panneau.isVisible()
    f.basculer_theme()
    f.hide()
    assert nav.ouvert is None and not nav.epingle
    f.show()
    pause(400)
    assert not nav.panneau.isVisible()


def test_clic_dans_la_marge_du_panneau(barre):
    nav = barre.nav
    nav.ouvrir("g_serveur", animer=False, epingle=True)
    barre.en(nav.panneau.mapTo(barre.fen, QPoint(nav.panneau.width() - 4, nav.panneau.height() // 2)))
    barre.clic()
    pause(200)
    assert nav.ouvert == "g_serveur"


def test_sortie_ratee_par_qt_puis_retour(barre):
    nav, g = barre.nav, "g_serveur"
    barre.sur(nav.groupes[g])
    pause(400)
    nav._filet.desarmer()                                       # il s'arrête en se déclenchant
    nav.refermer()                                              # ce que fait le filet de sécurité
    pause(400)
    assert nav.ouvert is None
    barre.en(barre.p + QPoint(0, 3))
    pause(400)
    assert nav.ouvert == g and nav._filet.t.isActive()


def test_redimensionner_menu_ouvert_et_repos(barre):
    nav, f = barre.nav, barre.fen
    nav.ouvrir("g_outils", animer=False)
    for t in ((960, 640), (1300, 700), (1440, 900)):
        f.resize(*t)
        pause(150)
        assert f.rect().contains(nav.panneau.geometry()), t
        assert abs(barre.centre(nav.groupes["g_outils"]).y() - barre.centre(nav.elements["cloud"]).y()) <= 1
    nav.ouvrir(None)
    assert attendre(lambda: not nav._r_ouv._actif, 4)           # rien ne se redessine au repos
    assert not nav._t_survol.isActive()
