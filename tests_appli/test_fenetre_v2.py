"""Fenêtre J2 hors écran contre le faux relais v2 : confirmation et suivi d'un ordre, Relancer sur les services de
Q3 seulement, pages Journaux et Batterie remplies, pastilles en icône Tailscale hors ligne, réserves 2 et 4 de J1."""
import copy
import os
import socket
import sys
import time
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ICI = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ICI))
sys.path.insert(0, str(ICI / "faux_relais"))

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

import faux_relais  # noqa: E402
from app import client, config  # noqa: E402
from app.fenetre import Fenetre, creer_application  # noqa: E402


def attendre(cond, max_s=6.0):
    fin = time.time() + max_s
    while time.time() < fin:
        QApplication.processEvents()
        if cond():
            return True
        time.sleep(0.01)
    return cond()


@pytest.fixture(scope="module")
def app():
    return creer_application(["tests"])


@pytest.fixture(scope="module")
def relais():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    serveur = faux_relais.demarrer(port, "ok", duree=0.9)
    yield port, serveur
    serveur.shutdown()
    serveur.server_close()


@pytest.fixture
def fen(app, relais, tmp_path, monkeypatch):
    monkeypatch.setenv("MONITORING_DOSSIER", str(tmp_path))
    port, serveur = relais
    serveur.monde.reinitialiser()
    serveur.monde.variante = "ok"
    serveur.monde.mode = "normal"
    f = Fenetre(dict(config.DEFAUTS, relais=f"http://127.0.0.1:{port}", jeton=faux_relais.JETON))
    f.resize(1280, 800)
    f.show()
    ok = attendre(lambda: f.a_jour())
    assert ok, ("pages pas à jour", f.etat is not None, f.erreur,
                [k for k, p in f.pages.items() if getattr(p, "_etat_vu", None) is not f.etat])
    yield f, serveur
    f.minuteur.stop()
    f.close()
    serveur.monde.reinitialiser()
    serveur.monde.variante = "ok"


def test_relancer_un_site_confirmation_puis_suivi(fen):
    f, _ = fen
    f.aller("sites")
    carte = f.pages["sites"].cartes_sites["orbit"]
    assert carte.bloc_actions.isVisibleTo(carte) and carte.b_relancer.isVisibleTo(carte)
    carte.b_relancer.click()
    assert f.confirmation.isVisible()
    assert f.confirmation.titre.text() == "Relancer Orbit\u00a0?" and f.confirmation.b_ok.text() == "Relancer"
    f.confirmation.b_ok.click()
    assert not f.confirmation.isVisible()
    s = f.gestion.suivi("orbit")
    assert s is not None
    assert attendre(lambda: f.minuteur.interval() == 1000, 3)          # suivi serré pendant l'ordre
    vus = set()
    assert attendre(lambda: (vus.add(s.etape), s.etape == "fini")[1], 10)
    assert {"attente", "pris"} & vus and s.ok is True
    assert carte.suivi.isVisible() and carte.suivi.message.text().startswith("Fini")
    assert attendre(lambda: f.minuteur.interval() == 5000, 8)
    assert any(a["cible"] == "orbit" for a in f.etat["dernieres_actions"])


@pytest.mark.parametrize("taille", [(1280, 800), (1000, 700)])
def test_b2_message_d_echec_de_120_caracteres_lisible_en_entier(fen, taille):
    """Correcteur J2 B2 : message de fin d'ordre en entier, sans survol : retour à la ligne dans la bande de suivi de
    la carte et dans « Ordres et dernières actions », jamais « … »."""
    f, serveur = fen
    f.resize(*taille)
    f.aller("sites")
    serveur.monde.mode = "echec"
    f.demander_action("site", "relancer")
    f.confirmation._valider()
    s = f.gestion.suivi("site")
    assert attendre(lambda: s.etape == "fini", 10) and s.ok is False
    assert len(s.message) == 120
    attendre(lambda: False, 1.5)
    carte = f.pages["sites"]
    bandes = [carte.cartes_sites["site"].suivi, carte.ordres._bandes["site"]]
    for b in bandes:
        lab = b.message
        assert lab.isVisible() and lab.wordWrap() and s.message in lab.text() and "…" not in lab.text()
        assert lab.height() >= lab.heightForWidth(lab.width()), (lab.height(), lab.heightForWidth(lab.width()))
        assert lab.width() < lab.fontMetrics().horizontalAdvance(lab.text())   # bien sur plusieurs lignes ici
        assert lab.toolTip() == ""                                              # rien de caché derrière un survol


def test_eteindre_le_devis_montre_l_avertissement_et_echap_annule(fen):
    f, _ = fen
    f.aller("sites")
    f.demander_action("devis", "off")
    c = f.confirmation
    assert c.isVisible() and c.b_ok.genre == "danger" and c.b_ok.text() == "Éteindre"
    assert c.avert.isVisibleTo(c) and "patron" in c.avert_txt.text()
    # B5 : texte du Off complet, titre sans « ? » seul en fin de ligne (espace insécable)
    assert "ou jusqu'au prochain démarrage du PC" in c.explication.text() and c.titre.text().endswith("\u00a0?")
    from PySide6.QtTest import QTest
    QTest.keyClick(c, Qt.Key.Key_Escape)
    assert not c.isVisible() and f.gestion.suivi("devis") is None


def test_refus_du_relais_affiche(fen):
    f, _ = fen
    f.gestion.envoyer("terminal", "relancer", "terminal")       # jamais proposé par l'interface : le relais refuse
    assert attendre(lambda: f.gestion.suivi("terminal").etape == "erreur", 3)
    assert "Refusé" in f.gestion.suivi("terminal").message


def test_relancer_seulement_sur_les_services_q3(fen):
    f, _ = fen
    f.aller("services")
    attendre(lambda: False, 0.2)
    lignes = {l.property("nom"): l for l in f.pages["services"].utilisateur._l}
    avec = {n for n, l in lignes.items() if l.b_relancer.isVisibleTo(l)}
    assert avec == set(client.SERVICES_RELANCER)
    lignes["tailscale-cloud"].b_relancer.click()
    assert f.confirmation.isVisible() and f.confirmation.titre.text() == "Relancer tailscale-cloud\u00a0?"
    f.confirmation.fermer()


def test_pastilles_cinq_couleurs(fen):
    f, serveur = fen
    serveur.monde.variante = "pastilles"
    f.sonder()
    assert attendre(lambda: f.etat["sites"][1]["pastille"]["etat"] == "eteint")
    assert attendre(lambda: f.a_jour())      # J7 : pages cachées mises à jour une par une
    p = f.pages["sites"]
    tons = {i: c.pastille.ton for i, c in p.cartes_sites.items()}
    assert tons == {"devis": "travaux", "site": "eteint", "orbit": "gardien", "cloud": "reseau"}
    assert p.cartes_sites["site"].b_on.isVisibleTo(p.cartes_sites["site"])          # éteint : « Allumer »
    serveur.monde.variante = "panne"
    attendre(lambda: not f.sondeur.en_cours, 2)
    f.sonder()
    assert attendre(lambda: p.cartes_sites["orbit"].pastille.ton == "panne")


def test_hors_ligne_pastilles_tailscale(fen, monkeypatch):
    f, serveur = fen
    monkeypatch.setattr(client, "DELAI_S", 1.0)
    serveur.monde.variante = "muet"
    attendre(lambda: not f.sondeur.en_cours, 2)
    f.sonder()
    assert attendre(lambda: f.erreur is not None, 4)
    assert attendre(lambda: all(c.pastille.ton == "reseau" for c in f.pages["sites"].cartes_sites.values()), 3)
    assert all(c.pastille.ton == "reseau" for c in f.pages["sites"].cartes_sites.values())
    assert all(not c.b_relancer.isEnabled() for c in f.pages["sites"].cartes_sites.values())
    serveur.monde.variante = "ok"
    attendre(lambda: not f.sondeur.en_cours, 3)
    f.sonder()
    assert attendre(lambda: f.erreur is None, 4)
    assert attendre(lambda: f.pages["sites"].cartes_sites["devis"].pastille.ton == "ok", 3)


def test_page_journaux(fen):
    f, _ = fen
    f.aller("journaux")
    p = f.pages["journaux"]
    assert attendre(lambda: p.donnees is not None, 4)
    assert p.donnees["service"] == "orbit" and len(p.zone.toPlainText().splitlines()) == 200
    assert "orbit.log" in p.entete.text() and "lu à" in p.detail.text()
    p.recherche.setText("ERROR")
    assert all("ERROR" in l for l in p.zone.toPlainText().splitlines())
    p.recherche.setText("")
    p.choix.choisir("relais")
    assert attendre(lambda: p.donnees is not None and p.donnees["service"] == "relais", 4)
    p.seg_source.choisir(1)
    assert attendre(lambda: p.donnees is not None and p.donnees["source"] == "systemd", 4)


def test_page_batterie(fen):
    f, _ = fen
    f.aller("batterie")
    p = f.pages["batterie"]
    assert attendre(lambda: p.d is not None, 5)
    assert p.niveau.text().endswith("%") and "relevé à" in p.releve.text()
    assert p.d["phases"] and p.tableau.d is p.d and p.courbe.xlim is not None
    assert p.c_pente.valeur.text().endswith("% / h") and p.c_suite.valeur.text().startswith("Un = ")
    assert p.c_prev.valeur.text().startswith("Un = 100 %")                  # en charge à la fin de l'historique
    p.segments.choisir(4)                                                   # 7 jours
    assert attendre(lambda: p.d["h"] == 168, 5)
    assert any(r["code"] == "trou" for r in p.d["reperes"])
    assert config.lire().get("periode_batterie") == "168"
    p._choisir_phase(1)
    assert p.courbe.sel == 1 and p.tableau.sel == 1


def test_reserve_2_coeurs(fen):
    f, _ = fen
    e = copy.deepcopy(f.etat)
    e["systeme"]["coeurs"] = None
    f.pages["serveur"].maj(e)
    assert "4 cœurs" in f.pages["serveur"].k_charge.val.text()                # repli sur les fils


def test_reserve_4_serveur_principal(fen):
    from app import pages
    f, _ = fen
    e = copy.deepcopy(f.etat)
    assert pages.serveur_principal(e)["nom"] == "atelier"                 # tailscale.serveur_principal
    e["tailscale"]["serveur_principal"] = "famille"
    assert pages.serveur_principal(e)["nom"] == "famille"


def test_reserve_4_reglages_exception_quelconque(app, tmp_path, monkeypatch):
    monkeypatch.setenv("MONITORING_DOSSIER", str(tmp_path))
    f = Fenetre(dict(config.DEFAUTS, jeton=""))
    f.show()

    def boum(conf):
        raise ValueError("bizarre")
    monkeypatch.setattr(config, "ecrire", boum)
    f._reglages_valides("http://127.0.0.1:1", "y" * 20)
    assert f.premier.erreur.isVisible() and "non enregistrés" in f.premier.erreur.text()
    f.minuteur.stop()
    f.close()


def test_controles(fen):
    f, serveur = fen
    p = f.pages["serveur"]
    assert len(p._ctrl) == 9 and p.c_ctrl.volet.entete.chiffre.text() == "9/9"
    serveur.monde.variante = "attention"
    attendre(lambda: not f.sondeur.en_cours, 2)
    f.sonder()
    assert attendre(lambda: "à voir" in p.c_ctrl.volet.entete.resume.text())
    assert p.c_ctrl.volet.ouvert                     # 1.6 : un problème ouvre sa tuile tout seul
