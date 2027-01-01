"""J22 lot A, point 4 (Louis, 01/01/2027 : « pour le cloud, les logs, ils sont pas beaux ») : Sites › Logs refait.

Règles contrôlées (docstring de page_sites.py, « Logs refaits au J22 ») :
  - 4 cartes-chiffres (connexions, appareils, réponses en erreur, temps de réponse médian), calculées sur la période ;
  - liste réduite à ce qui se lit : méthode seulement si ce n'est pas GET, code avec son sens en infobulle,
    propriétaire jamais une adresse e-mail (infobulle), durée lisible (ms / s) ;
  - un intitulé par jour quand la période couvre plusieurs jours, jamais choisi (clic, clavier) ; aucun sur un seul
    jour ;
  - le choix du site affiché suit le site montré (le bug « Devis » surligné pendant qu'on voit « Cloud ») ;
  - rien ne déborde de sa carte ni ne se recouvre, de 904 à 1310 px, pâle et vif ;
  - rien de plus n'est demandé au relais (une seule route /v3/logs par lecture).
Échoue sur l'ancien code (pas de cartes_logs, ni d'intitulés, choix du site non suivi).
"""
import pytest
from PySide6.QtCore import QEvent, QPointF, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

import faux_j22a as F
from conftest import attendre
from app3 import page_sites as PS
from app3 import requetes
from app3.etat import Etat
from app3.ui import theme
from test_sites import _defauts, imposer


@pytest.fixture(params=["pale", "vif"])
def page(qapp, request):
    theme.appliquer(qapp, request.param)
    faux = F.FauxRelais()
    acces = requetes.Acces(lambda: ("127.0.0.1:1", "jeton-de-test"), faire_=faux)
    e = Etat()
    e.connexion = "en_ligne"
    e.recevoir("complet", F.etat_flux())
    p = PS.PageSites(e, {}, acces=acces, horloge=lambda: F.T0)
    p.resize(1310, 740)
    p.faux = faux
    yield p
    p.hide()
    p.deleteLater()
    theme.appliquer(qapp, "pale")


def ouvrir_logs(qapp, page, site="cloud"):
    page.show()
    page.filtrer({"vue": "logs", "site": site})
    assert attendre(qapp, lambda: page.logs["donnees"] is not None and page.logs["site"] == site
                    and not page.acces.en_vol("logs"), 5)
    qapp.processEvents()


def test_cartes_chiffres_et_colonnes_lisibles(qapp, page):
    ouvrir_logs(qapp, page)
    c = page.cartes_logs
    assert c["nb"].texte() == "60" and c["nb"].details()[0] == "dont 7 dans la dernière heure"
    assert c["appareils"].texte() == "4"
    assert c["erreurs"].texte() == "18" and c["erreurs"].details()[0] == "30 % des connexions"
    assert c["duree"].texte() == "88 ms" and c["duree"].details()[0] == "le plus lent : 1,2 s"
    lignes = [l for l in page.tableau_logs.lignes if not l.get("intitule")]
    assert len(lignes) == 60
    get = [l for l in lignes if l["bulles"]["methode"] == "GET"]
    assert get and all(l["cellules"]["methode"] == "" for l in get), "GET : rien d'écrit"
    assert any(l["cellules"]["methode"] == "PROPFIND" for l in lignes)
    l500 = next(l for l in lignes if l["pilules"]["code"][0] == "500")
    assert l500["pilules"]["code"][1] == "danger" and l500["bulles"]["code"] == "500 : erreur du site"
    assert l500["cellules"]["ms"] == "1,2 s"
    assert all("@" not in l["bulles"]["appareil"] for l in lignes)
    inconnu = next(l for l in lignes if l["cellules"]["appareil"] == "100.64.0.25")
    assert "propriétaire inconnu" in inconnu["bulles"]["appareil"]
    assert [a for a in page.faux.appels if a[1].startswith("/v3/logs/")][-1][1].startswith("/v3/logs/cloud?")


def test_choix_du_site_suit_le_site_montre(qapp, page):
    ouvrir_logs(qapp, page, "devis")
    page.choisir_site_logs("cloud")
    assert page.logs_site.courant == "cloud" and page.logs_site.boutons["cloud"].isChecked()
    assert not page.logs_site.boutons["devis"].isChecked()


def test_un_seul_jour_sans_intitule(qapp, page):
    ouvrir_logs(qapp, page)
    assert not any(l.get("intitule") for l in page.tableau_logs.lignes)


def test_plusieurs_jours_un_intitule_par_jour_jamais_choisi(qapp, page):
    page.faux.ecart_logs = 3 * 3600                       # 60 connexions sur 7 jours et demi
    page.logs_periode.choisir("604800")
    ouvrir_logs(qapp, page)
    t = page.tableau_logs
    titres = [l["cellules"]["heure"] for l in t.lignes if l.get("intitule")]
    assert titres[0].startswith("Aujourd'hui · ") and titres[1].startswith("Hier · ")
    assert len(titres) >= 7
    total = sum(int(x.split(" · ")[1].split(" ")[0]) for x in titres)
    assert total == 60, "chaque connexion comptée une fois dans son jour"
    i = next(k for k, l in enumerate(t.lignes) if l.get("intitule") and k > 0)
    y = t.y_de(i) + t.h_ligne / 2
    t.montrer(t.lignes[i]["cle"])
    y = t.y_de(i) + t.h_ligne / 2
    for typ in (QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonRelease):
        QApplication.sendEvent(t, QMouseEvent(typ, QPointF(30, y), t.mapToGlobal(QPointF(30, y)),
                                              Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton,
                                              Qt.KeyboardModifier.NoModifier))
    assert t.selection is None, "l'intitulé d'un jour ne se choisit pas"
    t.choisir(t.lignes[i - 1]["cle"])
    QTest.keyClick(t, Qt.Key.Key_Down)
    assert t.selection == t.lignes[i + 1]["cle"], "le clavier saute l'intitulé"


def test_filtre_appareil_et_titre(qapp, page):
    ouvrir_logs(qapp, page)
    page.tableau_appareils.choisir("pc-fixe")
    lignes = [l for l in page.tableau_logs.lignes if not l.get("intitule")]
    assert lignes and all(l["cellules"]["appareil"] == "pc-fixe" for l in lignes)
    assert page.carte_logs.titre == "Connexions · Cloud · pc-fixe"
    parts = [l["part"] for l in page.tableau_appareils.lignes]
    assert abs(sum(parts) - 1.0) < 1e-6
    page.choisir_appareil(None)
    assert len(page.tableau_logs.lignes) == 60


@pytest.mark.parametrize("largeur", [904, 1093, 1310])
def test_rien_ne_deborde_ni_ne_se_recouvre(qapp, page, largeur):
    ouvrir_logs(qapp, page)
    imposer(qapp, page, largeur, 560)
    attendre(qapp, lambda: False, 0.1)
    assert _defauts(page, "logs") == [], f"{theme.nom()} {largeur}"
