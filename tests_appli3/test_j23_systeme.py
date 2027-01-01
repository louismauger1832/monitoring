"""J23 lot A (01/01/2027, choix de Louis) : Système : le nombre de paquets est juste. R5 : un « 0 » ne s'affiche jamais
sans sa fraîcheur ; listes apt de plus de 36 h (ou âge inconnu) -> « à vérifier », jamais « 0 ». Bouton « Vérifier
maintenant » (apt-get update seul) : un clic = une demande, suivi jusqu'à la FIN de la vérification (bloc « verifier »
du relais, pas la date des listes qui change dès le début), grisé avec la raison sans le mot « verifier ».

Faux transport (tests_appli3/faux_j23.py, formes du lot S) ; aucun réseau. Les tests échouent sur l'ancien code
(archive/j23_lotA_20270101/page_systeme.py) : « 0 paquet · système à jour » avec des listes de 50 h, pas de bouton."""
import pytest
from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import QApplication, QWidget

from conftest import attendre
import faux_j23 as FJ
from app3 import requetes
from app3 import page_systeme as PS
from app3.ui import theme


def page(qapp, faux, vue="maintenance", th="pale", largeur=1300):
    theme.appliquer(qapp, th)
    p = PS.PageSysteme(acces=requetes.Acces(lambda: ("x", "jeton-de-test"), faire_=faux))
    p.resize(largeur, 700)
    p.show()
    p.montrer(vue)
    v = p.vues[vue]
    assert attendre(qapp, lambda: v.rep is not None, 5)
    for _ in range(3):
        qapp.processEvents()
    return p, v


def fermer(qapp, p):
    p.hide()
    p.acces.arreter()
    p.deleteLater()
    qapp.processEvents()
    theme.appliquer(qapp, "pale")


def sonde_double_clic(qapp, racine, widget):
    """press, release, 120 ms, press, dblclick, release, envoyés au widget sous la souris (childAt)."""
    centre = widget.mapTo(racine, QPoint(widget.width() // 2, widget.height() // 2))
    cible = racine.childAt(centre) or racine
    pos = QPointF(cible.mapFrom(racine, centre))
    for genre, t in ((QEvent.Type.MouseButtonPress, 0), (QEvent.Type.MouseButtonRelease, 40),
                     (QEvent.Type.MouseButtonPress, 160), (QEvent.Type.MouseButtonDblClick, 160),
                     (QEvent.Type.MouseButtonRelease, 200)):
        if t == 160 and genre == QEvent.Type.MouseButtonPress:
            attendre(qapp, lambda: False, .12)
        ev = QMouseEvent(genre, pos, cible.mapToGlobal(pos), Qt.MouseButton.LeftButton,
                         Qt.MouseButton.NoButton if genre == QEvent.Type.MouseButtonRelease else Qt.MouseButton.LeftButton,
                         Qt.KeyboardModifier.NoModifier)
        ev.setTimestamp(10000 + t)
        QApplication.sendEvent(cible, ev)
        qapp.processEvents()


# ------------------------------------------------------------------ R5, fonctions pures
def test_R5_zero_jamais_sans_fraicheur():
    v, u, d, ton = PS.chiffre_paquets(FJ.majsys(0, 50.0))
    assert (v, u) == ("?", "à vérifier") and ton == "attention"
    assert PS.fraicheur_txt(FJ.majsys(0, 50.0)) == "Liste vérifiée il y a 2 j 2 h"
    v, u, d, ton = PS.chiffre_paquets(FJ.majsys(0, 2.0))
    assert v == "0" and "système à jour" in d and PS.fraicheur_txt(FJ.majsys(0, 2.0)).startswith("Liste vérifiée il y a 2 h")
    v, u, d, ton = PS.chiffre_paquets(FJ.majsys(0, None, a_verifier=None))      # âge inconnu
    assert (v, u) == ("?", "à vérifier") and "inconnue" in PS.fraicheur_txt(FJ.majsys(0, None, a_verifier=None))
    v, u, d, ton = PS.chiffre_paquets(FJ.majsys(2, 50.0))
    assert v == "2" and "au moins" in d and "à vérifier" in d
    # le relais décide (lot S) : a_verifier prime sur le calcul de l'appli
    assert PS.chiffre_paquets(FJ.majsys(0, 50.0, a_verifier=False))[0] == "0"
    assert PS.chiffre_paquets(FJ.majsys(0, 1.0, a_verifier=True))[1] == "à vérifier"
    # sans a_verifier (relais d'avant J23) : calcul à 36 h
    assert PS.chiffre_paquets(FJ.majsys(0, 35.0, a_verifier=None))[0] == "0"
    assert PS.chiffre_paquets(FJ.majsys(0, 37.0, a_verifier=None))[1] == "à vérifier"


@pytest.mark.parametrize("vue", ["etat", "maintenance"])
def test_R5_les_deux_vues_disent_a_verifier(qapp, vue):
    f = FJ.FauxSysteme(nb=0, age_h=50.0)
    p, v = page(qapp, f, vue)
    try:
        carte = v.c_maj if vue == "etat" else v.c_paquets
        assert carte.chiffre.valeur != "0"
        assert carte.chiffre.unite == "à vérifier"
        lignes = [w.text() for w in v.maj_lignes] if vue == "etat" else [v.t_paq_vu.text()]
        assert any(t.startswith("Liste vérifiée il y a") for t in lignes)        # R5 : fraîcheur dans la carte
        if vue == "maintenance":
            assert "(0 paquet)" not in v.b_maj.texte
            assert "dernière mise à jour" in v.t_paq_vu.text()
        else:
            assert "liste trop vieille" in carte.detail.text()
    finally:
        fermer(qapp, p)


def test_listes_fraiches_zero_avec_sa_fraicheur(qapp):
    f = FJ.FauxSysteme(nb=0, age_h=3.0)
    p, v = page(qapp, f, "etat")
    try:
        assert v.c_maj.chiffre.valeur == "0" and any(w.text().startswith("Liste vérifiée il y a 3 h") for w in v.maj_lignes)
    finally:
        fermer(qapp, p)


# ------------------------------------------------------------------ Vérifier maintenant
def test_verifier_un_clic_une_demande_suivie_jusqu_a_la_fin(qapp):
    """Double-clic sur « Vérifier maintenant » : UNE demande {"confirme": true} ; pendant la vérification (listes déjà
    datées de maintenant, nombre encore ancien) : pas de « Vérifié » ; à la fin : « Vérifié à HH:MM : 3 paquets »."""
    f = FJ.FauxSysteme(nb=0, age_h=50.0)
    f.lectures_en_cours = 2
    p, v = page(qapp, f)
    try:
        assert v.b_verifier.isEnabled() and v.b_verifier.texte == "Vérifier maintenant"
        sonde_double_clic(qapp, p, v.b_verifier)
        assert attendre(qapp, lambda: v.suivi_verif is not None, 5)
        assert [c for c, _ in f.posts] == ["/v3/systeme/verifier"] and f.posts[0][1] == {"confirme": True}
        assert not v.b_verifier.isEnabled() and v.b_verifier.texte == "Vérification…"
        assert not v.b_maj.isEnabled()                         # même unité : rien d'autre pendant la vérification
        # 1re relecture : en cours (listes neuves mais nombre ancien) -> pas encore « Vérifié »
        v.t_demande = -1e9
        v.tic()
        attendre(qapp, lambda: False, .3)
        assert v.suivi_verif is not None and "Vérifié" not in v.t_verif.text()
        for _ in range(4):
            if v.suivi_verif is None:
                break
            v.t_demande = -1e9
            v.tic()
            attendre(qapp, lambda: v.suivi_verif is None, 2)
        assert v.suivi_verif is None
        assert "Vérifié à" in v.t_verif.text() and "3 paquets à mettre à jour" in v.t_verif.text()
        assert v.c_paquets.chiffre.valeur == "3" and v.b_maj.texte == "Mettre à jour (3 paquets)"
        assert v.b_verifier.isEnabled() and len(f.posts) == 1
    finally:
        fermer(qapp, p)


def test_verifier_en_echec_montre_le_code_et_l_etape(qapp):
    f = FJ.FauxSysteme(nb=0, age_h=50.0)
    f.code_fin_verif = 100
    p, v = page(qapp, f)
    try:
        v.verifier()
        assert attendre(qapp, lambda: v.suivi_verif is not None, 5)
        for _ in range(4):
            v.t_demande = -1e9
            v.tic()
            if attendre(qapp, lambda: v.suivi_verif is None, 2):
                break
        assert "échec" in v.t_verif.text() and "code 100" in v.t_verif.text() and "apt-get update" in v.t_verif.text()
        assert v.t_verif.role == "danger_txt"
    finally:
        fermer(qapp, p)


def test_dernier_resultat_de_verification_affiche(qapp):
    f = FJ.FauxSysteme(nb=0, age_h=3.0)
    f.ar = FJ.actions_root(verif=FJ.bloc_verif(code=100, etape="apt-get update en erreur"))
    p, v = page(qapp, f)
    try:
        assert "Dernière vérification" in v.t_verif.text() and "échec (code 100)" in v.t_verif.text()
    finally:
        fermer(qapp, p)


def test_sans_mot_verifier_grise_avec_la_raison(qapp):
    f = FJ.FauxSysteme(nb=0, age_h=50.0, verifier=False)
    p, v = page(qapp, f)
    try:
        assert not v.b_verifier.isEnabled()
        assert "installer_root.md" in v.b_verifier.toolTip() and "verifier" in v.t_verif.text()
        assert v.verifier() is None and f.posts == []
    finally:
        fermer(qapp, p)


@pytest.mark.parametrize("code", [503, 404])
def test_refus_503_404_grise(qapp, code):
    f = FJ.FauxSysteme(nb=0, age_h=50.0, code_verifier=code)
    p, v = page(qapp, f)
    try:
        v.verifier()
        assert attendre(qapp, lambda: v.verif_refus is not None, 5)
        assert not v.b_verifier.isEnabled() and str(code) in v.t_verif.text()
        v.verifier()
        attendre(qapp, lambda: False, .2)
        assert len(f.posts) == 1
    finally:
        fermer(qapp, p)


def test_verification_en_cours_vue_du_relais(qapp):
    f = FJ.FauxSysteme(nb=0, age_h=50.0)
    f.ar = FJ.actions_root(verif_en_cours=True)
    p, v = page(qapp, f)
    try:
        assert not v.b_verifier.isEnabled() and v.b_verifier.texte == "Vérification…"
        assert "Vérification en cours" in v.t_verif.text()
        assert not v.b_maj.isEnabled()
    finally:
        fermer(qapp, p)


@pytest.mark.parametrize("th", ["pale", "vif"])
@pytest.mark.parametrize("largeur", [904, 1310])
def test_rien_ne_bouge_et_rien_n_est_coupe(qapp, th, largeur):
    """Les boutons gardent place et largeur (repère de la PAGE) entre les états ; aucun texte de la carte coupé."""
    f = FJ.FauxSysteme(nb=0, age_h=50.0)
    f.lectures_en_cours = 1
    p, v = page(qapp, f, th=th, largeur=largeur)
    try:
        def geo():
            return [(b.mapTo(p, QPoint(0, 0)), b.width(), b.height()) for b in (v.b_maj, v.b_verifier)]
        avant = geo()
        assert v.b_verifier.mapTo(p, QPoint(v.b_verifier.width(), 0)).x() <= v.c_paquets.mapTo(
            p, QPoint(v.c_paquets.width(), 0)).x()
        v.verifier()
        attendre(qapp, lambda: v.suivi_verif is not None, 5)
        qapp.processEvents()
        assert geo() == avant
        for _ in range(4):
            v.t_demande = -1e9
            v.tic()
            if attendre(qapp, lambda: v.suivi_verif is None, 2):
                break
        qapp.processEvents()
        assert geo() == avant
        coupes = [w.text() for w in v.c_paquets.findChildren(QWidget) if isinstance(w, PS.TexteBorne) and w.isVisible()
                  and " ".join(" ".join(w.lignes()).split()) != " ".join(w.text().split())]
        assert coupes == []
    finally:
        fermer(qapp, p)
