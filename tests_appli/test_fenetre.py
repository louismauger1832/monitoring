"""Essais de la fenêtre (hors écran) contre le faux relais : données affichées, variantes, hors ligne, thème,
premier lancement. Ne regarde pas le rendu (voir captures.py), seulement que tout se remplit sans erreur."""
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

from PySide6.QtWidgets import QApplication  # noqa: E402

import faux_relais  # noqa: E402
from app import client, config, theme  # noqa: E402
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
    serveur = faux_relais.demarrer(port, "ok")
    yield port, serveur
    serveur.shutdown()
    serveur.server_close()


@pytest.fixture
def fen(app, relais, tmp_path, monkeypatch):
    monkeypatch.setenv("MONITORING_DOSSIER", str(tmp_path))
    port, serveur = relais
    serveur.variante["nom"] = "ok"
    conf = dict(config.DEFAUTS, relais=f"http://127.0.0.1:{port}", jeton=faux_relais.JETON)
    f = Fenetre(conf)
    f.resize(1000, 700)
    f.show()
    yield f, serveur
    f.minuteur.stop()
    f.close()
    serveur.variante["nom"] = "ok"


def test_donnees_affichees(fen):
    f, _ = fen
    assert attendre(lambda: f.a_jour())
    e = f.pages["ensemble"]
    assert e.t_sites.valeur.text() == "4/4"
    assert e.t_services.valeur.text() == "19/19"
    assert e.t_tailscale.valeur.text() == "5/6"
    assert e.t_ssh.valeur.text() == "Actif"
    assert e.resume.text() == "Tout fonctionne"
    assert f.direct.texte.text() == "En direct"
    assert len(f.pages["sites"].cartes_sites) == 4
    assert len(f.pages["tailscale"].cartes_app) == 6
    assert len(f.pages["services"].utilisateur._l) == 11 and len(f.pages["services"].systeme._l) == 8
    for cle in ("sites", "services", "tailscale", "serveur", "batterie", "cloud", "ensemble"):
        f.aller(cle)
        attendre(lambda: False, 0.05)
        assert f.pile.currentWidget() is f.pages[cle]
        assert f.titre.text() == f.pages[cle].titre


def test_panne_puis_retour(fen):
    f, serveur = fen
    assert attendre(lambda: f.a_jour())
    serveur.variante["nom"] = "panne"
    f.sonder()
    assert attendre(lambda: f.etat["resume"]["niveau"] == "panne")
    assert f.pages["ensemble"].t_sites.valeur.text() == "3/4"
    assert f.pages["ensemble"].orbe.ton == "panne"
    assert f.nav.elements["sites"].ton == "panne"
    serveur.variante["nom"] = "ok"
    f.sonder()
    assert attendre(lambda: f.etat["resume"]["niveau"] == "ok")
    assert f.pages["ensemble"].t_sites.valeur.text() == "4/4"


def test_champs_null_sans_erreur(fen):
    f, serveur = fen
    serveur.variante["nom"] = "nulls"
    f.sonder()
    # 03/12/2026 : la 1re réponse « ok » peut arriver avant le passage aux champs vides (test instable, testeur) :
    # on attend la mesure aux champs vides, toutes pages à jour.
    assert attendre(lambda: f.a_jour() and f.pages["ensemble"].t_ssh.valeur.text() == "—")
    assert f.pages["serveur"].k_temp.val.text() == "—"
    assert f.pages["batterie"].niveau.text() == "—"


def test_relais_muet_garde_les_donnees(fen, monkeypatch):
    f, serveur = fen
    assert attendre(lambda: f.a_jour())
    monkeypatch.setattr(client, "DELAI_S", 1.0)
    serveur.variante["nom"] = "muet"
    attendre(lambda: not f.sondeur.en_cours, 2)
    f.sonder()
    assert attendre(lambda: f.erreur is not None, 4)
    assert f.erreur[0] == "delai"
    assert f.bandeau.isVisible()
    assert f.direct.texte.text() == "Hors ligne"
    assert f.pages["ensemble"].t_sites.valeur.text() == "4/4"      # données précédentes toujours là
    serveur.variante["nom"] = "ok"
    attendre(lambda: not f.sondeur.en_cours, 2)
    f.sonder()
    assert attendre(lambda: f.erreur is None, 4)
    assert not f.bandeau.isVisible()


def test_jeton_refuse_sans_donnees(app, relais, tmp_path, monkeypatch):
    monkeypatch.setenv("MONITORING_DOSSIER", str(tmp_path))
    port, _ = relais
    f = Fenetre(dict(config.DEFAUTS, relais=f"http://127.0.0.1:{port}", jeton="faux"))
    f.show()
    assert attendre(lambda: f.erreur is not None)
    assert f.erreur[0] == "jeton"
    assert f.pile.currentWidget() is f.attente
    assert f.attente.titre.text() == "Jeton refusé"
    f.minuteur.stop()
    f.close()


def test_premier_lancement(app, relais, tmp_path, monkeypatch):
    monkeypatch.setenv("MONITORING_DOSSIER", str(tmp_path))
    port, _ = relais
    f = Fenetre(dict(config.DEFAUTS, jeton=""))
    f.show()
    assert f.ecrans.currentWidget() is f.premier
    assert not f.premier.b_annuler.isVisible()
    f.premier.relais.setText(f"http://127.0.0.1:{port}")
    f.premier.jeton.setText("mauvais")
    f.premier.tester()
    assert attendre(lambda: f.premier.erreur.isVisible())
    assert not (tmp_path / "config.json").exists()          # rien d'enregistré tant que le test échoue
    f.premier.jeton.setText(faux_relais.JETON)
    f.premier.tester()
    assert attendre(lambda: f.a_jour())
    assert f.ecrans.currentWidget() is f.principal
    assert config.lire()["jeton"] == faux_relais.JETON
    f.minuteur.stop()
    f.close()


def test_bascule_theme(fen):
    f, _ = fen
    assert attendre(lambda: f.a_jour())
    avant = f.conf["theme"]
    f.basculer_theme()
    attendre(lambda: False, 0.6)
    assert f.conf["theme"] != avant
    assert theme.courant()["nom"] == f.conf["theme"]
    assert config.lire()["theme"] == f.conf["theme"]
    f.basculer_theme()
    attendre(lambda: False, 0.6)
    assert theme.courant()["nom"] == avant


# ------------------------------------------------------------------------------------- corrections du verdict v1 (J1)
def test_c7_sauvegardes_pas_reconstruites_a_chaque_sondage(fen):
    """C7 : mêmes widgets (id()) de sauvegarde après deux sondages de suite."""
    f, _ = fen
    assert attendre(lambda: f.a_jour())
    p = f.pages["serveur"]
    avant = [id(w) for w in p._sauv]
    assert len(f.etat["sauvegardes"]) >= 2 and len(avant) > len(f.etat["sauvegardes"])  # séparateurs compris
    appels = []
    maj = p.maj
    p.maj = lambda e: (appels.append(1), maj(e))
    for i in range(2):
        attendre(lambda: not f.sondeur.en_cours, 2)
        f.sonder()
        assert attendre(lambda: len(appels) > i, 4)
    assert [id(w) for w in p._sauv] == avant


def test_c8_infobulle_conso_null(fen):
    """C8 : conso_w null (sur secteur) -> infobulle non vide, vue d'ensemble et page Serveur."""
    f, _ = fen
    assert attendre(lambda: f.a_jour())
    assert f.etat["systeme"]["conso_w"] is None
    for w in (f.pages["ensemble"].p_conso, f.pages["serveur"].k_conso):
        assert "sur batterie" in w.toolTip()


def test_c11_test_jamais_bloque_sur_test(app, tmp_path, monkeypatch):
    """C11 : une exception quelconque pendant le test rend le bouton et affiche une erreur."""
    monkeypatch.setenv("MONITORING_DOSSIER", str(tmp_path))

    def boum(*a, **k):
        raise ValueError("adresse bizarre")
    monkeypatch.setattr(client, "lire_etat", boum)
    f = Fenetre(dict(config.DEFAUTS, jeton=""))
    f.show()
    f.premier.relais.setText("http://[::1")
    f.premier.jeton.setText("x" * 20)
    f.premier.tester()
    assert attendre(lambda: f.premier.erreur.isVisible())
    assert f.premier.b_ok.isEnabled() and f.premier.b_ok.text() == "Se connecter"
    f.minuteur.stop()
    f.close()


def test_c11_echec_ecriture_config_affiche(app, tmp_path, monkeypatch):
    monkeypatch.setenv("MONITORING_DOSSIER", str(tmp_path))
    f = Fenetre(dict(config.DEFAUTS, jeton=""))
    f.show()

    def refus(conf):
        raise PermissionError("lecture seule")
    monkeypatch.setattr(config, "ecrire", refus)
    f._reglages_valides("http://127.0.0.1:1", "y" * 20)
    assert f.premier.erreur.isVisible() and "non enregistrés" in f.premier.erreur.text()
    assert f.ecrans.currentWidget() is f.premier
    f.minuteur.stop()
    f.close()


def test_c12_nom_et_tailscale_serveur_hors_ligne(fen):
    """C12 : nom lu dans systeme.nom ; pastille Tailscale en attention si un appareil role=serveur est hors ligne."""
    import copy
    f, _ = fen
    assert attendre(lambda: f.a_jour())
    assert f.nav.serveur.text() == f.etat["systeme"]["nom"]
    assert f.windowTitle() == f"Monitoring · {f.etat['systeme']['nom']}"
    assert f.nav.elements["tailscale"].ton == "ok"
    e = copy.deepcopy(f.etat)
    e["systeme"]["nom"] = "autre"
    next(a for a in e["tailscale"]["appareils"] if a["role"] == "serveur")["en_ligne"] = False
    f._marques_nav(e)
    assert f.nav.elements["tailscale"].ton == "attention"
    assert f.nav.serveur.text() == "autre"


def test_c13_resume_long_coupe_sans_elargir(fen):
    """C13 : un résumé très long est coupé par « … » (texte complet en infobulle) et n'élargit pas la page."""
    import copy
    f, _ = fen
    assert attendre(lambda: f.a_jour())
    f.resize(1280, 800)
    f.aller("ensemble")
    attendre(lambda: False, 0.1)
    p = f.pages["ensemble"]
    largeur_avant = p.hero.width()
    e = copy.deepcopy(f.etat)
    long = " ; ".join(f"{s['nom']} ne répond pas" for s in e["sites"]) * 2
    e["resume"] = {"niveau": "panne", "texte": long}
    f.minuteur.stop()            # 03/12/2026 : sinon une vraie mesure peut écraser l'état posé à la main
    p.maj(e)
    attendre(lambda: False, 0.2)
    assert p.resume.text() == long and p.resume.toolTip() == long
    assert p.hero.width() <= largeur_avant
    assert p.resume.width() < p.resume.fontMetrics().horizontalAdvance(long)
    for t in p.tuiles.elements:  # les 4 tuiles restent dans la page
        assert t.isVisible() and t.mapTo(p, t.rect().topRight()).x() <= p.width()


def test_c14_sous_titre_sans_doublon(fen):
    """C14 : nom d'hôte « serveur » → pas de « Tout le serveur serveur »."""
    import copy
    f, _ = fen
    assert attendre(lambda: f.a_jour())
    p = f.pages["ensemble"]
    e = copy.deepcopy(f.etat)
    e["systeme"]["nom"] = "serveur"
    p.maj(e)
    assert "serveur serveur" not in p.sous_titre
    assert p.sous_titre == "Tout le serveur d'un coup d'œil · serveur"
    e["systeme"]["nom"] = None
    p.maj(e)
    assert p.sous_titre == "Tout le serveur d'un coup d'œil"
