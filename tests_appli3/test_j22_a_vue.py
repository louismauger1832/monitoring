"""J22 lot A, point 1 (Louis, 01/01/2027) : au survol de « Tout va bien · 4 sites en ligne · 25 services actifs »,
voir quels sites sont en ligne, quels services sont actifs et depuis quand.

Règles contrôlées (docstring de vue_ensemble.py, règle 6) :
  - contenu tiré uniquement de l'état reçu ; `depuis` epoch (lot S1) ou ISO (relais d'avant) lus ; absent,
    illisible ou dans l'avenir -> « depuis ? », jamais d'exception (entrées de toutes formes) ;
  - « en ligne » = même règle que les alertes (un site éteint par Louis n'est pas compté en ligne) ;
  - la bulle apparaît au survol du résumé, disparaît à la sortie, quand une alerte remplace « Tout va bien » ou
    quand la page se cache ; fille de la fenêtre, transparente à la souris, elle tient dans la fenêtre (904 à
    1310 px, pâle et vif) ; rien du bandeau ne bouge quand elle apparaît.
Échoue sur l'ancien code (ni details_resume, ni bulle ; « 4 sites en ligne » comptait un site éteint).
"""
import pytest
from PySide6.QtCore import QEvent, QPoint, QPointF, QRect, Qt
from PySide6.QtGui import QEnterEvent, QMouseEvent
from PySide6.QtWidgets import QApplication, QWidget

import faux_j22a as F
from conftest import attendre
from app3 import vue_ensemble as ve
from app3.etat import Etat
from app3.ui import theme


def test_details_depuis_epoch_iso_absent_et_illisible():
    d = F.etat_flux()
    d["services"] = [{"nom": "a", "actif": "active", "depuis": F.T0 - (3 * 86400 + 4 * 3600)},
                     {"nom": "b", "actif": "active", "depuis": F.iso(F.T0 - 3000)},
                     {"nom": "c", "actif": "active"}, {"nom": "d", "actif": "active", "depuis": "n'importe quoi"},
                     {"nom": "e", "actif": "active", "depuis": F.T0 + 86400},      # horloge décalée : « ? »
                     {"nom": "f", "actif": "active", "depuis": True}, {"nom": "g", "actif": "failed"},
                     "pas un dict", {"actif": "active"}]
    r = ve.details_resume(d)
    assert r["actifs"] == [("a", "depuis 3 j 4 h"), ("b", "depuis 50 min"), ("c", "depuis ?"), ("d", "depuis ?"),
                           ("e", "depuis ?"), ("f", "depuis ?")]
    assert r["inactifs"] == [("g", "failed")]
    assert [s[:3] for s in r["sites"]] == [("Devis", True, "en ligne"), ("Site familial", True, "en ligne"),
                                           ("Orbit", True, "en ligne"), ("Cloud", True, "en ligne")]
    assert r["sites"][0][3] == "depuis 1 j 0 h"


def test_details_toutes_formes_sans_exception():
    for d in (None, {}, {"sites": None, "services": 3}, {"sites": [None, 1, "x", {"local": "?"}], "t": "demain"},
              {"services": [{"nom": "x" * 5000, "actif": "active", "depuis": [1, 2]}]}):
        r = ve.details_resume(d)
        assert set(r) == {"sites", "actifs", "inactifs"}
        assert all(len(n) <= 60 for n, _dp in r["actifs"]), "noms bornés"


def test_site_eteint_par_louis_pas_compte_en_ligne():
    d = F.etat_flux()
    d["sites"][2]["pastille"] = {"etat": "eteint", "durable": True}
    assert ve.resume_ok(d).startswith("3 sites en ligne · 1 hors ligne")
    r = ve.details_resume(d)
    assert r["sites"][2][:3] == ("Orbit", False, "éteint") and r["sites"][2][3] == ""
    assert not ve.alertes(d), "éteint par Louis : pas une alerte (« Tout va bien » reste)"


def test_ancien_relais_sans_depuis_des_sites():
    r = ve.details_resume(F.etat_flux(sans_s=True))
    assert all(s[3] == "depuis ?" for s in r["sites"])
    assert r["actifs"][0] == ("devis", "depuis 3 j 4 h"), "services : ISO du relais actuel"


# ------------------------------------------------------------------ widget
@pytest.fixture(params=[("pale", 904), ("vif", 904), ("pale", 1310), ("vif", 1310)])
def vue(qapp, request):
    nom, largeur = request.param
    theme.appliquer(qapp, nom)
    fen = QWidget()
    fen.resize(largeur, 760)
    e = Etat()
    e.connexion = "en_ligne"
    v = ve.VueEnsemble(e, None, parent=fen)
    v.setGeometry(0, 60, largeur, 700)
    fen.show()
    e.recevoir("complet", F.etat_flux())
    attendre(qapp, lambda: False, 0.2)
    yield v
    fen.hide()
    fen.deleteLater()
    theme.appliquer(qapp, "pale")


def _bouger(w, pos):
    QApplication.sendEvent(w, QMouseEvent(QEvent.Type.MouseMove, QPointF(pos), QPointF(w.mapToGlobal(pos)),
                                          Qt.MouseButton.NoButton, Qt.MouseButton.NoButton,
                                          Qt.KeyboardModifier.NoModifier))
    QApplication.processEvents()


@pytest.mark.parametrize("th", ["pale", "vif"])
def test_b_fond_de_la_bulle_opaque(qapp, th):
    theme.appliquer(qapp, th)
    try:
        from app3.vue_ensemble import BulleResume
        assert BulleResume.fond().alpha() == 255
        assert theme.c("bulle_fond").alpha() < 255, "les autres bulles gardent le fond du thème"
    finally:
        theme.appliquer(qapp, "pale")


def test_bulle_au_survol_du_resume_puis_cachee(qapp, vue):
    b = vue.bandeau
    fen = b.window()
    b.repaint()
    assert not b.zone_resume.isEmpty()
    avant = (b.mapTo(fen, QPoint(0, 0)), b.size(), b.zone_resume)
    QApplication.sendEvent(b, QEnterEvent(QPointF(5, 5), QPointF(5, 5), QPointF(5, 5)))
    _bouger(b, QPoint(int(b.zone_resume.center().x()), b.height() // 2))
    bulle = b.bulle
    assert bulle is not None and bulle.isVisible(), "survol du résumé : bulle montrée"
    assert bulle.parentWidget() is fen and bulle.testAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
    assert QRect(QPoint(0, 0), fen.size()).contains(
        QRect(bulle.pos() + QPoint(bulle.OMBRE, bulle.OMBRE), bulle.boite.size().toSize())), "tient dans la fenêtre"
    assert (b.mapTo(fen, QPoint(0, 0)), b.size(), b.zone_resume) == avant, "rien du bandeau ne bouge"
    assert [n for n, _dp in bulle.details["actifs"]][:3] == ["devis", "devis-gardien", "site-familial"]
    # hors du résumé (bout droit du bandeau) : cachée
    _bouger(b, QPoint(b.width() - 5, b.height() // 2))
    assert not bulle.isVisible()
    _bouger(b, QPoint(int(b.zone_resume.center().x()), b.height() // 2))
    assert bulle.isVisible()
    QApplication.sendEvent(b, QEvent(QEvent.Type.Leave))
    assert not bulle.isVisible(), "souris sortie du bandeau : cachée"


def test_bulle_cachee_par_une_alerte_et_quand_la_page_se_cache(qapp, vue):
    b = vue.bandeau
    b.repaint()
    _bouger(b, QPoint(int(b.zone_resume.center().x()), b.height() // 2))
    assert b.bulle.isVisible()
    d = F.etat_flux(orbit_en_panne=False)
    d["sites"] = F.sites(orbit_en_panne=True)
    vue.etat.recevoir("complet", d)
    assert attendre(qapp, lambda: bool(b.liste), 3)
    assert not b.bulle.isVisible(), "une alerte remplace « Tout va bien » : plus de bulle"
    vue.etat.recevoir("complet", F.etat_flux())
    assert attendre(qapp, lambda: not b.liste, 3)
    b.repaint()
    _bouger(b, QPoint(int(b.zone_resume.center().x()), b.height() // 2))
    assert b.bulle.isVisible()
    vue.hide()
    assert not b.bulle.isVisible(), "page cachée : plus de bulle"


def test_beaucoup_de_services_longs_la_bulle_tient(qapp, vue):
    d = F.etat_flux()
    d["services"] = [{"nom": f"service-au-nom-vraiment-tres-long-{i:02d}", "actif": "active", "depuis": F.T0 - 60 * i}
                     for i in range(60)]
    vue.etat.recevoir("complet", d)
    attendre(qapp, lambda: False, 0.2)
    b = vue.bandeau
    b.repaint()
    _bouger(b, QPoint(int(b.zone_resume.center().x()), b.height() // 2))
    bulle = b.bulle
    fen = b.window()
    assert bulle.isVisible()
    assert QRect(QPoint(0, 0), fen.size()).contains(
        QRect(bulle.pos() + QPoint(bulle.OMBRE, bulle.OMBRE), bulle.boite.size().toSize())), "tient dans la fenêtre"
    assert bulle.colonnes >= 2
    if bulle.caches:
        assert bulle.details["actifs"][-1][0] == f"… et {bulle.caches} autres"
        assert len(bulle.details["actifs"]) - 1 + bulle.caches == 60, "aucun service perdu sans le dire"
    bulle.grab()                                        # la peinture ne lève rien
