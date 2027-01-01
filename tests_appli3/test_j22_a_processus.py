"""J22 lot A, point 2 (Louis, 01/01/2027) : dans l'onglet Processus, d'abord tout ce qu'il PEUT arrêter ; ceux qu'on
ne peut pas arrêter (root, session Claude principale, sites, services protégés…) tout en bas, sous un intitulé.

Règles contrôlées (docstring de page_processus.py, règle 6) :
  - arrêtables d'abord, dans l'ordre de la règle commune (CPU décroissant ici), puis l'intitulé, puis les autres ;
  - source : champ `arretable` du relais (lot S2) ; sans lui (ancien relais) repli prudent ;
  - l'intitulé ne se choisit jamais (clic, double-clic, flèches du clavier) et ne compte pas comme un processus ;
  - un relevé gelé (souris dessus) ne déplace rien, l'intitulé compris.
Le premier test échoue sur l'ancien code (ordre purement par CPU : « claude », protégé, en tête).
"""
import pytest
from PySide6.QtCore import QEvent, QPointF, Qt
from PySide6.QtGui import QEnterEvent, QMouseEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

import faux_j22a as F
from conftest import attendre
from app3 import page_processus as PP
from app3 import requetes
from app3.etat import Etat
from app3.ui import theme


@pytest.fixture(params=["pale", "vif"])
def page(qapp, request):
    theme.appliquer(qapp, request.param)
    faux = F.FauxRelais()
    acces = requetes.Acces(lambda: ("127.0.0.1:1", "jeton-de-test"), faire_=faux)
    p = PP.PageProcessus(Etat(), {}, acces=acces, horloge=lambda: F.T0)
    p.resize(1300, 700)
    p.faux = faux
    yield p
    p.hide()
    p.deleteLater()
    theme.appliquer(qapp, "pale")


def montrer(qapp, page):
    page.show()
    assert attendre(qapp, lambda: page.releve is not None and not page.acces.en_vol("liste"), 5)
    qapp.processEvents()


def noms(page):
    return [(l["cellules"]["nom"], l["cellules"].get("pid")) for l in page.tableau.lignes]


def test_arretables_d_abord_puis_intitule_puis_les_autres(qapp, page):
    montrer(qapp, page)
    lignes = list(page.tableau.lignes)
    i = next(k for k, l in enumerate(lignes) if l.get("intitule"))
    avant = [l["cellules"]["pid"] for l in lignes[:i]]
    apres = [l["cellules"]["pid"] for l in lignes[i + 1:]]
    assert avant == ["4188", "4190", "5001", "1310", "5002"], "arrêtables, par CPU décroissant"
    assert apres == ["4101", "1201", "1202", "1300"], "protégés ensuite (claude principal, sites, relais)"
    assert lignes[i]["cellules"]["nom"] == PP.TEXTE_INTITULE
    assert "9 processus" in page.statut.text(), "l'intitulé n'est pas compté comme un processus"


def test_repli_sans_champ_arretable_ancien_relais(qapp, page):
    page.faux.sans_s = True
    montrer(qapp, page)
    lignes = list(page.tableau.lignes)
    i = next(k for k, l in enumerate(lignes) if l.get("intitule"))
    avant = {l["cellules"]["pid"] for l in lignes[:i]}
    apres = {l["cellules"]["pid"] for l in lignes[i + 1:]}
    assert {"1201", "1202", "1300", "1310"} <= apres, "sites et services : non arrêtables par prudence"
    assert {"4101", "4188", "4190", "5001", "5002"} <= avant


def test_vue_root_sans_intitule_et_toute_non_arretable(qapp, page):
    montrer(qapp, page)
    page.sous.choisir("root")
    qapp.processEvents()
    assert not any(l.get("intitule") for l in page.tableau.lignes)
    assert {l["cellules"]["nom"] for l in page.tableau.lignes} == {"tailscaled", "systemd", "sshd"}


def _clic(w, y, double=False):
    pos = QPointF(40, y)
    for typ in ((QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonRelease) if not double else
                (QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonRelease, QEvent.Type.MouseButtonPress,
                 QEvent.Type.MouseButtonDblClick, QEvent.Type.MouseButtonRelease)):
        QApplication.sendEvent(w, QMouseEvent(typ, pos, w.mapToGlobal(pos), Qt.MouseButton.LeftButton,
                                              Qt.MouseButton.LeftButton if typ != QEvent.Type.MouseButtonRelease
                                              else Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier))
        qapp = QApplication.instance()
        qapp.processEvents()


def test_intitule_ni_clic_ni_double_clic_ni_clavier(qapp, page):
    montrer(qapp, page)
    t = page.tableau
    i = next(k for k, l in enumerate(t.lignes) if l.get("intitule"))
    y = t.y_de(i) + t.h_ligne / 2
    _clic(t, y)
    assert page.selection is None and t.selection is None, "clic sur l'intitulé : rien de choisi"
    _clic(t, y, double=True)
    assert page.selection is None and t.selection is None
    # survol : pas de surbrillance sur l'intitulé
    QApplication.sendEvent(t, QMouseEvent(QEvent.Type.MouseMove, QPointF(40, y), t.mapToGlobal(QPointF(40, y)),
                                          Qt.MouseButton.NoButton, Qt.MouseButton.NoButton,
                                          Qt.KeyboardModifier.NoModifier))
    assert t.survol == -1
    # clavier : de la dernière ligne arrêtable, « bas » saute l'intitulé ; « haut » revient par-dessus
    t.choisir(t.lignes[i - 1]["cle"])
    QTest.keyClick(t, Qt.Key.Key_Down)
    assert page.selection == t.lignes[i + 1]["cle"]
    QTest.keyClick(t, Qt.Key.Key_Up)
    assert page.selection == t.lignes[i - 1]["cle"]


def test_releve_gele_rien_ne_bouge_intitule_compris(qapp, page):
    montrer(qapp, page)
    t = page.tableau
    avant = noms(page)
    QApplication.sendEvent(t, QEnterEvent(QPointF(5, 40), QPointF(5, 40), QPointF(5, 40)))
    assert page.gele()
    # le processus « pytest » monte à 90 % : gelé, il ne bouge pas
    vieux = F.processus

    def nouveaux(sans_s=False):
        liste = vieux(sans_s)
        for p in liste:
            if p["pid"] == 5001:
                p["cpu"] = 90.0
        return liste
    F.processus = nouveaux
    try:
        n = page.nb_releves
        page.demander_liste()
        assert attendre(qapp, lambda: page.nb_releves > n, 5)
        assert noms(page) == avant
        QApplication.sendEvent(t, QEvent(QEvent.Type.Leave))
        n = page.nb_releves
        page.demander_liste()
        assert attendre(qapp, lambda: page.nb_releves > n, 5)
        assert noms(page)[0] == ("pytest", "5001"), "souris sortie : reclassé, le pic en tête de SON groupe"
    finally:
        F.processus = vieux
