"""3.4 (01/01/2027, Louis) : onglet Claude : bouton d'action qui suit la sélection, confirmation (arrêt, suppression)
dans un bandeau teinté danger juste à côté du bouton, suppression vers une corbeille restaurable.

Règles contrôlées : un seul bouton d'action à place et largeur fixes (texte et style selon les cases) ; une case dont
l'état change au relevé est décochée ; « Confirmer … » PLEIN rouge, juste à droite, jamais sous le curseur du clic qui
l'ouvre ; double-clic = une seule série ; N discussions = N demandes l'une après l'autre, résultat sur chaque ligne ;
textes jamais coupés à 904 et 1310 px, pâle et vif ; relais sans les routes : grisé avec la raison.
Échouent sur l'ancien code (archive/j34_20270101/page_claude.py) : pas de b_action, lancées non cochables, pas de
bandeau, pas de suppression."""
import pytest
from PySide6.QtCore import QPoint
from PySide6.QtGui import QFontMetrics

from conftest import attendre
import faux_j23 as FJ
from test_j23_claude import cle, creer, double_clic_bouton, fermer, relire, texte_rc
from app3 import page_claude as PC
from app3.ui import cartes, theme

SERVEUR, MORT, CARTABLE, CLOUD, FAMILLE = FJ.uuid(1), FJ.uuid(3), FJ.uuid(4), FJ.uuid(5), FJ.uuid(6)


@pytest.fixture
def page(qapp):
    p = creer(qapp, FJ.FauxClaude())
    attendre(qapp, lambda: p.corbeille is not None, 3)
    yield p
    fermer(qapp, p)


def entier(b):
    """Le texte du bouton tient dans sa largeur fixe (jamais coupé)."""
    return QFontMetrics(b.font()).horizontalAdvance(b.text()) + cartes.bords_bouton(b) <= b.width()


def posts(p, mot):
    return [c for c in p.faux.posts if c[0].endswith(mot)]


def fini(qapp, p):
    return attendre(qapp, lambda: p.serie is None and not p.acces.en_vol("claude_serie"), 5)


# ------------------------------------------------------------------ bouton qui suit la sélection
def test_bouton_suit_la_selection(page, qapp):
    p = page
    b = p.b_action
    largeur = b.width()
    assert b.texte == "Cocher des discussions" and not b.isEnabled()
    p.cocher(CARTABLE)
    p.cocher(CLOUD)
    assert b.texte == "Lancer en Remote Control (2)" and b.property("genre") == "primaire" and b.isEnabled()
    assert p.b_supprimer.isEnabled() and p.b_supprimer.texte == "Supprimer (2)"
    p.coches.clear()
    assert p.cocher(SERVEUR) and p.cocher(MORT)             # lancées (même en erreur) : cochables pour arrêter
    p._montrer_actions()
    assert b.texte == "Arrêter (2)" and b.property("genre") == "danger" and b.isEnabled()
    assert not p.b_supprimer.isEnabled() and "arrêtées" in p.b_supprimer.toolTip()
    p.cocher(CARTABLE)
    assert b.texte == "Sélection mixte" and not b.isEnabled() and "même état" in b.toolTip()
    assert "même état" in p.t_message.text()
    assert b.width() == largeur                              # place et largeur fixes


def test_etat_change_au_releve_case_decochee(page, qapp):
    p = page
    p.cocher(CARTABLE)
    p.faux._disc(CARTABLE)["lancee"] = FJ.serveur(4)        # lancée ailleurs entre-temps (reprise…)
    relire(qapp, p)
    assert p.coches == {} and p.b_action.texte == "Cocher des discussions"
    assert "changé d'état" in p.t_message.text()


# ------------------------------------------------------------------ confirmation de l'arrêt
def test_arreter_bandeau_a_cote_du_bouton_et_serie(page, qapp):
    p = page
    p.cocher(SERVEUR)
    p.cocher(MORT)
    centre = p.b_action.mapTo(p, QPoint(p.b_action.width() // 2, p.b_action.height() // 2))
    double_clic_bouton(qapp, p, p.b_action)                  # le 2e clic ne valide jamais
    assert p.confirmation == {"action": "arreter", "sessions": [SERVEUR, MORT]} and not posts(p, "arreter")
    assert p.actions.danger and p.b_confirmer.isVisible() and p.b_confirmer.texte == "Confirmer l'arrêt"
    assert "Arrêter 2 discussions sur le serveur ?" in p.t_message.text()
    # juste à droite du bouton d'action, même rangée, jamais sous le curseur
    hg_a, hg_c = p.b_action.mapTo(p, QPoint(0, 0)), p.b_confirmer.mapTo(p, QPoint(0, 0))
    assert hg_c.y() == hg_a.y() and 0 < hg_c.x() - (hg_a.x() + p.b_action.width()) < p.b_supprimer.width() + 30
    assert not p.b_confirmer.geometry().contains(p.b_confirmer.parentWidget().mapFrom(p, centre))
    assert not p.b_action.isEnabled() and p.b_action.texte == "Arrêter (2)"
    double_clic_bouton(qapp, p, p.b_confirmer, 40000)
    assert fini(qapp, p)
    assert posts(p, "arreter") == [("/v3/claude/arreter", {"session": SERVEUR, "confirme": True}),
                                   ("/v3/claude/arreter", {"session": MORT, "confirme": True})]
    assert "2 arrêtées" in p.t_message.text() and not p.actions.danger
    assert texte_rc(p, 1) in ("arrêt fait", "arrêtée") and texte_rc(p, 3) in ("arrêt fait", "arrêtée")


def test_confirmer_est_plein_et_visible(page, qapp):
    """« Confirmer l'arrêt » est un bouton PLEIN rouge (fond = couleur danger), le bandeau est teinté."""
    for th in ("pale", "vif"):
        theme.appliquer(qapp, th)
        p = page
        p.demander_arret(cle(1))
        qapp.processEvents()
        img = p.b_confirmer.grab().toImage()
        px = img.pixelColor(6, img.height() // 2)
        attendu = theme.c("danger" if th == "vif" else "danger_txt")
        assert abs(px.red() - attendu.red()) + abs(px.green() - attendu.green()) + abs(px.blue() - attendu.blue()) < 60
        fond = p.actions.grab().toImage().pixelColor(theme.m("page_cote") - 5, 20)
        assert fond.red() > fond.blue() or th == "vif"       # teinte rouge du bandeau (pâle)
        assert p.annuler_confirmation()


def test_confirmation_oubliee_6s_et_cible_changee(page, qapp):
    p = page
    p.demander_arret(cle(1))
    p._t_conf.timeout.emit()
    assert p.confirmation is None and not p.b_confirmer.isVisible()
    p.demander_arret(cle(1))
    p.faux._disc(SERVEUR)["lancee"] = None                  # arrêtée ailleurs pendant la question
    relire(qapp, p)
    assert p.confirmation is None
    p.confirmer()
    assert not posts(p, "arreter")


# ------------------------------------------------------------------ suppression et corbeille
def test_supprimer_menu_grise_avec_la_raison(page):
    p = page
    for n, mot in ((1, "arrêter d'abord"), (2, "ailleurs"), (3, "arrêter d'abord")):
        m = p.menu_discussion(cle(n))
        a = [a for a in m.actions() if a.text() == "Supprimer…"][0]
        assert not a.isEnabled() and mot in a.toolTip()
        m.close()
    m = p.menu_discussion(cle(4))
    assert [a for a in m.actions() if a.text() == "Supprimer…"][0].isEnabled()
    m.close()


def test_supprimer_serie_puis_corbeille_et_restaurer(page, qapp):
    p = page
    assert p.b_corbeille.texte == "Corbeille (1)"
    p.cocher(CARTABLE)
    p.cocher(CLOUD)
    double_clic_bouton(qapp, p, p.b_supprimer)
    assert p.confirmation["action"] == "supprimer" and p.b_confirmer.texte == "Confirmer la suppression"
    assert "Supprimer 2 discussions ? Elles vont dans la corbeille de l'onglet, restaurables." == p.t_message.text()
    hg_s, hg_c = p.b_supprimer.mapTo(p, QPoint(0, 0)), p.b_confirmer.mapTo(p, QPoint(0, 0))
    assert hg_c.y() == hg_s.y() and hg_c.x() > hg_s.x() + p.b_supprimer.width()
    double_clic_bouton(qapp, p, p.b_confirmer, 40000)
    assert fini(qapp, p)
    assert [c[1]["session"] for c in posts(p, "supprimer")] == [CARTABLE, CLOUD]
    assert "2 supprimées" in p.t_message.text()
    assert attendre(qapp, lambda: p.b_corbeille.texte == "Corbeille (3)", 3)
    m = p.ouvrir_corbeille()
    assert m is not None and len(m.lignes) == 3
    assert m.geometry().top() >= p.b_corbeille.mapToGlobal(QPoint(0, p.b_corbeille.height())).y()
    etat, b = m.lignes[CARTABLE]
    double_clic_bouton(qapp, m, b, 60000)
    assert attendre(qapp, lambda: not p.acces.en_vol("claude_restaurer"), 3)
    assert len(posts(p, "restaurer")) == 1 and etat.text() == "restaurée" and not b.isEnabled()
    assert len(m.lignes) == 3                               # panneau figé : rien ne remonte sous la souris
    m.close()
    assert attendre(qapp, lambda: p.b_corbeille.texte == "Corbeille (2)", 3)


def test_supprimer_refus_409_sur_la_ligne(page, qapp):
    p = page
    p.cocher(CARTABLE)
    p.faux._disc(CARTABLE)["vivante"] = True                # rouverte entre-temps (relevé pas encore vu)
    p.armer_suppression()
    p.confirmer()
    assert fini(qapp, p)
    assert texte_rc(p, 4).startswith("échec : discussion vivante") and "1 échec" in p.t_message.text()


def test_relais_sans_suppression_grise_avec_la_raison(qapp):
    faux = FJ.FauxClaude()
    faux.suppr_ancien = True
    p = creer(qapp, faux)
    try:
        assert attendre(qapp, lambda: p.corbeille_erreur is not None, 3)
        assert not p.b_corbeille.isEnabled() and "relais à mettre à jour" in p.b_corbeille.toolTip()
        p.cocher(CARTABLE)
        assert p.b_action.isEnabled()                        # lancer reste possible
        assert not p.b_supprimer.isEnabled() and "relais à mettre à jour" in p.b_supprimer.toolTip()
        m = p.menu_discussion(cle(4))
        a = [a for a in m.actions() if a.text() == "Supprimer…"][0]
        assert not a.isEnabled() and "relais à mettre à jour" in a.toolTip()
        m.close()
    finally:
        fermer(qapp, p)


# ------------------------------------------------------------------ rien ne bouge, textes entiers
@pytest.mark.parametrize("th", ["pale", "vif"])
@pytest.mark.parametrize("largeur", [904, 1310])
def test_rien_ne_bouge_textes_entiers(qapp, th, largeur):
    p = creer(qapp, FJ.FauxClaude(), th, largeur)
    try:
        attendre(qapp, lambda: False, .5)

        def geo():
            return tuple((w.mapTo(p, QPoint(0, 0)), w.width()) for w in
                         (p.b_action, p.b_supprimer, p.b_confirmer, p.b_annuler, p.t_message, p.tableau)) \
                + (p.actions.height(),)
        avant = geo()
        vus = []

        def controle():
            qapp.processEvents()
            assert geo() == avant
            assert not p.t_message.coupe, p.t_message.text()
            for b in (p.b_action, p.b_supprimer, p.b_confirmer, p.b_annuler, p.b_corbeille):
                assert entier(b), b.text()
            vus.append(p.b_action.texte)
        p.cocher(CARTABLE)
        p.cocher(CLOUD)
        controle()
        p.armer_suppression()
        controle()
        p.annuler_confirmation()
        p.coches.clear()
        p.cocher(SERVEUR)
        p.cocher(MORT)
        controle()
        p.armer_arret()
        controle()
        p.annuler_confirmation()
        p.cocher(CARTABLE)
        controle()
        for t in PC.TEXTES_ACTION:
            p.b_action.definir_texte(t)
            assert entier(p.b_action), t
        assert "Sélection mixte" in vus and "Arrêter (2)" in vus
    finally:
        fermer(qapp, p)


def test_3_5_menu_d_une_discussion_supprimee_dit_pourquoi_tout_est_grise(page, qapp):
    """3.5 (Louis, 02/01/2027 : « le clic droit n'est pas fonctionnel ») : le menu d'une discussion mise à la corbeille
    était entièrement gris, sans raison visible. Sa tête le dit maintenant ; toutes les actions restent grisées."""
    p = page
    p.cocher(CARTABLE)
    p.armer_suppression()
    p.confirmer()
    assert fini(qapp, p)
    relire(qapp, p)
    assert attendre(qapp, lambda: p.b_corbeille.texte.startswith("Corbeille (2)"), 3)
    m = p.menu_discussion(cle(4))
    acts = [a for a in m.actions() if not a.isSeparator()]
    assert "dans la corbeille" in acts[0].text() and not acts[0].isEnabled()
    assert not any(a.isEnabled() for a in acts[1:])
    m.close()


def test_3_5_menus_lisibles_dans_les_deux_themes(qapp):
    """Les menus suivent le thème (fond, texte, grisé, survol) : plus de texte sombre sur le fond noir de Windows."""
    for th in ("pale", "vif"):
        theme.appliquer(qapp, th)
        f = qapp.styleSheet()
        for sel in ("QMenu {", "QMenu::item:selected", "QMenu::item:disabled", "QMenu::separator"):
            assert sel in f, (th, sel)
    theme.appliquer(qapp, "pale")
