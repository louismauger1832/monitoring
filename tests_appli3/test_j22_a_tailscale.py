"""J22 lot A, point 5 (Louis, 01/01/2027) : l'adresse IP était cachée par « Copier » ; l'icône copier seulement au
survol ; modifier le nom affiché et le type de chaque appareil depuis l'appli.

Règles contrôlées (docstring de page_tailscale.py, règles 5 à 7) :
  - adresse toujours entière (largeur fixe d'une IPv4 complète, jamais recouverte par une icône), de 904 à 1310 px,
    pâle et vif — échoue sur l'ancien code (« Copier » posé sur l'adresse) ;
  - icônes copier / modifier visibles au survol seulement, places réservées : rien ne bouge au survol (repère de
    la PAGE, mapTo) ;
  - Modifier : fiche à gauche, loin de l'icône ; double-clic sur l'icône = une seule ouverture, aucun envoi ;
    double-clic sur « Enregistrer » = UN envoi ; réseau lent : un seul envoi en vol ; panne réseau : message, rien
    d'enregistré, nouvel essai au même corps (idempotent, aucun doublon) ; refus du relais montré tel quel ;
  - nom tapé nettoyé (bords, caractères de contrôle, 40 au plus ; vide = nom Tailscale) ; type dans la liste fermée ;
  - relais d'avant le J22 (sans `id`) : « modifier » grisé avec la raison ; nom et type choisis relus du GET.
"""
import threading
import time

import pytest
from PySide6.QtCore import QEvent, QPoint, QPointF, QRect, Qt
from PySide6.QtGui import QEnterEvent, QGuiApplication, QMouseEvent
from PySide6.QtWidgets import QApplication, QWidget

import faux_j22a as F
from conftest import attendre
from app3 import page_tailscale as PT
from app3 import requetes
from app3.ui import theme


def attendre_ms(qapp, ms):
    fin = time.monotonic() + ms / 1000
    while time.monotonic() < fin:
        qapp.processEvents()
        time.sleep(.005)


def construire(qapp, nom, largeur, sans_s=False):
    theme.appliquer(qapp, nom)
    faux = F.FauxRelais(sans_s=sans_s)
    acces = requetes.Acces(lambda: ("127.0.0.1:1", "jeton-de-test"), faire_=faux)
    support = QWidget()
    support.resize(largeur, 700)
    p = PT.PageTailscale(None, {}, acces=acces, parent=support)
    p.setGeometry(0, 0, largeur, 700)
    support.show()
    p.faux = faux
    p.support = support
    assert attendre(qapp, lambda: p.rep is not None and len(p.appareils.lignes) == 5
                    and p.appareils.poses == 5, 5)
    attendre_ms(qapp, 50)
    return p


@pytest.fixture(params=[("pale", 904), ("vif", 904), ("pale", 1310), ("vif", 1310)])
def page(qapp, request):
    p = construire(qapp, *request.param)
    yield p
    p.support.hide()
    p.support.deleteLater()
    theme.appliquer(qapp, "pale")


def entrer(w):
    QApplication.sendEvent(w, QEnterEvent(QPointF(5, 5), QPointF(5, 5), QPointF(5, 5)))
    QApplication.processEvents()


def sortir(w):
    QApplication.sendEvent(w, QEvent(QEvent.Type.Leave))
    QApplication.processEvents()


def dans_page(page, w):
    return QRect(w.mapTo(page, QPoint(0, 0)), w.size())


def test_adresse_entiere_jamais_recouverte(qapp, page):
    for cle, lg in page.appareils.lignes.items():
        entrer(lg)
        r_ip = dans_page(page, lg.adresse)
        besoin = lg.adresse.fm.horizontalAdvance(lg.adresse.text())
        assert lg.adresse.width() >= besoin, f"{cle} : adresse coupée ({lg.adresse.width()} < {besoin})"
        for b in (lg.copier, lg.modifier):
            assert b.isVisible(), "survol : icônes montrées"
            assert not r_ip.intersects(dans_page(page, b)), f"{cle} : une icône recouvre l'adresse"
        assert dans_page(page, lg).contains(r_ip) and dans_page(page, lg).contains(dans_page(page, lg.modifier))
        sortir(lg)


def test_icones_au_survol_seulement_rien_ne_bouge(qapp, page):
    lg = page.appareils.lignes["pcgo688ptpgl|100.64.0.25"]
    avant = {n: dans_page(page, w) for n, w in (("ip", lg.adresse), ("nom", lg.nom), ("copier", lg.copier),
                                                  ("modifier", lg.modifier), ("ligne", lg))}
    assert not lg.copier.isVisible() and not lg.modifier.isVisible(), "au repos : pas d'icône"
    entrer(lg)
    assert lg.copier.isVisible() and lg.modifier.isVisible()
    apres = {n: dans_page(page, w) for n, w in (("ip", lg.adresse), ("nom", lg.nom), ("copier", lg.copier),
                                                  ("modifier", lg.modifier), ("ligne", lg))}
    assert apres == avant, "rien ne bouge au survol"
    lg.copier.click()
    assert QGuiApplication.clipboard().text() == "100.64.0.25" and lg.copier.texte == "Copié"
    sortir(lg)
    assert not lg.copier.isVisible()


def double_clic(page, pt):
    """Sonde des règles J4-J5 : press, release, 120 ms, press, dblclick, release envoyés au widget sous la souris."""
    qapp = QApplication.instance()
    w = page.childAt(pt)
    assert w is not None
    loc = QPointF(w.mapFrom(page, pt))
    glob = QPointF(w.mapToGlobal(loc.toPoint()))

    def ev(typ, boutons):
        QApplication.sendEvent(w, QMouseEvent(typ, loc, glob, Qt.MouseButton.LeftButton, boutons,
                                              Qt.KeyboardModifier.NoModifier))
    ev(QEvent.Type.MouseButtonPress, Qt.MouseButton.LeftButton)
    ev(QEvent.Type.MouseButtonRelease, Qt.MouseButton.NoButton)
    attendre_ms(qapp, 120)
    w2 = page.childAt(pt)                                   # ce qui est sous la souris au 2e clic
    if w2 is not w and w2 is not None:
        w = w2
        loc = QPointF(w.mapFrom(page, pt))
    ev(QEvent.Type.MouseButtonPress, Qt.MouseButton.LeftButton)
    ev(QEvent.Type.MouseButtonDblClick, Qt.MouseButton.LeftButton)
    ev(QEvent.Type.MouseButtonRelease, Qt.MouseButton.NoButton)
    attendre_ms(qapp, 50)
    return w


def test_double_clic_sur_modifier_une_ouverture_aucun_envoi(qapp, page):
    lg = page.appareils.lignes["pcgo688ptpgl|100.64.0.25"]
    entrer(lg)
    pt = lg.modifier.mapTo(page, lg.modifier.rect().center())
    double_clic(page, pt)
    assert page.fiche.isVisible() and page.fiche.cle == "pcgo688ptpgl|100.64.0.25"
    assert not page.c_connectes.isVisible(), "la fiche prend la place de « Connectés maintenant »"
    assert not page.faux.posts("/v3/tailscale/appareil"), "ouvrir n'envoie rien"
    assert not dans_page(page, page.fiche).contains(pt), "la fiche ne s'ouvre pas sous la souris"
    assert page.fiche.champ.placeholderText().startswith("pcgo688ptpgl")
    assert page.fiche.types.valeur() == "windows", "type proposé : celui déduit du système"


def test_enregistrer_double_clic_un_seul_envoi_puis_relu(qapp, page):
    page.ouvrir_edition("pcgo688ptpgl|100.64.0.25")
    page.fiche.champ.setText("  PC de Romain\t ")
    page.fiche.types.boutons["partage"].click()
    pt = page.fiche.b_enregistrer.mapTo(page, page.fiche.b_enregistrer.rect().center())
    double_clic(page, pt)
    assert attendre(qapp, lambda: not page.fiche.isVisible(), 5)
    posts = page.faux.posts("/v3/tailscale/appareil")
    assert len(posts) == 1, f"un seul envoi ({len(posts)})"
    assert posts[0][2] == {"id": "nPARTAGE1CNTRL", "nom": "PC de Romain", "type": "partage"}
    assert not posts[0][3], "réseau hors du fil de l'interface"
    assert attendre(qapp, lambda: page.appareils.lignes["pcgo688ptpgl|100.64.0.25"].nom.text() == "PC de Romain", 5)
    lg = page.appareils.lignes["pcgo688ptpgl|100.64.0.25"]
    assert "nom Tailscale pcgo688ptpgl" in lg.detail.text() and "Partagé" in lg.detail.text()
    assert "Louis Factice" not in lg.detail.text(), "plus le nom du compte à tort"
    assert lg.icone.type == "partage"
    gets = [a for a in page.faux.appels if a[0] == "GET" and a[1] == "/v3/tailscale"]
    assert len(gets) >= 2, "relu du relais après l'enregistrement"


def test_d_reponse_du_relais_lue_dans_appareil(qapp, page):   # ancien code : lisait d["nom_choisi"] (absent)
    cle = "pcgo688ptpgl|100.64.0.25"
    page.ouvrir_edition(cle)
    corps = {"id": "nPARTAGE1CNTRL", "nom": "tapé dans l'appli", "type": "windows"}
    page._recu_edition(200, {"ok": True, "appareil": {"id": "nPARTAGE1CNTRL", "nom_choisi": "Nom gardé par le relais",
                                                      "type_choisi": "partage"}}, cle, corps)
    a = page.appareil_de(cle)
    assert a["nom_choisi"] == "Nom gardé par le relais" and a["type_choisi"] == "partage"


def test_nom_d_origine_et_nettoyage():
    assert PT.nom_propre("  a\x00b\u200b\n ") == "ab", "bords et caractères de contrôle retirés"
    assert PT.nom_propre("   ") is None and PT.nom_propre(None) is None
    assert len(PT.nom_propre("x" * 500)) == PT.NOM_MAX
    a = {"nom": "pc", "nom_choisi": "   ", "os": "ios", "role": "appareil"}
    assert PT.nom_affiche(a) == "pc" and PT.type_de(a) == "iphone"
    assert PT.type_de({"type_choisi": "inventé", "os": "windows"}) == "windows", "liste fermée"
    assert PT.type_de({"role": "serveur", "os": "linux"}) == "serveur"


def test_nom_d_origine_envoie_null(qapp, page):
    page.faux.apps[3]["nom_choisi"], page.faux.apps[3]["type_choisi"] = "Ancien nom", "autre"
    page.t_demande = -1e9
    page.tic()
    assert attendre(qapp, lambda: page.appareils.lignes["pcgo688ptpgl|100.64.0.25"].nom.text() == "Ancien nom", 5)
    page.ouvrir_edition("pcgo688ptpgl|100.64.0.25")
    assert page.fiche.champ.text() == "Ancien nom" and page.fiche.types.valeur() == "autre"
    page.fiche.b_origine.click()
    assert attendre(qapp, lambda: not page.fiche.isVisible(), 5)
    assert page.faux.posts("/v3/tailscale/appareil")[-1][2] == {"id": "nPARTAGE1CNTRL", "nom": None, "type": None}
    assert attendre(qapp, lambda: page.appareils.lignes["pcgo688ptpgl|100.64.0.25"].nom.text() == "pcgo688ptpgl", 5)


def test_reseau_lent_un_seul_envoi_en_vol(qapp, page):
    page.faux.bloquer = threading.Event()
    try:
        page.ouvrir_edition("pc-fixe|100.64.0.22")
        page.fiche.champ.setText("PC fixe")
        page.fiche.b_enregistrer.click()
        attendre_ms(qapp, 50)
        assert not page.fiche.b_enregistrer.isEnabled() and page.fiche.b_enregistrer.texte == "Envoi…"
        page.enregistrer()
        page.fiche.champ.returnPressed.emit()
        page.nom_d_origine()
        attendre_ms(qapp, 50)
        assert len([a for a in page.faux.appels if a[0] == "POST"]) == 1, "un seul envoi en vol"
    finally:
        page.faux.bloquer.set()
    assert attendre(qapp, lambda: page.envoi is None, 5)
    assert len(page.faux.posts("/v3/tailscale/appareil")) == 1


def test_panne_reseau_puis_nouvel_essai_meme_corps(qapp, page):
    vrai = page.faux.__call__

    def panne(*a):
        if a[2] == "POST":
            raise OSError("réseau coupé (essai)")
        return vrai(*a)
    page.acces._faire = panne
    page.ouvrir_edition("pc-fixe|100.64.0.22")
    page.fiche.champ.setText("PC fixe")
    page.fiche.b_enregistrer.click()
    assert attendre(qapp, lambda: page.envoi is None and page.fiche.message.text(), 8)
    assert page.fiche.isVisible() and "rien n'est enregistré" in page.fiche.message.text()
    assert page.fiche.message.role == "danger_txt"
    page.acces._faire = page.faux
    page.fiche.b_enregistrer.click()
    assert attendre(qapp, lambda: not page.fiche.isVisible(), 5)
    assert [p[2] for p in page.faux.posts("/v3/tailscale/appareil")] == [
        {"id": "nPCFIXE1CNTRL", "nom": "PC fixe", "type": "windows"}], "un seul enregistrement arrivé"


def test_refus_du_relais_tel_quel(qapp, page):
    page.faux.rep_appareil = (400, {"erreur": "type : windows, iphone, ipad, android, linux, mac, partage ou autre"})
    page.ouvrir_edition("pc-fixe|100.64.0.22")
    page.fiche.b_enregistrer.click()
    assert attendre(qapp, lambda: "Refusé par le relais (400)" in page.fiche.message.text(), 5)
    assert "type : windows" in page.fiche.message.text() and page.fiche.isVisible()


def test_nom_long_borne_par_le_champ(qapp, page):
    page.ouvrir_edition("pc-fixe|100.64.0.22")
    page.fiche.champ.setText("y" * 300)
    assert len(page.fiche.champ.text()) == PT.NOM_MAX
    page.fiche.b_enregistrer.click()
    assert attendre(qapp, lambda: not page.fiche.isVisible(), 5)
    assert len(page.faux.posts("/v3/tailscale/appareil")[0][2]["nom"]) == 40
    lg = page.appareils.lignes["pc-fixe|100.64.0.22"]
    assert attendre(qapp, lambda: lg.nom.text() == "y" * 40, 5)
    assert dans_page(page, lg).contains(dans_page(page, lg.adresse)), "un nom de 40 car. ne pousse pas l'adresse"


def test_ancien_relais_sans_id_modifier_grise(qapp):
    p = construire(qapp, "pale", 1310, sans_s=True)
    try:
        lg = p.appareils.lignes["pc-fixe|100.64.0.22"]
        assert not lg.modifier.isEnabled() and lg.modifier.toolTip() == PT.RAISON_SANS_ID
        lg.modifier.click()
        p.ouvrir_edition("pc-fixe|100.64.0.22")
        assert not p.fiche.isVisible() and not p.faux.posts("/v3/tailscale/appareil")
        assert lg.copier.isEnabled(), "copier marche toujours"
    finally:
        p.support.hide()
        p.support.deleteLater()
