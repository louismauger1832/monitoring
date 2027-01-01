"""J23 lot A (01/01/2027, choix de Louis) : onglet Claude : cocher des discussions et les lancer en Remote Control
sur le serveur ; par ligne : Arrêter (confirmation), Toujours au démarrage (épingle), Ouvrir dans le Terminal.

Règles contrôlées (départ J23) : R1 jamais deux fois (lancée / ouverte ailleurs : case refusée ; « déjà lancée »
montré) ; R2 rien sans clic, Arrêter confirmé ; R3 résultat visible sur la ligne ; R4 Arrêter seulement ce que le
serveur a lancé ; rien ne bouge sous la souris (colonne et barre d'actions fixes, repère de la PAGE, 904 à 1310 px,
pâle et vif) ; double-clic = une demande ; relais ancien : actions grisées avec la raison.
Faux transport (tests_appli3/faux_j23.py, formes du lot S) ; aucun réseau, aucun tmux. Les tests de geste échouent sur
l'ancien code (archive/j23_lotA_20270101/page_claude.py) : pas de colonne Remote Control, pas de cases."""
import pytest
from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QGuiApplication, QMouseEvent
from PySide6.QtWidgets import QApplication

from conftest import attendre
import faux_j23 as FJ
from app3 import client, requetes
from app3 import page_claude as PC
from app3.etat import Etat
from app3.ui import theme

CARTABLE, CLOUD, FAMILLE, SERVEUR, AILLEURS, MORT = (FJ.uuid(4), FJ.uuid(5), FJ.uuid(6), FJ.uuid(1), FJ.uuid(2),
                                                     FJ.uuid(3))


def creer(qapp, faux, th="pale", largeur=1300):
    theme.appliquer(qapp, th)
    p = PC.PageClaude(Etat(), {}, acces=requetes.Acces(lambda: ("x", "y"), faire_=faux), ouvrir_lien=lambda u: None)
    p.faux = faux
    p.resize(largeur, 700)
    p.show()
    assert attendre(qapp, lambda: p.rep is not None, 5)
    qapp.processEvents()
    return p


def fermer(qapp, p):
    p.hide()
    p.acces.arreter()
    if getattr(p, "_menu", None) is not None:
        try:
            p._menu.close()
        except RuntimeError:
            pass
    p.deleteLater()
    qapp.processEvents()
    theme.appliquer(qapp, "pale")


@pytest.fixture
def page(qapp):
    p = creer(qapp, FJ.FauxClaude())
    yield p
    fermer(qapp, p)


def cle(n):
    return ("d", f"d{n:07d}")


def index(p, n):
    return p.tableau._index[cle(n)]


def point_case(p, n):
    return p._colonne_rc.zones(index(p, n))["case"].center()


def point_menu(p, n):
    return p._colonne_rc.zones(index(p, n))["menu"].center()


def envoyer(w, genre, pos, t_ms, bouton=Qt.MouseButton.LeftButton):
    ev = QMouseEvent(genre, QPointF(pos), w.mapToGlobal(QPointF(pos)), bouton,
                     Qt.MouseButton.NoButton if genre == QEvent.Type.MouseButtonRelease else bouton,
                     Qt.KeyboardModifier.NoModifier)
    ev.setTimestamp(int(t_ms))
    QApplication.sendEvent(w, ev)


def clic(p, pos, t=1000):
    envoyer(p.tableau, QEvent.Type.MouseButtonPress, pos, t)
    envoyer(p.tableau, QEvent.Type.MouseButtonRelease, pos, t + 40)


def double_clic(qapp, w, pos, t=5000):
    """press, release, 120 ms, press, dblclick, release, au widget sous la souris."""
    envoyer(w, QEvent.Type.MouseButtonPress, pos, t)
    envoyer(w, QEvent.Type.MouseButtonRelease, pos, t + 40)
    attendre(qapp, lambda: False, .12)
    envoyer(w, QEvent.Type.MouseButtonPress, pos, t + 160)
    envoyer(w, QEvent.Type.MouseButtonDblClick, pos, t + 160)
    envoyer(w, QEvent.Type.MouseButtonRelease, pos, t + 200)
    qapp.processEvents()


def double_clic_bouton(qapp, racine, widget, t=20000):
    centre = widget.mapTo(racine, QPoint(widget.width() // 2, widget.height() // 2))
    cible = racine.childAt(centre) or racine
    double_clic(qapp, cible, QPointF(cible.mapFrom(racine, centre)), t)


def texte_rc(p, n):
    return p.tableau.ligne(cle(n))["rc"]["texte"]


def relire(qapp, p):
    p.relire()
    attendre(qapp, lambda: not p.acces.en_vol("claude"), 3)
    qapp.processEvents()


# ------------------------------------------------------------------ états visibles
def test_etats_visibles_sur_chaque_ligne(page):
    p = page
    assert texte_rc(p, 1) == "sur serveur" and p.tableau.ligne(cle(1))["rc"]["epingle"]
    assert texte_rc(p, 2) == "ailleurs"
    assert texte_rc(p, 3) == "en erreur"
    assert texte_rc(p, 4) == "arrêtée" and p.tableau.ligne(cle(4))["rc"]["epingle"]
    assert "1 sur le serveur" in p.statut.text() or "2 sur le serveur" in p.statut.text()
    assert not p.b_action.isEnabled() and "Coche" in p.b_action.toolTip()


def test_colonne_dessinee_par_dessus_le_tableau(page, qapp):
    """La colonne Remote Control est peinte (case, épingle, « ⋯ ») : des pixels non vides dans la case."""
    p = page
    img = p.tableau.grab().toImage()
    r = p._colonne_rc.zones(index(p, 4))["case"].toRect()
    couleurs = {img.pixelColor(x, r.center().y()).name() for x in range(r.left(), r.right())}
    assert len(couleurs) > 1


# ------------------------------------------------------------------ cases (R1)
def test_clic_sur_la_case_coche_et_decoche_sans_deplier(page):
    p = page
    nb_lignes = len(p.tableau.lignes)
    clic(p, point_case(p, 4), 1000)
    assert list(p.coches) == [CARTABLE] and p.b_action.isEnabled()
    assert p.b_action.texte == "Lancer en Remote Control (1)"
    assert len(p.tableau.lignes) == nb_lignes                     # aucun dépliage
    clic(p, point_case(p, 4), 3000)
    assert p.coches == {} and not p.b_action.isEnabled()


def test_double_clic_sur_la_case_une_seule_bascule(page, qapp):
    p = page
    double_clic(qapp, p.tableau, point_case(p, 4))
    assert list(p.coches) == [CARTABLE]


def test_case_refusee_si_ouverte_ailleurs_R1(page):
    """3.4 : une discussion lancée sur le serveur (même en erreur) se coche pour l'arrêter ; « ailleurs » jamais."""
    p = page
    clic(p, point_case(p, 2), 2000)
    assert p.coches == {} and "ni lançable ni arrêtable" in p.t_message.text()


def test_dix_au_plus(qapp):
    faux = FJ.FauxClaude()
    disc = faux.rep["projets"][1]["discussions"]
    for i in range(20, 32):
        disc.append(FJ.disc(i, f"Orbit essai {i}", jours=20))
    p = creer(qapp, faux)
    try:
        for i in range(20, 32):
            p.cocher(FJ.uuid(i))
        assert len(p.coches) == 10 and "10 discussions au plus" in p.t_message.text()
    finally:
        fermer(qapp, p)


# ------------------------------------------------------------------ lancer (R1, R3, double-clic)
def test_lancer_double_clic_une_demande_resultats_sur_les_lignes(page, qapp):
    p = page
    for s in (CARTABLE, CLOUD, FAMILLE):
        assert p.cocher(s)
    double_clic_bouton(qapp, p, p.b_action)
    assert attendre(qapp, lambda: not p.acces.en_vol("claude_lancer"), 5)
    posts = [c for c in p.faux.posts if c[0] == "/v3/claude/lancer"]
    assert len(posts) == 1 and posts[0][1] == {"sessions": [CARTABLE, CLOUD, FAMILLE]}
    assert "2 lancées" in p.t_message.text() and "1 échec" in p.t_message.text()
    assert texte_rc(p, 6).startswith("échec : journal")                       # R3 : raison sur la ligne
    assert p.coches == {} and not p.b_action.isEnabled()                     # tout décoché : le 2e clic tombe à vide
    relire(qapp, p)
    assert texte_rc(p, 4) == "sur serveur" and texte_rc(p, 5) == "sur serveur"
    assert texte_rc(p, 6).startswith("échec")                                # un échec reste jusqu'à l'action suivante


def test_deja_lancee_montree(page, qapp):
    """Lancée ailleurs entre le relevé et le clic : le relais répond « déjà lancée », la ligne le dit."""
    p = page
    p.cocher(CARTABLE)
    p.faux._disc(CARTABLE)["lancee"] = {"ou": "ailleurs"}
    p.lancer()
    assert attendre(qapp, lambda: not p.acces.en_vol("claude_lancer"), 5)
    assert "1 déjà lancée" in p.t_message.text()
    assert p.coches == {}


def test_relais_injoignable_puis_relance_sans_doublon(page, qapp):
    p = page
    vrai = p.faux

    def panne(*a):
        raise client.ErreurRelais("hors_ligne", "Relais injoignable.")
    p.acces._faire = panne
    p.cocher(CARTABLE)
    p.lancer()
    assert attendre(qapp, lambda: not p.acces.en_vol("claude_lancer"), 5)
    assert "injoignable" in p.t_message.text() and p.coches == {}
    assert texte_rc(p, 4) == "échec : relais injoignable"
    # le lancement était en fait passé (réseau lent) : la relance donne « déjà lancée », jamais un doublon
    vrai._disc(CARTABLE)["lancee"] = None      # relevé pas encore à jour : la case reste cochable (recocher)
    p.acces._faire = vrai
    assert p.cocher(CARTABLE)
    vrai._disc(CARTABLE)["lancee"] = FJ.serveur(4)
    p.lancer()
    assert attendre(qapp, lambda: not p.acces.en_vol("claude_lancer"), 5)
    assert "déjà lancée" in p.t_message.text()


def test_lancer_grise_si_le_relais_refuse(qapp):
    faux = FJ.FauxClaude()
    faux.rep["lancer"] = {"permis": False, "raison": "tmux absent sur le serveur"}
    faux.rep["supprimer"] = {"permis": False, "raison": "corbeille indisponible"}     # 3.4
    p = creer(qapp, faux)
    try:
        assert not p.cocher(CARTABLE) and "tmux absent" in p.t_message.text()
        assert not p.b_action.isEnabled() and "tmux absent" in p.b_action.toolTip()
    finally:
        fermer(qapp, p)


# ------------------------------------------------------------------ arrêter (R2, R4)
def test_arreter_confirmation_dans_une_autre_place(page, qapp):
    p = page
    m = p.menu_discussion(cle(1))
    arreter = [a for a in m.actions() if a.text() == "Arrêter…"][0]
    assert arreter.isEnabled()
    arreter.trigger()
    m.close()
    assert p.arret_arme == [SERVEUR] and not [c for c in p.faux.posts if "arreter" in c[0]]      # R2
    assert p.b_confirmer.isVisible() and not p.b_action.isEnabled()
    # « Confirmer » n'est pas sur le tableau (où était le menu de la ligne)
    hg = p.b_confirmer.mapTo(p, QPoint(0, 0))
    assert hg.y() + p.b_confirmer.height() <= p.tableau.mapTo(p, QPoint(0, 0)).y()
    double_clic_bouton(qapp, p, p.b_confirmer)
    assert attendre(qapp, lambda: not p.acces.en_vol("claude_serie"), 5)
    posts = [c for c in p.faux.posts if "arreter" in c[0]]
    assert posts == [("/v3/claude/arreter", {"session": SERVEUR, "confirme": True})]
    assert "arrêtée" in p.t_message.text() and texte_rc(p, 1) in ("arrêt fait", "arrêtée")
    relire(qapp, p)
    assert texte_rc(p, 1) == "arrêtée"


def test_arreter_refuse_ouverte_ailleurs_R4(page, qapp):
    p = page
    m = p.menu_discussion(cle(2))
    assert not [a for a in m.actions() if a.text() == "Arrêter…"][0].isEnabled()
    assert not [a for a in m.actions() if a.text() == "Ouvrir dans le Terminal"][0].isEnabled()
    m.close()
    assert p.demander_arret(cle(2)) is False and "pas arrêtable d'ici" in p.t_message.text()
    assert p.demander_arret(cle(4)) is False and "Pas lancée par le serveur" in p.t_message.text()
    assert not [c for c in p.faux.posts if "arreter" in c[0]]


def test_confirmation_oubliee_echap_et_onglet_quitte(page, qapp):
    p = page
    p.demander_arret(cle(1))
    assert p.annuler_confirmation() is True and p.arret_arme is None and not p.b_confirmer.isVisible()
    p.demander_arret(cle(1))
    p.hide()
    assert p.arret_arme is None
    p.show()
    p.confirmer_arret()
    assert not [c for c in p.faux.posts if "arreter" in c[0]]


# ------------------------------------------------------------------ épingle, terminal
def test_toujours_au_demarrage(page, qapp):
    p = page
    m = p.menu_discussion(cle(4))
    a = [a for a in m.actions() if a.text() == "Toujours au démarrage"][0]
    assert a.isCheckable() and a.isChecked()
    a.trigger()
    m.close()
    assert attendre(qapp, lambda: not p.acces.en_vol("claude_epingler"), 5)
    assert ("/v3/claude/epingler", {"session": CARTABLE, "epinglee": False}) in p.faux.posts
    assert not p.tableau.ligne(cle(4))["rc"]["epingle"] and "ne sera plus lancée" in p.t_message.text()
    relire(qapp, p)
    assert not p.tableau.ligne(cle(4))["rc"]["epingle"]


def test_epingles_au_maximum(qapp):
    faux = FJ.FauxClaude()
    faux.rep["epinglees_max"] = 2                         # 2 déjà épinglées dans les données fictives
    p = creer(qapp, faux)
    try:
        m = p.menu_discussion(cle(5))
        a = [a for a in m.actions() if a.text() == "Toujours au démarrage"][0]
        assert not a.isEnabled() and "2 discussions épinglées au plus" in a.toolTip()
        m.close()
        assert p.basculer_epingle(cle(4)) is not None          # retirer reste possible
    finally:
        fermer(qapp, p)


def test_ouvrir_dans_le_terminal(page):
    p = page
    recus = []
    p.ouvrir_terminal.connect(lambda n, t: recus.append((n, t)))
    assert p.ouvrir_dans_terminal(cle(1)) is True
    assert recus == [(FJ.PREFIXE + SERVEUR[:8], "claude serveur")]
    assert p.ouvrir_dans_terminal(cle(4)) is False and len(recus) == 1


def test_menu_s_ouvre_sous_la_ligne_jamais_sous_le_curseur(page, qapp):
    p = page
    pos = point_menu(p, 4)
    clic(p, pos, 1000)
    m = p._menu
    assert m is not None and m.isVisible()
    bas_ligne = p.tableau.mapToGlobal(QPoint(0, int(p.tableau.y_de(index(p, 4)) + p.tableau.h_ligne))).y()
    assert m.geometry().top() >= bas_ligne
    assert not m.geometry().contains(p.tableau.mapToGlobal(pos.toPoint()))
    assert [a.text() for a in m.actions() if not a.isSeparator()][0] == "cartable : version installée"
    assert not m.actions()[0].isEnabled()                     # 1re ligne du menu : le titre, sans action
    m.close()


# ------------------------------------------------------------------ relais ancien
def test_relais_ancien_tout_grise_avec_la_raison(qapp):
    p = creer(qapp, FJ.FauxClaude(ancien=True))
    try:
        assert texte_rc(p, 4) == "—"
        assert not p.cocher(CARTABLE) and "relais à mettre à jour" in p.t_message.text()
        assert not p.b_action.isEnabled() and "relais à mettre à jour" in p.b_action.toolTip()
        m = p.menu_discussion(cle(1))
        assert not any(a.isEnabled() for a in m.actions() if not a.isSeparator())
        m.close()
    finally:
        fermer(qapp, p)


def test_route_404_passe_en_relais_ancien(page, qapp):
    p = page
    p.cocher(CARTABLE)
    p.faux.ancien = True
    p.lancer()
    assert attendre(qapp, lambda: not p.acces.en_vol("claude_lancer"), 5)
    assert p.routes_absentes and not p.b_action.isEnabled() and p.coches == {}


# ------------------------------------------------------------------ rien ne bouge
@pytest.mark.parametrize("th", ["pale", "vif"])
@pytest.mark.parametrize("largeur", [904, 1310])
def test_rien_ne_bouge_sous_la_souris(qapp, th, largeur):
    """Colonne Remote Control et barre d'actions à la même place (repère de la PAGE) quand on coche, lance, arme un
    arrêt ; le bouton Lancer garde sa largeur."""
    p = creer(qapp, FJ.FauxClaude(), th, largeur)
    try:
        def geo():
            col = p._colonne_rc.colonne()
            return (col, p.tableau.mapTo(p, QPoint(0, 0)), p.b_action.mapTo(p, QPoint(0, 0)), p.b_action.width(),
                    p.b_confirmer.mapTo(p, QPoint(0, 0)), p.actions.height(), p._colonne_rc.zones(index(p, 4)))
        attendre(qapp, lambda: False, .5)          # mise en page posée (les cartes la reposent en différé)
        avant = geo()
        assert avant[0] is not None
        p.cocher(CARTABLE)
        qapp.processEvents()
        assert geo() == avant
        p.demander_arret(cle(1))
        qapp.processEvents()
        assert geo() == avant
        p.annuler_confirmation()
        p.lancer()
        attendre(qapp, lambda: not p.acces.en_vol("claude_lancer"), 5)
        qapp.processEvents()
        assert geo() == avant
        assert not p.t_message.coupe or p.t_message.toolTip()
    finally:
        fermer(qapp, p)
